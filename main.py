import array
import base64
import functools
import hashlib
import io
import json
import math
import os
import queue
import random
import socket
import ssl
import string
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import pygame

os.environ["SDL_IOS_ORIENTATIONS"] = "Portrait"  # also used on Android
pygame.mixer.pre_init(22050, -16, 1, 512, allowedchanges=0)
pygame.init()
screen = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
W, H = screen.get_size()
clock = pygame.time.Clock()
font = pygame.font.Font(None, max(30, W // 12))
big_font = pygame.font.Font(None, max(50, W // 6))

WHITE, GREEN, RED = (255, 255, 255), (80, 220, 120), (240, 90, 90)
PADDLE_H = max(12, H // 60)

# Bot settings: (speed as part of screen width, aiming error, predicts bounces)
LEVELS = {
    "Easy": (0.30, 0.90, False),
    "Medium": (0.50, 0.60, False),
    "Hard": (0.75, 0.62, False),
    "Insane": (1.30, 0.58, True),
    "Perfect": None,   # never misses
    "Advanced": None,  # uses the BOT numbers below,
}
# Presets for the normal settings screen
PADDLE_SIZES = {"Small": 17, "Medium": 25, "Large": 35}  # % of map width
BALL_SIZES = {"Small": 2, "Medium": 3, "Large": 6}       # % of screen
MAP_SIZES = {"Small": 65, "Medium": 82, "Large": 100}    # % of screen
SPEEDS = {"Chill": (27, 3), "Normal": (33, 5),           # (start, per hit)
          "Fast": (42, 8), "Turbo": (50, 15)}

# Exact numbers, changed on the advanced settings screen
DEFAULTS = {"start": 33, "speed_up": 5, "paddle": 25, "ball": 3, "map": 100,
            "win": 7, "countdown": 3, "no_max": 0}
CONFIG = dict(DEFAULTS)
# key: (label, lowest, highest, step, unit)
ADVANCED = {
    "start": ("Start speed", 20, 70, 1, "%"),
    "speed_up": ("Speed up per hit", 0, 75, 1, "%"),
    "paddle": ("Paddle width", 10, 60, 1, "%"),
    "ball": ("Ball size", 1, 10, 1, "%"),
    "map": ("Map size", 50, 100, 1, "%"),
    "win": ("Points to win", 1, 30, 1, ""),
    "countdown": ("Countdown", 0, 10, 1, "s"),
    "no_max": ("Remove max speed", 0, 1, 1, ""),
}

# The Advanced bot, changed with the gear next to it
BOT = {
    "name": "My bot",
    "speed": 90,
    "error": 10,  # percent chance to miss on purpose
    "predict": 1,
    "settings": {"speed": ("Speed", 20, 250, 10, "%"),
                 "error": ("Error", 0, 100, 5, "%"),
                 "predict": ("Predict", 0, 1, 1, "")},
}

# TO ADD AN ABILITY: add another entry here. It shows up in the side menu
# and in the game by itself, gear menu included.
# What a new ability actually does needs its own code in update().
ABILITIES = {
    "slowmo": {
        "name": "Slow-mo",
        "seconds": 3,    # how long it lasts
        "power": 60,     # percent slower
        "cooldown": 7,   # wait after it ends
        # shown in the gear menu: key: (label, lowest, highest, step, unit)
        "settings": {"seconds": ("Duration", 1, 10, 1, "s"),
                     "power": ("Power", 10, 90, 10, "%")},
    },
    "rage": {
        "name": "Rage",
        "power": 80,     # percent faster after your next hit
        "brake": 45,     # percent it slows near the other paddle
        "zone": 30,      # how close that is, as percent of the map
        "cooldown": 8,
        "settings": {"power": ("Power", 20, 150, 10, "%"),
                     "brake": ("Brake", 0, 70, 5, "%"),
                     "zone": ("Zone", 10, 50, 5, "%")},
    },
    "curve": {
        "name": "Curve",
        "power": 40,     # how hard the ball bends
        "cooldown": 6,
        "settings": {"power": ("Power", 10, 100, 5, "%")},
    },
}
PRESETS = {
    "slowmo": {"Weak": {"seconds": 2, "power": 40},
               "Normal": {"seconds": 3, "power": 60},
               "Strong": {"seconds": 5, "power": 80}},
    "rage": {"Weak": {"power": 50, "brake": 55, "zone": 35},
             "Normal": {"power": 80, "brake": 45, "zone": 30},
             "Strong": {"power": 130, "brake": 30, "zone": 25}},
    "curve": {"Weak": {"power": 25}, "Normal": {"power": 40},
              "Strong": {"power": 65}},
}
enabled = {key: False for key in ABILITIES}  # picked in the side menu
active = {}    # ability -> seconds of effect left
cooling = {}   # (side, ability) -> seconds until it can be used again
armed = set()  # (side, ability) waiting for that side's next hit
curve = 0.0    # sideways pull on the ball
more_options = False  # 1/2 player: showing the advanced options screen
# 2 player difficulty: (paddle width, start speed, speed up per hit)
MATCH_LEVELS = {"Easy": (35, 27, 3), "Medium": (25, 33, 5),
                "Hard": (20, 42, 8), "Insane": (17, 50, 15)}
adv_panel = None  # "list" or an ability, on the advanced screen
raging = False


PREFS = {"music": 70, "game_music": 70, "sfx": 70,
         "bg": 0, "buttons": 0, "ball": 0, "best": 0, "break100": 1}
endless = False
extra = None  # second ball: [pos, vel, curve, raging, rect]
new_ball = take_break = False
survived = 0
BACKGROUNDS = {"Default": (10, 20, 40), "Black": (0, 0, 0),
               "Purple": (35, 10, 50), "Forest": (8, 35, 22)}
BUTTONS = {"Default": (50, 70, 120), "Purple": (100, 55, 140),
           "Teal": (20, 105, 115), "Red": (130, 45, 55)}
BALLS = {"Default": (255, 255, 255), "Yellow": (255, 230, 60),
         "Cyan": (60, 240, 255), "Pink": (255, 110, 200)}
BG, BUTTON, BALL_COLOR = (10, 20, 40), (50, 70, 120), (255, 255, 255)
rally = 0
banner = ["", 0.0]


def button(y, width=0.6):
    rect = pygame.Rect(0, 0, int(W * width), H // 12)
    rect.center = (W // 2, int(H * y))
    return rect


mode_buttons = {"1 Player": button(0.45), "2 Players": button(0.57),
                "Simulation": button(0.69)}
back_button = button(0.91, 0.4)
advanced_button = button(0.815, 0.7)
reset_button = button(0.815, 0.44)
reset_button.left = W // 25
abilities_adv_button = reset_button.copy()
abilities_adv_button.right = W - W // 25
adv_side = pygame.Rect(W * 3 // 10, int(H * 0.12), W * 7 // 10, int(H * 0.75))
adv_close = pygame.Rect(int(W * 0.45), int(H * 0.78), int(W * 0.4), H // 14)
menu_button = pygame.Rect(0, H // 2 - H // 40, W // 5, H // 20)

board = screen.get_rect()
paddle_w = board.w // 4
player = pygame.Rect(0, 0, paddle_w, PADDLE_H)
top = pygame.Rect(0, 0, paddle_w, PADDLE_H)
ball = pygame.Rect(0, 0, 1, 1)

state = "home"
two_players = False
level = "Medium"
abilities_on = False
gear_open = None  # ability whose gear menu is showing
countdown = 0.0
scores = [0, 0]  # bottom, top
pos, vel = [0.0, 0.0], [0.0, 0.0]
aims, rolls = [0.0, 0.0], [1.0, 1.0]  # per side: 0 green, 1 red
sim = False
level2 = "Medium"  # green bot in simulation
sim_speed = 1
SIM_SPEEDS = [0.1, 0.25, 0.5, 1, 2, 4, 8]
bot_abilities = False
slow_owner = 0
TWO_PLAYER_SPEED = 0.85  # ball is a little slower with 2 players
sim_button = pygame.Rect(W * 4 // 5, H // 2 - H // 40, W // 5, H // 20)
bot_use_button = pygame.Rect(int(W * 0.63), int(H * 0.55), int(W * 0.34), H // 16)


BOT2 = dict(BOT, name="Green bot")


def bot_gear():
    return gear_open in ("bot", "bot2")


def panel_open():
    return abilities_on or bot_gear()


def gear_source():
    if bot_gear():
        return BOT if gear_open == "bot" else BOT2
    return ABILITIES[gear_open]


def advanced_rows():
    return {key: pygame.Rect(W // 20, int(H * (0.15 + i * 0.066)),
                             W * 9 // 10, H // 17)
            for i, key in enumerate(ADVANCED)}


def preset_buttons():
    return {name: pygame.Rect(int(W * 0.64), int(H * (0.28 + i * 0.08)),
                              int(W * 0.33), H // 17)
            for i, name in enumerate(("Weak", "Normal", "Strong"))}


def current_preset(key):
    for name, values in PRESETS[key].items():
        if all(ABILITIES[key][k] == v for k, v in values.items()):
            return name
    return "Custom"


def adv_list():
    return {key: pygame.Rect(int(W * 0.35), int(H * (0.2 + i * 0.1)),
                             int(W * 0.6), H // 14)
            for i, key in enumerate(ABILITIES)}


def adv_number_rows():
    rows = {}
    for i, name in enumerate(ABILITIES[adv_panel]["settings"]):
        y = int(H * (0.27 + i * 0.13))
        rows[name] = (pygame.Rect(int(W * 0.36), y, int(W * 0.27), H // 17),
                      pygame.Rect(int(W * 0.67), y, int(W * 0.27), H // 17))
    return rows


flix_saved = None  # your settings, put back after The Flix Test


def run_flix_test(mini=False):
    global flix_saved, level, level2, abilities_on, sim_speed, gear_open
    flix_saved = (dict(CONFIG), {k: dict(v) for k, v in ABILITIES.items()},
                  dict(enabled), abilities_on, level, level2, sim_speed)
    size = 1 if mini else 2  # ADVANCED holds (label, lowest, highest, ...)
    CONFIG.update(map=100, ball=ADVANCED["ball"][size],
                  paddle=ADVANCED["paddle"][size],
                  start=20, speed_up=20, no_max=1)
    ABILITIES["rage"].update(power=150, brake=0, zone=10)  # strongest rage
    ABILITIES["curve"].update(power=100)
    enabled.update(slowmo=False, rage=True, curve=True)
    abilities_on, level, level2 = True, "Perfect", "Perfect"
    sim_speed, gear_open = 1, None
    start_game()


def end_flix_test():
    global flix_saved, level, level2, abilities_on, sim_speed
    config, abilities, was_enabled, abilities_on, level, level2, sim_speed = flix_saved
    CONFIG.update(config)
    for key in abilities:
        ABILITIES[key].update(abilities[key])
    enabled.update(was_enabled)
    flix_saved = None


def simple_screen():
    return not more_options


def difficulty_names():
    return list(MATCH_LEVELS) if two_players else [n for n in LEVELS if n != "Advanced"]


def current_difficulty():
    if two_players:
        return preset_name(MATCH_LEVELS,
                           (CONFIG["paddle"], CONFIG["start"], CONFIG["speed_up"]))
    return level


def set_difficulty(name):
    global level
    if two_players:
        CONFIG["paddle"], CONFIG["start"], CONFIG["speed_up"] = MATCH_LEVELS[name]
    else:
        level = name


def setup_rows():
    """Buttons on the setup screen. They shrink to make room for the side menu."""
    names = ["paddle", "ball", "map", "speed", "abilities"]
    if sim:
        names = ["level2", "level"] + names[:-1] + ["sim_speed", "abilities"]
    elif not two_players:
        names.insert(0, "level")
    if simple_screen():
        if sim:
            names = ["level2", "level", "sim_speed", "abilities", "flix", "miniflix"]
        else:
            names = ["diff:" + n for n in difficulty_names()] + ["abilities"]
            if not two_players:
                names.insert(-1, "mode")
    gap, height = (0.064, H // 18) if sim else (0.083, H // 14)
    if simple_screen() and not sim and not two_players:
        gap, height = 0.072, H // 15
    width = int(W * (0.56 if panel_open() else 0.8))
    x = int(W * 0.02) if panel_open() else (W - width) // 2
    return {name: pygame.Rect(x, int(H * (0.16 + i * gap)), width, height)
            for i, name in enumerate(names)}


def side_rows():
    return {key: pygame.Rect(int(W * 0.63), int(H * (0.28 + i * 0.09)),
                             int(W * 0.34), H // 14)
            for i, key in enumerate(ABILITIES)}


def gear_rect(row):
    return pygame.Rect(row.right - row.h, row.y, row.h, row.h)


def toggle_rect(row):
    return pygame.Rect(row.x, row.y, row.w - row.h - 8, row.h)


panel = pygame.Rect(int(W * 0.61), int(H * 0.19), int(W * 0.39), int(H * 0.45))
done_button = pygame.Rect(int(W * 0.66), int(H * 0.55), int(W * 0.29), H // 16)


def gear_rows():
    """The - and + buttons for each setting of the open ability."""
    rows = {}
    for i, name in enumerate(gear_source()["settings"]):
        y = int(H * (0.292 + i * 0.092))
        rows[name] = (pygame.Rect(int(W * 0.64), y, int(W * 0.15), H // 24),
                      pygame.Rect(int(W * 0.82), y, int(W * 0.15), H // 24))
    return rows


def start_button():
    return button(0.72, 0.6)


def ability_buttons():
    """In-game buttons: green's at the bottom, red's (2 players) at the top."""
    found = {}
    if abilities_on:
        keys = [key for key in ABILITIES if enabled[key]]
        for i, key in enumerate([] if sim else keys):
            width, height = int(W * 0.3), H // 18
            found[0, key] = pygame.Rect(W - (i + 1) * width,
                                        H - height - H // 24,
                                        width - 8, height)
            if two_players:
                found[1, key] = pygame.Rect(i * width, 0, width - 8, height)
    return found


def new_aim(side):
    aims[side] = random.uniform(-1, 1)
    rolls[side] = random.random()


def serve(direction):
    global raging, curve, extra, new_ball, take_break
    extra, new_ball, take_break = None, False, False
    raging = False
    curve = 0.0
    global rally
    rally = 0
    ball.center = board.center
    pos[:] = [ball.x, ball.y]
    vel[:] = [random.choice((-1, 1)) * W * CONFIG["start"] / 100,
              direction * H * CONFIG["start"] / 100]
    new_aim(0)
    new_aim(1)


def start_game():
    global state, board, paddle_w, countdown
    scale = CONFIG["map"] / 100
    board = pygame.Rect(0, 0, int(W * scale), int(H * scale))
    board.center = screen.get_rect().center
    paddle_w = int(board.w * CONFIG["paddle"] / 100)
    player.width = top.width = paddle_w
    ball.width = ball.height = max(8, W * CONFIG["ball"] // 100)
    player.centery = board.top + int(board.h * 0.89)
    top.centery = board.top + int(board.h * 0.11)
    player.centerx = top.centerx = board.centerx
    global survived
    survived = 0
    scores[:] = [0, 0]
    active.clear()
    cooling.clear()
    armed.clear()
    serve(1)
    countdown = float(CONFIG["countdown"])
    state = "countdown"


def bot_level(side):
    return level if side == 1 else level2


def bot_numbers(side):
    return BOT if side == 1 else BOT2


def is_bot(side):
    return sim or (side == 1 and not two_players)


def whiffing(side):
    """Advanced bot deciding to miss. Error 100% means every time."""
    if (side == 1 and not sim and not two_players and not endless
            and level == "Perfect"):
        return rolls[side] < 0.02
    return (is_bot(side) and bot_level(side) == "Advanced"
            and rolls[side] < bot_numbers(side)["error"] / 100)


def perfect(side):
    return is_bot(side) and bot_level(side) == "Perfect"


def guide_perfect(side):
    """Slide under the ball, and always be there when it arrives."""
    paddle = top if side == 1 else player
    if (vel[1] < 0) != (side == 1):
        return
    gap = ball.top - top.bottom if side == 1 else player.top - ball.bottom
    if whiffing(side):
        away = board.left if ball.centerx > board.centerx else board.right
        paddle.centerx += round((away - paddle.centerx) * 0.1)
        paddle.clamp_ip(board)
        return
    target = ball.centerx - aims[side] * 0.45 * paddle_w
    pull = 1 if gap < ball.h * 3 else 0.15
    paddle.centerx += round((target - paddle.centerx) * pull)
    paddle.clamp_ip(board)


def move_bot(side, dt):
    if bot_level(side) == "Perfect":
        return  # moved by guide_perfect
    advanced = bot_level(side) == "Advanced"
    if advanced:
        mine = bot_numbers(side)
        speed, predicts = mine["speed"] / 100, mine["predict"]
        error = 0.35  # never misses by accident of aim
    else:
        speed, error, predicts = LEVELS[bot_level(side)]
    paddle = top if side == 1 else player
    coming = vel[1] < 0 if side == 1 else vel[1] > 0
    target = board.centerx  # ball moving away, go back to middle
    if coming:
        gap = ball.top - top.bottom if side == 1 else player.top - ball.bottom
        span = board.w - ball.w
        x = (pos[0] - board.left + vel[0] * max(0, gap / abs(vel[1]))) % (2 * span)
        landing = board.left + (2 * span - x if x > span else x) + ball.w / 2
        target = landing if predicts else ball.centerx
        if whiffing(side):
            away = -1 if landing > board.centerx else 1
            target += away * (paddle_w + ball.w / 2)
        else:
            target += aims[side] * error * paddle_w
    step = speed * W * dt
    paddle.x += round(max(-step, min(step, target - paddle.centerx)))
    paddle.clamp_ip(board)


def rage_speed():
    """How much faster the ball moves right now because of Rage."""
    if not raging:
        return 1.0
    rage = ABILITIES["rage"]
    speed = 1 + rage["power"] / 100
    target = top if vel[1] < 0 else player
    if abs(ball.centery - target.centery) < board.h * rage["zone"] / 100:
        speed *= 1 - rage["brake"] / 100  # time to react
    return speed


def survival():
    """1 player against the Perfect bot: just see how long you last."""
    return endless and not sim and not two_players and level == "Perfect"


def rally_event():
    global rally, new_ball, take_break
    rally += 1
    if rally == 50:  # only once, so there are never more than 2 balls
        new_ball = True
    if rally == 100 and not sim and (online or PREFS["break100"]):
        take_break = True
    if rally % 25 == 10:
        limit = H * (50 if CONFIG["no_max"] else 2.5)
        vel[0] *= 1.33
        vel[1] = max(-limit, min(limit, vel[1] * 1.33))
        banner[:] = ["SPEED UP!", 1.5]
    elif rally % 25 == 0:
        vel[0] = random.choice((-1, 1)) * W * 180
        banner[:] = ["FLING!", 1.5]


def move_ball(dt):
    global state, raging, curve
    # Small steps so a fast ball can't jump through a paddle
    steps = min(400, int(abs(vel[1]) * dt * 3 / (PADDLE_H / 2)) + 1)
    for _ in range(steps):
        fast = rage_speed()
        limit = W * 1.8
        if curve and abs(vel[0]) <= limit:
            vel[0] = max(-limit, min(limit, vel[0] + curve * fast * dt / steps))
        pos[0] += vel[0] * fast * dt / steps
        pos[1] += vel[1] * fast * dt / steps
        span = board.w - ball.w
        bounces, rest = divmod(pos[0] - board.left, span)
        if bounces:  # hit a wall, maybe many times at once
            odd = bounces % 2
            pos[0] = board.left + (span - rest if odd else rest)
            if odd:
                vel[0], curve = -vel[0], -curve
        ball.topleft = (round(pos[0]), round(pos[1]))

        for side in (0, 1):
            if perfect(side):
                guide_perfect(side)

        for paddle, direction in ((player, -1), (top, 1)):
            if (ball.colliderect(paddle) and vel[1] * direction < 0
                    and not whiffing(0 if paddle is player else 1)):
                offset = (ball.centerx - paddle.centerx) / (paddle_w / 2)
                boost = 1 + CONFIG["speed_up"] / 100
                play_sound("hit")
                offset = max(-1, min(1, offset))
                # The closer to the edge, the more extra sideways kick
                vel[0] = W * (0.6 * offset + 0.9 * offset ** 3)
                side = 0 if paddle is player else 1
                raging = (side, "rage") in armed
                curve = 0.0
                if (side, "curve") in armed:
                    # bend back against the way the ball was sent
                    way = -1 if vel[0] > 0 else 1
                    curve = way * W * ABILITIES["curve"]["power"] / 100
                for key in ("rage", "curve"):
                    if (side, key) in armed:
                        armed.remove((side, key))
                        play_sound(key)
                        cooling[side, key] = ABILITIES[key]["cooldown"]
                vel[1] = direction * min(abs(vel[1]) * boost,
                                         H * (50 if CONFIG["no_max"] else 2.5))
                new_aim(1 - side)
                rally_event()
                if survival() and paddle is player:
                    global survived
                    survived += 1
                    record()

        if ball.top > board.bottom or ball.bottom < board.top:
            if survival() and ball.top > board.bottom:
                state = "over"  # one miss ends the run
                return
            if ball.top > board.bottom:
                if endless_1p():
                    scores[0] = 0
                scores[1] += 1
                serve(1)
            else:
                scores[0] += 1
                serve(-1)
            record()
            if max(scores) >= CONFIG["win"] and not endless_1p():
                state = "over"
            return


def swap_balls():
    """Trade places with the second ball, so the same code can move both."""
    global ball, curve, raging
    other_pos, other_vel, other_curve, other_raging, other_rect = extra
    extra[:] = [pos[:], vel[:], curve, raging, ball]
    pos[:], vel[:] = other_pos, other_vel
    curve, raging, ball = other_curve, other_raging, other_rect


def move_balls(dt):
    global extra, new_ball, take_break, state, countdown
    move_ball(dt)
    if extra and state == "play":
        swap_balls()
        move_ball(dt)
        if extra:  # a point removes the second ball
            swap_balls()
    if state != "play":
        return
    if new_ball and not extra:
        new_ball = False
        rect = ball.copy()
        rect.center = board.center
        speed = CONFIG["start"] / 100
        extra = [[rect.x, rect.y],
                 [random.choice((-1, 1)) * W * speed,
                  random.choice((-1, 1)) * H * speed], 0.0, False, rect]
        banner[:] = ["2 BALLS!", 1.5]
    if take_break:
        take_break = False
        state, countdown = "countdown", 5.0
        banner[:] = ["BREAK TIME", 5.0]


def arrives_in(side, rect, speed):
    if (speed[1] < 0) != (side == 1):
        return float("inf")
    gap = rect.top - top.bottom if side == 1 else player.top - rect.bottom
    return max(0, gap) / max(1, abs(speed[1]))


def bot_chase(side, dt):
    """Bots go for whichever ball will reach them first."""
    urgent = extra and arrives_in(side, extra[4], extra[1]) < arrives_in(side, ball, vel)
    if urgent:
        swap_balls()
    move_bot(side, dt)
    if urgent:
        swap_balls()


def preset_name(presets, value):
    for name, preset in presets.items():
        if preset == value:
            return name
    return "Custom"


def next_preset(presets, value, step):
    names = list(presets)
    current = preset_name(presets, value)
    if current == "Custom":
        return presets[names[0 if step > 0 else -1]]
    return presets[names[(names.index(current) + step) % len(names)]]


def change(name, step):
    """Change a setting. step is -1 (left side tapped) or 1 (right side)."""
    global level, level2, abilities_on, gear_open, sim_speed
    if name in ("level", "level2"):
        names = list(LEVELS)
        now = level if name == "level" else level2
        new = names[(names.index(now) + step) % len(names)]
        if name == "level":
            level = new
        else:
            level2 = new
        if (gear_open == "bot" and level != "Advanced"
                or gear_open == "bot2" and level2 != "Advanced"):
            gear_open = None
    elif name == "sim_speed":
        sim_speed = SIM_SPEEDS[(SIM_SPEEDS.index(sim_speed) + step) % len(SIM_SPEEDS)]
    elif name == "ball":
        CONFIG["ball"] = next_preset(BALL_SIZES, CONFIG["ball"], step)
    elif name == "paddle":
        CONFIG["paddle"] = next_preset(PADDLE_SIZES, CONFIG["paddle"], step)
    elif name == "map":
        CONFIG["map"] = next_preset(MAP_SIZES, CONFIG["map"], step)
    elif name == "speed":
        now = (CONFIG["start"], CONFIG["speed_up"])
        CONFIG["start"], CONFIG["speed_up"] = next_preset(SPEEDS, now, step)
    elif name == "abilities":
        abilities_on = not abilities_on
        if not abilities_on and not bot_gear():
            gear_open = None


def use_ability(side, key):
    global slow_owner
    if key in ("rage", "curve"):
        if cooling.get((side, key), 0) <= 0:
            armed.add((side, key))
    elif key not in active and cooling.get((side, key), 0) <= 0:
        slow_owner = side
        play_sound("slowmo")
        active[key] = ABILITIES[key]["seconds"]
        cooling[side, key] = active[key] + ABILITIES[key]["cooldown"]


def tap_panel(point):
    global gear_open, bot_abilities
    if gear_open and not bot_gear():
        for name, rect in preset_buttons().items():
            if rect.collidepoint(point):
                ABILITIES[gear_open].update(PRESETS[gear_open][name])
        if done_button.collidepoint(point):
            gear_open = None
    elif gear_open:
        source = gear_source()
        for name, buttons in gear_rows().items():
            _, low, high, step, _ = source["settings"][name]
            for rect, way in zip(buttons, (-1, 1)):
                if rect.collidepoint(point):
                    source[name] = max(low, min(high, source[name] + way * step))
        if done_button.collidepoint(point):
            gear_open = None
    else:
        if not sim and not two_players and bot_use_button.collidepoint(point):
            bot_abilities = not bot_abilities
        for key, row in side_rows().items():
            if gear_rect(row).collidepoint(point):
                gear_open = key
            elif toggle_rect(row).collidepoint(point):
                enabled[key] = not enabled[key]


def tap_adv_panel(point):
    global adv_panel
    if adv_close.collidepoint(point) or not adv_side.collidepoint(point):
        adv_panel = None if adv_panel == "list" else "list"
    elif adv_panel == "list":
        for key, rect in adv_list().items():
            if rect.collidepoint(point):
                adv_panel = key
    else:
        ability = ABILITIES[adv_panel]
        for name, buttons in adv_number_rows().items():
            _, low, high, step, _ = ability["settings"][name]
            for rect, way in zip(buttons, (-1, 1)):
                if rect.collidepoint(point):
                    ability[name] = max(low, min(high, ability[name] + way * step))


def tap(point):
    global state, two_players, gear_open, sim, sim_speed, adv_panel, more_options
    if state == "menu":
        for name, rect in mode_buttons.items():
            if rect.collidepoint(point):
                two_players = name == "2 Players"
                sim = name == "Simulation"
                more_options = False
                state = "setup"
                gear_open = None
    elif state == "setup":
        if start_button().collidepoint(point):
            start_game()
        elif back_button.collidepoint(point):
            if more_options:
                more_options = False
                if bot_gear():
                    gear_open = None
            else:
                state = "menu"
        elif advanced_button.collidepoint(point):
            if simple_screen():
                more_options = True
            else:
                state = "advanced"
        elif panel_open() and panel.collidepoint(point):
            tap_panel(point)
        else:
            for name, rect in setup_rows().items():
                if not rect.collidepoint(point):
                    continue
                if name.startswith("diff:"):
                    set_difficulty(name[5:])
                    continue
                if name == "mode":
                    global endless
                    endless = not endless
                    continue
                if name in ("flix", "miniflix"):
                    run_flix_test(name == "miniflix")
                    return
                if name in ("level", "level2") and (
                        level if name == "level" else level2) == "Advanced":
                    if gear_rect(rect).collidepoint(point):
                        gear_open = "bot" if name == "level" else "bot2"
                        return
                    rect = toggle_rect(rect)
                change(name, -1 if point[0] < rect.centerx else 1)
    elif state == "advanced":
        if adv_panel:
            tap_adv_panel(point)
            return
        if abilities_adv_button.collidepoint(point):
            adv_panel = "list"
        if back_button.collidepoint(point):
            state = "setup"
        elif reset_button.collidepoint(point):
            CONFIG.update(DEFAULTS)
        for key, rect in advanced_rows().items():
            if rect.collidepoint(point):
                _, low, high, step, _ = ADVANCED[key]
                way = -1 if point[0] < rect.centerx else 1
                if (low, high) == (0, 1):
                    CONFIG[key] = 1 - CONFIG[key]  # on/off switch
                else:
                    CONFIG[key] = max(low, min(high, CONFIG[key] + way * step))
    elif state in ("play", "countdown"):
        if menu_button.collidepoint(point):
            state = "menu"
        elif sim and sim_button.collidepoint(point):
            sim_speed = SIM_SPEEDS[(SIM_SPEEDS.index(sim_speed) + 1) % len(SIM_SPEEDS)]
        for (side, key), rect in ability_buttons().items():
            if state == "play" and rect.collidepoint(point):
                use_ability(side, key)
    elif state == "over":
        if back_button.collidepoint(point):
            state = "menu"
        else:
            start_game()


def drag(event):
    drag_at(event.x * W, event.y * H)


def drag_at(x, y):
    """Each finger moves the paddle on its half, so 2 players can play."""
    buttons = [menu_button, *ability_buttons().values()]
    if sim or any(rect.collidepoint(x, y) for rect in buttons):
        return
    paddle = top if two_players and y < H / 2 else player
    paddle.centerx = int(x)
    paddle.clamp_ip(board)


def bot_use_abilities(side, dt):
    if not (abilities_on and (sim or bot_abilities)):
        return
    near = (ball.centery < board.top + board.h * 0.35 if side == 1
            else ball.centery > board.bottom - board.h * 0.35)
    coming = vel[1] < 0 if side == 1 else vel[1] > 0
    if enabled["slowmo"] and coming and near and random.random() < dt * 1.5:
        use_ability(side, "slowmo")
    if enabled["rage"] and random.random() < dt * 0.4:
        use_ability(side, "rage")
    if enabled["curve"] and random.random() < dt * 0.4:
        use_ability(side, "curve")


def update(dt):
    """One frame of play. Paddles moved by people are never slowed."""
    for timer in (active, cooling):
        for key in list(timer):
            timer[key] -= dt
            if timer[key] <= 0:
                del timer[key]
    speed = 1.0
    if "slowmo" in active:
        speed = 1 - ABILITIES["slowmo"]["power"] / 100
    for side in (0, 1):
        if is_bot(side):
            bot_use_abilities(side, dt)
            # bots are only slowed by a person's slow-mo
            by_person = "slowmo" in active and not is_bot(slow_owner)
            bot_chase(side, dt * speed if by_person else dt)
    move_balls(dt * speed * (TWO_PLAYER_SPEED if two_players else 1))


@functools.lru_cache(maxsize=256)
def render(message, colour, use):
    return use.render(message, True, colour)


def text(message, center, colour=WHITE, use=font):
    image = render(message, tuple(colour), use)
    screen.blit(image, image.get_rect(center=center))


def draw_button(label, rect, colour=None):
    pygame.draw.rect(screen, colour or BUTTON, rect, border_radius=20)
    image = render(label, WHITE, font)
    if image.get_width() > rect.w - 12:  # shrink long labels to fit
        scale = (rect.w - 12) / image.get_width()
        image = pygame.transform.smoothscale(
            image, (rect.w - 12, int(image.get_height() * scale)))
    screen.blit(image, image.get_rect(center=rect.center))


def draw_gear(rect):
    draw_button("", rect)
    centre = pygame.math.Vector2(rect.center)
    size = rect.h * 0.34
    for angle in range(0, 360, 45):
        tooth = pygame.math.Vector2(size, 0).rotate(angle)
        pygame.draw.line(screen, WHITE, centre, centre + tooth, max(4, rect.h // 8))
    pygame.draw.circle(screen, WHITE, rect.center, int(size * 0.7))
    pygame.draw.circle(screen, BUTTON, rect.center, int(size * 0.3))


def draw_panel():
    pygame.draw.rect(screen, (25, 40, 70), panel)
    if not gear_open:
        text("Abilities", (panel.centerx, int(H * 0.23)))
        for key, row in side_rows().items():
            on = enabled[key]
            draw_button(f"{ABILITIES[key]['name']}: {'ON' if on else 'OFF'}",
                        toggle_rect(row), (40, 140, 80) if on else (80, 80, 90))
            draw_gear(gear_rect(row))
        if not sim and not two_players:
            draw_button(f"Bot uses: {'ON' if bot_abilities else 'OFF'}",
                        bot_use_button,
                        (40, 140, 80) if bot_abilities else (80, 80, 90))
        return
    ability = gear_source()
    text("Red bot" if sim and gear_open == "bot" else ability["name"], (panel.centerx, int(H * 0.23)), GREEN)
    if not bot_gear():
        now = current_preset(gear_open)
        for name, rect in preset_buttons().items():
            draw_button(name, rect,
                        (40, 140, 80) if name == now else (80, 80, 90))
        if now == "Custom":
            text("Custom", (panel.centerx, int(H * 0.52)))
        draw_button("Done", done_button)
        return
    for name, (minus, plus) in gear_rows().items():
        label, low, high, _, unit = ability["settings"][name]
        value = ability[name]
        if (low, high) == (0, 1):
            value = "ON" if value else "OFF"
        text(f"{label}: {value}{unit}", (panel.centerx, minus.y - H // 48))
        draw_button("-", minus)
        draw_button("+", plus)
    draw_button("Done", done_button)


def make_sound(samples):
    """Turn numbers from -1 to 1 into a pygame sound."""
    channels = pygame.mixer.get_init()[2]
    data = array.array("h")
    for value in samples:
        data.extend([int(max(-1, min(1, value)) * 32000)] * channels)
    return pygame.mixer.Sound(buffer=data.tobytes())


def tone(freq, seconds, volume, rate):
    """One note that fades out. freq 0 is silence."""
    count = int(rate * seconds)
    return [volume * math.sin(2 * math.pi * freq * i / rate)
            * min(1, i / 100) * (1 - i / count) ** 2 for i in range(count)]


CHORDS = {"C": (262, 330, 392), "Am": (220, 262, 330), "F": (175, 220, 262),
          "G": (196, 247, 294), "Dm": (147, 175, 220), "Em": (165, 196, 247)}
menu_notes = []  # menu loop as separate notes, so it can start anywhere


def build_sounds():
    if not pygame.mixer.get_init():
        return {}
    rate = pygame.mixer.get_init()[0]
    cache = {}

    def note(freq, seconds=0.16, volume=0.35):
        if (freq, seconds, volume) not in cache:
            cache[freq, seconds, volume] = tone(freq, seconds, volume, rate)
        return cache[freq, seconds, volume]

    # Menu: four different sections, each with its own chords and rhythm
    sections = (("C Am F G", (0, 1, 2, 1, 0, 2, 1, 2), 2),
                ("Am F C G", (2, None, 1, 2, 0, None, 1, 0), 2),
                ("F G Em Am", (0, 0, 2, None, 1, 1, 2, None), 4),
                ("Dm G C C", (0, 2, 1, 0, 2, 1, None, 2), 2))
    menu_notes[:] = [note(0 if i is None else CHORDS[name][i] * octave)
                     for chords, pattern, octave in sections
                     for name in chords.split() for i in pattern]
    # In game: steady focused pulse, high enough for phone speakers
    game = []
    length = int(rate * 0.2)
    kick = [0.5 * math.sin(2 * math.pi * 140 * i / rate) * (1 - i / length) ** 4
            for i in range(length)]
    hat = [random.uniform(-0.2, 0.2) * max(0, 1 - i / (length * 0.2)) ** 2
           for i in range(length)]
    for bar, name in enumerate("Am Am F G Am Am Dm Em".split()):
        for beat, i in enumerate((0, 0, 2, 0, 1, 0, 2, 1)):
            lead = 4 if bar % 2 and beat > 5 else 2  # little high fill
            part = note(CHORDS[name][i] * (lead // 2), 0.2, 0.4)
            drum = kick if beat % 4 == 0 else hat if beat % 2 else None
            game += [a + b for a, b in zip(part, drum)] if drum else part
    def sweep(start, end, seconds, noise=0.0, wobble=0.0):
        count, phase, out = int(rate * seconds), 0.0, []
        for i in range(count):
            part = i / count
            freq = start + (end - start) * part
            phase += 2 * math.pi * freq * (1 + wobble * math.sin(part * 60)) / rate
            value = math.sin(phase) * (1 - noise) + random.uniform(-noise, noise)
            out.append(0.6 * value * (1 - part))
        return make_sound(out)

    return {"slowmo": sweep(700, 150, 0.6), "rage": sweep(90, 220, 0.5, 0.5),
            "curve": sweep(300, 800, 0.4, 0, 0.25),
            "hit": make_sound(tone(620, 0.09, 0.8, rate)),
            "menu": None,  # made when it starts playing
            "game": make_sound(game)}


def menu_from_random_spot():
    start = random.randrange(0, len(menu_notes), 8)  # start of a bar
    ordered = menu_notes[start:] + menu_notes[:start]
    return make_sound([value for part in ordered for value in part])


try:
    sounds = build_sounds()
except pygame.error:
    sounds = {}  # no audio: the game still works
music = None
MUSIC_LEVELS = {"menu": 0.85, "game": 0.65}


def play_sound(name):
    if online == "host":
        fx_out.append((fx_out[-1][0] + 1 if fx_out else 1, name))
    if name in sounds:
        sounds[name].set_volume(PREFS["sfx"] / 100)
        sounds[name].play()


def update_music():
    global music
    wanted = "game" if state in ("play", "countdown") else "menu"
    if wanted not in sounds:
        return
    if wanted != music:
        if music:
            sounds[music].stop()
        if wanted == "menu":
            sounds["menu"] = menu_from_random_spot()
        sounds[wanted].play(loops=-1)
        music = wanted
    setting = PREFS["music" if wanted == "menu" else "game_music"]
    sounds[wanted].set_volume(MUSIC_LEVELS[wanted] * setting / 100)


def draw_fire():
    """Flickering flames around the edges of the map."""
    size = max(10, board.w // 14)
    for colour, reach in (((200, 40, 0), 1.6), ((255, 120, 0), 1.0),
                          ((255, 220, 60), 0.5)):
        for y in range(board.top, board.bottom - size, size):
            for x, way in ((board.left, 1), (board.right, -1)):
                tip = x + way * size * reach * random.uniform(0.4, 1.3)
                pygame.draw.polygon(screen, colour, [
                    (x, y), (tip, y + random.uniform(-size, size) / 2),
                    (x, y + size)])
        for x in range(board.left, board.right - size, size):
            for y, way in ((board.top, 1), (board.bottom, -1)):
                tip = y + way * size * reach * random.uniform(0.4, 1.3)
                pygame.draw.polygon(screen, colour, [
                    (x, y), (x + size / 2, tip), (x + size, y)])


def draw_adv_panel():
    pygame.draw.rect(screen, (25, 40, 70), adv_side)
    if adv_panel == "list":
        text("Abilities", (adv_side.centerx, int(H * 0.16)), GREEN)
        for key, rect in adv_list().items():
            draw_button(ABILITIES[key]["name"], rect)
        draw_button("Close", adv_close)
        return
    ability = ABILITIES[adv_panel]
    text(ability["name"], (adv_side.centerx, int(H * 0.16)), GREEN)
    for name, (minus, plus) in adv_number_rows().items():
        label, *_, unit = ability["settings"][name]
        text(f"{label}: {ability[name]}{unit}",
             (adv_side.centerx, minus.y - H // 40))
        draw_button("-", minus)
        draw_button("+", plus)
    draw_button("Back", adv_close)


def draw(flip=True):
    screen.fill(BG)
    if state == "menu":
        text("PING PONG", (W // 2, H // 4), use=big_font)
        for name, rect in mode_buttons.items():
            draw_button(name, rect)
    elif state == "setup":
        title = "ADVANCED" if more_options else "SETTINGS"
        text(title, (W // 2, H // 10), use=big_font)
        now = (CONFIG["start"], CONFIG["speed_up"])
        labels = {
            "level": f"< {'Red bot' if sim else 'Bot'}: {level} >",
            "level2": f"< Green bot: {level2} >",
            "flix": "The Flix Test",
            "mode": f"Mode: {'Endless' if endless else 'Regular'}",
            "miniflix": "Mini Flix Test",
            "sim_speed": f"< Watch speed: {sim_speed}x >",
            "ball": f"< Ball: {preset_name(BALL_SIZES, CONFIG['ball'])} >",
            "paddle": f"< Paddle: {preset_name(PADDLE_SIZES, CONFIG['paddle'])} >",
            "map": f"< Map: {preset_name(MAP_SIZES, CONFIG['map'])} >",
            "speed": f"< Speed: {preset_name(SPEEDS, now)} >",
            "abilities": f"Abilities: {'ON' if abilities_on else 'OFF'}",
        }
        for name, rect in setup_rows().items():
            if name.startswith("diff:"):
                chosen = name[5:] == current_difficulty()
                draw_button(name[5:], rect,
                            (40, 140, 80) if chosen else None)
            elif {"level": level, "level2": level2}.get(name) == "Advanced":
                draw_button(labels[name], toggle_rect(rect))
                draw_gear(gear_rect(rect))
            else:
                draw_button(labels[name], rect,
                            (190, 110, 20) if name.endswith("flix") else None)
        if panel_open():
            draw_panel()
        draw_button("Advanced options" if simple_screen() else "Super advanced",
                    advanced_button)
        draw_button("Start", start_button(), (40, 140, 80))
        draw_button("Back", back_button)
    elif state == "advanced":
        text("SUPER ADVANCED", (W // 2, H // 10))
        for key, rect in advanced_rows().items():
            label, low, high, _, unit = ADVANCED[key]
            value = CONFIG[key]
            if (low, high) == (0, 1):
                value = "ON" if value else "OFF"
            draw_button(f"<  {label}: {value}{unit}  >", rect)
        if CONFIG["no_max"]:
            text("WARNING: may get glitchy!", (W // 2, int(H * 0.755)), RED)
        draw_button("Reset all", reset_button)
        draw_button("Abilities", abilities_adv_button)
        draw_button("Back", back_button)
        if adv_panel:
            draw_adv_panel()
    else:
        pygame.draw.rect(screen, (80, 90, 120), board, 4)
        pygame.draw.line(screen, (80, 90, 120), (board.left, H // 2),
                         (board.right, H // 2), 4)
        if raging:
            draw_fire()
        pygame.draw.rect(screen, GREEN, player)
        pygame.draw.rect(screen, RED, top)
        if raging:
            pygame.draw.circle(screen, (255, 90, 0), ball.center, ball.w)
        colour = (255, 230, 90) if raging else BALL_COLOR
        if curve:
            colour = (200, 110, 255)
        pygame.draw.ellipse(screen, colour, ball)
        if extra:
            pygame.draw.ellipse(screen, BALL_COLOR, extra[4])
        if endless_1p():
            text(f"Score: {run_score()}", (W // 2, H // 2 + H // 12))
        else:
            text(str(scores[1]), (W // 2, H // 2 - H // 12))
            text(str(scores[0]), (W // 2, H // 2 + H // 12))
        if state == "countdown":
            text(str(int(countdown) + 1), (W // 2, int(H * 0.35)), GREEN, big_font)
        if "slowmo" in active:
            text("SLOW-MO", (W // 2, int(H * 0.33)), (120, 180, 255))
        if sim and state != "over":
            draw_button(f"{sim_speed}x", sim_button)
        if state in ("play", "countdown"):
            draw_button("Menu", menu_button)
            for (side, key), rect in ability_buttons().items():
                wait = cooling.get((side, key), 0)
                label = ABILITIES[key]["name"]
                if wait > 0:
                    label += f" {int(wait) + 1}"
                ready = wait <= 0 and key not in active
                colour = (40, 140, 80) if ready else (80, 80, 90)
                if (side, key) in armed:
                    label, colour = "Armed!", (210, 90, 20)
                draw_button(label, rect, colour)
        else:
            if scores[0] > scores[1]:
                winner = "Green wins!" if two_players else "You win!"
            else:
                winner = "Red wins!" if two_players else "Bot wins!"
            if sim:
                winner = "Green bot wins!" if scores[0] > scores[1] else "Red bot wins!"
            if online:
                winner = "You win!" if scores[0] > scores[1] else "You lose"
            if survival():
                winner = f"Score: {survived}"
            text(winner, (W // 2, H // 3))
            text("Tap to leave" if online else "Tap to play again", (W // 2, H * 2 // 3))
            draw_button("Menu", back_button)
    if flip:
        pygame.display.flip()


def splash():
    """8 second loading screen that fades into the menu."""
    picture = pygame.image.load(io.BytesIO(base64.b64decode(PICTURE)), "pfp.png")
    size = int(min(W * 0.7, H * 0.38))
    picture = pygame.transform.smoothscale(picture.convert_alpha(), (size, size))
    cover = pygame.Surface((W, H)).convert()
    for y in range(H):  # black at the top fading to dark blue
        pygame.draw.line(cover, (0, 0, int(80 * y / H)), (0, y), (W, y))
    for line, height in (("made by: FlixerXD", 0.14),
                         ("Subscribe to my youtube!", 0.22),
                         ("youtube.com/@FlixerXD", 0.28)):
        image = font.render(line, True, WHITE)
        if image.get_width() > W * 0.95:
            scale = W * 0.95 / image.get_width()
            image = pygame.transform.smoothscale(
                image, (int(W * 0.95), int(image.get_height() * scale)))
        cover.blit(image, image.get_rect(center=(W // 2, int(H * height))))
    cover.blit(picture, picture.get_rect(center=(W // 2, int(H * 0.6))))

    started = pygame.time.get_ticks()
    while True:
        passed = (pygame.time.get_ticks() - started) / 1000
        if passed >= 8:
            break
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                pygame.quit()
                sys.exit()
        update_music()
        cover.set_alpha(int(255 * min(1, 8 - passed)))  # fade in last second
        draw(flip=False)
        screen.blit(cover, (0, 0))
        pygame.display.flip()
        clock.tick(60)
    pygame.event.clear()  # ignore taps made while loading


# ============ SETTINGS, COLORS AND ONLINE PLAY ============
# Online uses a free public MQTT test relay: no sign-up, but no guarantees.
BROKER, PORT = "broker.hivemq.com", 1883
ONLINE_PROTOCOL = "v3"  # Bump this to separate incompatible app versions.
ROOT = f"flixerxd_pong/{ONLINE_PROTOCOL}/"
MY_ID = "%012x" % random.getrandbits(48)
VERSION_LABEL = "Alpha v1.2.0"

home_buttons = {"Play": button(0.44), "Leaderboard": button(0.55),
                "Account": button(0.66), "Settings": button(0.77)}
online_button = button(0.81)
online_rows = {name: button(0.27 + i * 0.1, 0.85) for i, name in enumerate(
    ("quick", "quick_ab", "create", "join", "ranked"))}
options_rows = {name: button(0.24 + i * 0.09, 0.85) for i, name in enumerate(
    ("bg", "buttons", "ball", "music", "game_music", "sfx", "break100"))}
keys = {str(n): pygame.Rect(W * (8 + 29 * ((n - 1) % 3)) // 100,
                            H * (32 + 10 * ((n - 1) // 3)) // 100,
                            W * 26 // 100, H // 12) for n in range(1, 10)}
keys["0"] = pygame.Rect(W * 37 // 100, H * 62 // 100, W * 26 // 100, H // 12)


def apply_colors():
    global BG, BUTTON, BALL_COLOR
    BG = list(BACKGROUNDS.values())[PREFS["bg"]]
    BUTTON = list(BUTTONS.values())[PREFS["buttons"]]
    BALL_COLOR = list(BALLS.values())[PREFS["ball"]]


# on Android this folder is kept when the app is updated
PREFS_FILE = os.path.join(os.environ.get("ANDROID_PRIVATE", "."),
                          "pong_settings.json")


def save_prefs():
    try:
        with open(PREFS_FILE, "w") as file:
            json.dump(PREFS, file)
    except OSError:
        pass


try:
    with open(PREFS_FILE) as file:
        PREFS.update(json.load(file))
except (OSError, ValueError):
    pass
apply_colors()


def mqtt_text(value):
    data = value.encode()
    return len(data).to_bytes(2, "big") + data


class Relay:
    """A tiny MQTT client that runs in the background."""

    def __init__(self):
        self.inbox = queue.Queue()
        self.sock = None
        self.status = "connecting"
        self.lock = threading.Lock()
        self.outbox = {}  # newest message of each kind, waiting to go
        self.wake = threading.Event()
        threading.Thread(target=self.sender, daemon=True).start()
        threading.Thread(target=self.run, daemon=True).start()

    def packet(self, kind, body):
        size, header = len(body), bytearray([kind])
        while True:
            size, digit = divmod(size, 128)
            header.append(digit | (128 if size else 0))
            if not size:
                break
        try:
            with self.lock:
                self.sock.sendall(bytes(header) + body)
        except (OSError, AttributeError):
            self.status = "offline"

    def sender(self):
        """Sends in the background so a slow network never freezes the game."""
        while self.status != "closed":
            self.wake.wait(0.2)
            self.wake.clear()
            while self.outbox and self.status == "online":
                key = next(iter(self.outbox))
                self.packet(0x30, self.outbox.pop(key))
            if self.status == "closed" and self.sock:
                self.sock.close()

    def run(self):
        try:
            sock = socket.create_connection((BROKER, PORT), timeout=6)
            sock.settimeout(1)
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            self.sock = sock
            self.packet(0x10, mqtt_text("MQTT") + b"\x04\x02\x00\x3c"
                        + mqtt_text("fxd" + MY_ID))
            data, pinged = b"", time.time()
            while self.status != "closed":
                if time.time() - pinged > 25:
                    self.packet(0xC0, b"")
                    pinged = time.time()
                try:
                    chunk = sock.recv(4096)
                    if not chunk:
                        break
                    data += chunk
                except socket.timeout:
                    continue
                data = self.read(data)
        except OSError:
            pass
        if self.status != "closed":
            self.status = "offline"

    def read(self, data):
        while len(data) > 1:
            size, i = 0, 1
            while True:
                if i >= len(data):
                    return data
                size += (data[i] & 127) << (7 * (i - 1))
                i += 1
                if data[i - 1] < 128:
                    break
            if len(data) < i + size:
                return data
            kind, body, data = data[0] >> 4, data[i:i + size], data[i + size:]
            if kind == 2:  # connected
                self.status = "online"
                for topic in ("online", "lobby/#"):
                    self.subscribe(topic)
            elif kind == 3:
                end = 2 + int.from_bytes(body[:2], "big")
                try:
                    message = json.loads(body[end:])
                    if isinstance(message, dict):
                        self.inbox.put((body[2:end].decode(), message))
                except ValueError:
                    pass
        return data

    def subscribe(self, topic):
        self.packet(0x82, b"\x00\x01" + mqtt_text(ROOT + topic) + b"\x00")

    def send(self, topic, message):
        if self.status == "online":
            # a newer position replaces an unsent older one
            key = (topic, message.get("t"), message.get("k"))
            self.outbox[key] = (mqtt_text(ROOT + topic)
                                + json.dumps(message, separators=(",", ":")).encode())
            self.wake.set()

    def close(self):
        for body in list(self.outbox.values()):
            self.packet(0x30, body)  # make sure "bye" goes out
        self.status = "closed"
        if self.sock:
            self.sock.close()


relay = None
online = None  # "host" or "guest" during an online match
saved = None   # your own settings, put back after a match
seen = {}      # player id -> when last heard from
searching = None  # "quick", "quick_ab", "host" (waiting on a code) or "join"
room = code_typed = note = opponent = ""
with_abilities = True
timers = {"presence": 0, "search": 0, "send": 0, "heard": 0, "asked": 0}
fx_out = []
last_ball = None
guest_fx = 0


def open_online():
    global relay, state, note
    state, note = "online", ""
    if relay is None or relay.status in ("offline", "closed"):
        relay = Relay()


def stop_search():
    global searching, room, opponent
    searching, room, opponent = None, "", ""


def begin_match(role, abilities):
    global online, saved, two_players, sim, abilities_on, searching, guest_fx, last_ball
    saved = (dict(CONFIG), {k: dict(v) for k, v in ABILITIES.items()},
             dict(enabled), abilities_on)
    CONFIG.update(DEFAULTS)
    for key in ABILITIES:
        ABILITIES[key].update(PRESETS[key]["Normal"])
        enabled[key] = abilities
    abilities_on, two_players, sim = abilities, True, False
    online, searching, guest_fx, last_ball = role, None, 0, None
    fx_out.clear()
    timers["heard"] = time.time()
    glide["top"] = None
    start_game()


def leave_match(message=""):
    global online, saved, abilities_on, state, note
    if online:
        relay.send(out_topic(), {"t": "bye", "id": MY_ID})
        config, abilities, was_enabled, abilities_on = saved
        CONFIG.update(config)
        for key in abilities:
            ABILITIES[key].update(abilities[key])
        enabled.update(was_enabled)
        online = None
    stop_search()
    state, note = "online", message


def out_topic():
    return f"room/{room}/" + ("guest" if online == "host" else "host")


def online_board():
    """Same shape on every phone."""
    width = min(W, H // 2)
    area = pygame.Rect(0, 0, width, width * 2)
    area.center = screen.get_rect().center
    return area


_start_game = start_game


def start_game():
    global board, paddle_w
    _start_game()
    if online:
        board = online_board()
        paddle_w = int(board.w * CONFIG["paddle"] / 100)
        player.width = top.width = paddle_w
        ball.width = ball.height = board.w * CONFIG["ball"] // 100
        player.centery = board.top + int(board.h * 0.89)
        top.centery = board.top + int(board.h * 0.11)
        player.centerx = top.centerx = board.centerx
        serve(1)
    award_game_achievements()


def across(x):
    return (x - board.left) / board.w


def down(y):
    return (y - board.top) / board.h


def snapshot():
    """What the host tells the guest, in map fractions."""
    global last_ball
    now = time.time()
    place = (across(ball.centerx), down(ball.centery))
    speed = (0, 0)
    if last_ball and state == "play":
        passed = max(0.001, now - last_ball[0])
        speed = tuple((a - b) / passed for a, b in zip(place, last_ball[1]))
        if abs(speed[1]) > 3 or abs(speed[0]) > 4:  # new serve, not real movement
            speed = (0, 0)
    last_ball = (now, place)
    message = {"t": "state", "id": MY_ID, "s": state, "c": countdown,
               **me(),
               "b": [round(v, 4) for v in place], "v": speed, "p": across(player.centerx),
               "sc": scores, "ab": abilities_on, "r": raging, "cu": bool(curve),
               "a": list(active), "ar": [k for s, k in armed if s == 1],
               "cd": {k: t for (s, k), t in cooling.items() if s == 1},
               "fx": fx_out[-5:], "bn": banner[0] if banner[1] > 0 else ""}
    return message


glide = {"top": None}


def apply_snapshot(m):
    """Guest: show the host's game upside down, so you are at the bottom."""
    global state, countdown, raging, curve, abilities_on, guest_fx
    state, countdown, raging = m["s"], m["c"], m["r"]
    curve, abilities_on = 1.0 if m["cu"] else 0.0, m["ab"]
    for key in enabled:
        enabled[key] = abilities_on
    ball.center = (board.left + round(m["b"][0] * board.w),
                   board.top + round((1 - m["b"][1]) * board.h))
    pos[:] = [ball.x, ball.y]
    vel[:] = [m["v"][0] * board.w, -m["v"][1] * board.h]
    glide["top"] = board.left + int(m["p"] * board.w)
    scores[:] = [m["sc"][1], m["sc"][0]]
    active.clear()
    active.update({k: 1 for k in m["a"]})
    armed.clear()
    armed.update((0, k) for k in m["ar"])
    cooling.clear()
    cooling.update({(0, k): t for k, t in m["cd"].items()})
    for number, name in m["fx"]:
        if number > guest_fx:
            guest_fx = number
            play_sound(name)
    if m["bn"]:
        banner[:] = [m["bn"], 0.3]


def handle(topic, m):
    global searching, room, opponent
    now, topic = time.time(), topic[len(ROOT):]
    sender, kind = m.get("id"), m.get("t")
    if sender == MY_ID:
        if topic == "online":
            seen[sender] = now
        return
    if topic == "online":
        seen[sender] = now
    elif topic == f"lobby/{searching}":
        if kind == "seek" and MY_ID < sender and not room:
            # the lower ID hosts and invites the other player
            room, opponent, timers["asked"] = MY_ID, sender, now
            relay.subscribe(f"room/{room}/host")
        if kind == "seek" and sender == opponent and room == MY_ID:
            relay.send(topic, {"t": "invite", "id": MY_ID, "to": sender, **me()})
        elif kind == "invite" and m.get("to") == MY_ID and room != sender:
            room, opponent, timers["asked"] = sender, sender, now
            relay.subscribe(f"room/{room}/guest")
    elif room and topic == f"room/{room}/host":
        if kind == "join" and searching and (not opponent or sender == opponent):
            abilities = (with_abilities if searching == "host"
                         else searching == "quick_ab")
            opponent = sender
            begin_match("host", abilities)
        elif online == "host" and sender == opponent:
            timers["heard"] = now
            if kind == "move":
                glide["top"] = board.left + int(m["x"] * board.w)
            elif kind == "ab" and abilities_on and state == "play" and m["k"] in ABILITIES:
                use_ability(1, m["k"])
            elif kind == "bye":
                leave_match("Opponent left")
    elif room and topic == f"room/{room}/guest":
        if kind == "state" and (searching or online == "guest"):
            if searching:
                opponent = sender
                begin_match("guest", m["ab"])
            if sender == opponent:
                timers["heard"] = now
                apply_snapshot(m)
        elif kind == "bye" and online == "guest" and sender == opponent:
            leave_match("Opponent left")


def net_tick(dt):
    global note, room, opponent
    banner[1] -= dt
    if relay is None:
        return
    now = time.time()
    while not relay.inbox.empty():
        try:
            handle(*relay.inbox.get())
        except (KeyError, TypeError, ValueError, IndexError):
            pass  # ignore broken messages
    if relay.status != "online":
        if online:
            leave_match("Connection lost")
        return
    if now - timers["presence"] > 3:
        timers["presence"] = now
        relay.send("online", {"id": MY_ID, **me()})
    if searching and now - timers["search"] > 0.7:
        timers["search"] = now
        if searching in ("quick", "quick_ab", "ranked"):
            if room and now - timers["asked"] > 5:
                room = opponent = ""  # no answer, look again
            relay.send(f"lobby/{searching}", {"t": "seek", "id": MY_ID, **me()})
        if room and room != MY_ID and searching != "host":
            relay.send(f"room/{room}/host", {"t": "join", "id": MY_ID, **me()})
        if searching == "join" and now - timers["asked"] > 10:
            stop_search()
            note = "No game found with that code"
    if online and now - timers["send"] > 0.033:
        timers["send"] = now
        if online == "host":
            relay.send(out_topic(), snapshot())
        else:
            relay.send(out_topic(), {"t": "move", "id": MY_ID,
                                     "x": across(player.centerx)})
    if online and state != "over" and now - timers["heard"] > 8:
        leave_match("Opponent disconnected")


_update, _use, _buttons, _drag_at = update, use_ability, ability_buttons, drag_at
_tap, _draw = tap, draw


def update(dt):
    if online and glide["top"] is not None:
        top.centerx += round((glide["top"] - top.centerx) * min(1, dt * 18))
        top.clamp_ip(board)
    if online != "guest":
        _update(dt)
    elif state == "play" and time.time() - timers["heard"] < 0.35:
        pos[0] += vel[0] * dt  # smooth the ball between messages
        pos[1] += vel[1] * dt
        if not board.left <= pos[0] <= board.right - ball.w:
            vel[0] = -vel[0]
            pos[0] = max(board.left, min(board.right - ball.w, pos[0]))
        ball.topleft = (round(pos[0]), round(pos[1]))


def use_ability(side, key):
    if online == "guest":
        relay.send(out_topic(), {"t": "ab", "id": MY_ID, "k": key})
    else:
        _use(side, key)


def ability_buttons():
    found = _buttons()
    return {k: v for k, v in found.items() if k[0] == 0} if online else found


def drag(event):
    drag_at(event.x * W, event.y * H)


def drag_at(x, y):
    if not online:
        return _drag_at(x, y)
    if any(r.collidepoint(x, y) for r in [menu_button, *ability_buttons().values()]):
        return
    player.centerx = int(x)
    player.clamp_ip(board)


def tap(point):
    global state, searching, room, code_typed, note, with_abilities
    if state == "home":
        if home_buttons["Play"].collidepoint(point):
            state = "menu"
        elif home_buttons["Settings"].collidepoint(point):
            state = "options"
    elif state == "menu":
        if online_button.collidepoint(point):
            open_online()
        elif back_button.collidepoint(point):
            state = "home"
        else:
            _tap(point)
    elif state == "options":
        if back_button.collidepoint(point):
            state = "home"
        for name, rect in options_rows.items():
            if rect.collidepoint(point):
                step = -1 if point[0] < rect.centerx else 1
                if name == "break100":
                    PREFS[name] = 1 - PREFS[name]
                elif name in ("bg", "buttons", "ball"):
                    choices = {"bg": BACKGROUNDS, "buttons": BUTTONS, "ball": BALLS}
                    PREFS[name] = (PREFS[name] + step) % len(choices[name])
                    apply_colors()
                else:
                    PREFS[name] = max(0, min(100, PREFS[name] + step * 10))
                    if name == "sfx":
                        play_sound("hit")
                save_prefs()
    elif state == "online":
        if back_button.collidepoint(point):
            if searching:
                stop_search()
            else:
                relay.close()
                state = "menu"
        elif not searching and relay.status == "offline" \
                and online_rows["ranked"].collidepoint(point) is False:
            open_online()  # tap to retry
        elif not searching and relay.status == "online":
            note = ""
            if online_rows["quick"].collidepoint(point):
                searching = "quick"
            elif online_rows["quick_ab"].collidepoint(point):
                searching = "quick_ab"
            elif online_rows["create"].collidepoint(point):
                searching = "host"
                room = str(random.randrange(10000, 100000))
                relay.subscribe(f"room/{room}/host")
            elif online_rows["join"].collidepoint(point):
                state, code_typed = "join", ""
        elif searching == "host" and online_rows["join"].collidepoint(point):
            with_abilities = not with_abilities
    elif state == "join":
        if back_button.collidepoint(point):
            state = "online"
        for digit, rect in keys.items():
            if rect.collidepoint(point) and len(code_typed) < 5:
                code_typed += digit
        if len(code_typed) == 5:
            state, searching, room = "online", "join", code_typed
            timers["asked"] = time.time()
            relay.subscribe(f"room/{room}/guest")
    elif online and state == "over":
        leave_match()
    else:
        _tap(point)
        if flix_saved and state == "menu":
            end_flix_test()
        if online and state == "menu":
            leave_match()


def draw(flip=True):
    if state not in ("home", "menu", "options", "online", "join"):
        _draw(False)
        if banner[1] > 0:
            text(banner[0], (W // 2, int(H * 0.42)), (255, 210, 60))
    else:
        screen.fill(BG)
        if state in ("home", "menu"):
            text("PING PONG", (W // 2, H // 4), use=big_font)
            version = font.render(VERSION_LABEL, True, WHITE)
            screen.blit(version, (W - version.get_width() - 12, 12))
            for name, rect in (home_buttons if state == "home" else mode_buttons).items():
                draw_button(name, rect)
            if state == "menu":
                draw_button("Online", online_button)
                draw_button("Back", back_button)
        elif state == "options":
            text("SETTINGS", (W // 2, H // 7), use=big_font)
            labels = {"bg": f"Background: {list(BACKGROUNDS)[PREFS['bg']]}",
                      "buttons": f"Buttons: {list(BUTTONS)[PREFS['buttons']]}",
                      "ball": f"Ball: {list(BALLS)[PREFS['ball']]}",
                      "music": f"Menu music: {PREFS['music']}%",
                      "game_music": f"Game music: {PREFS['game_music']}%",
                      "sfx": f"SFX: {PREFS['sfx']}%",
                      "break100": f"Break at 100: {'ON' if PREFS['break100'] else 'OFF'}"}
            for name, rect in options_rows.items():
                draw_button(f"<  {labels[name]}  >", rect)
            draw_button("Back", back_button)
        elif state == "join":
            text("Enter code", (W // 2, H // 8), use=big_font)
            text(" ".join(code_typed.ljust(5, "_")), (W // 2, H // 4), use=big_font)
            for digit, rect in keys.items():
                draw_button(digit, rect)
            draw_button("Back", back_button)
        else:
            text("ONLINE", (W // 2, H // 10), use=big_font)
            count = sum(time.time() - t < 10 for t in seen.values())
            status = relay.status
            line = (f"Players online: {count}" if status == "online" else
                    "Connecting..." if status == "connecting" else
                    "Offline - tap to retry")
            text(line, (W // 2, int(H * 0.18)))
            if searching == "host":
                text("Your code:", (W // 2, int(H * 0.3)))
                text(room, (W // 2, int(H * 0.4)), GREEN, big_font)
                draw_button(f"Abilities: {'ON' if with_abilities else 'OFF'}",
                            online_rows["join"])
                text("Waiting for player...", (W // 2, int(H * 0.68)))
            elif searching:
                text("Searching..." if searching != "join" else "Joining...",
                     (W // 2, H // 2))
            else:
                names = {"quick": "Quick play", "quick_ab": "Quick play: abilities",
                         "create": "Create code", "join": "Join code",
                         "ranked": "Ranked"}
                for name, rect in online_rows.items():
                    usable = status == "online"
                    draw_button(names[name], rect, None if usable else (80, 80, 90))
                text(note, (W // 2, int(H * 0.77)), RED)
            draw_button("Cancel" if searching else "Back", back_button)
    if flip:
        pygame.display.flip()


def go_back():
    """Android's back button."""
    if state == "home":
        pygame.quit()
        sys.exit()
    elif state in ("play", "countdown"):
        tap(menu_button.center)
    else:
        tap(back_button.center)


# ============ 1.0.0: ACCOUNTS, LEADERBOARDS, RANKED ============
ACCOUNTS_FILE = os.path.join(os.path.dirname(PREFS_FILE), "pong_cloud.json")
NAME_OK = set(string.ascii_letters + string.digits + "-_")
CATEGORIES = ("Easy", "Medium", "Hard", "Insane", "Perfect")
data = {"accounts": {}, "current": None, "players": {}}
try:
    with open(ACCOUNTS_FILE) as file:
        data.update(json.load(file))
except (OSError, ValueError):
    pass
ranked = rated = False
foe = ""
form = {"mode": "Log in", "name": "", "password": "", "field": "name",
        "shift": False, "symbols": False, "message": ""}
board_view = ["Bot", "Easy"]


def save_data():
    try:
        with open(ACCOUNTS_FILE + ".tmp", "w") as file:
            json.dump(data, file)
        os.replace(ACCOUNTS_FILE + ".tmp", ACCOUNTS_FILE)
    except OSError:
        pass


ACHIEVEMENTS = {
    "Player": {"description": "Play a game",
               "colors": ((255, 232, 80), (255, 170, 20))},
    "Owner": {"description": "Reserved for FlixerXD",
              "colors": ((35, 75, 155), (0, 0, 0))},
}


def normalize_account(profile):
    achievements = profile.get("achievements", [])
    if not isinstance(achievements, list):
        achievements = []
    unlocked = [tag for tag in ACHIEVEMENTS if tag in achievements]
    name = profile.get("name")
    is_owner = isinstance(name, str) and name.casefold() == "flixerxd"
    if not is_owner:
        unlocked = [tag for tag in unlocked if tag != "Owner"]
    tag = profile.get("tag")
    if tag not in unlocked:
        tag = None
    changed = (profile.get("achievements") != unlocked
               or profile.get("tag") != tag)
    profile["achievements"] = unlocked
    profile["tag"] = tag
    if is_owner and "Owner" not in unlocked:
        profile["achievements"].append("Owner")
        changed = True
    if changed:
        profile["dirty"] = True
    return changed


def account():
    mine = data["accounts"].get(data["current"])
    if mine:
        normalize_account(mine)
    return mine


_migrated = False
for _profile in data["accounts"].values():
    _migrated = normalize_account(_profile) or _migrated
if _migrated:
    save_data()


def equip_tag(tag):
    mine = account()
    if mine and tag in mine["achievements"]:
        mine["tag"] = None if mine["tag"] == tag else tag
        mine["tag_dirty"] = True
        mine["dirty"] = True
        save_data()


def award_game_achievements():
    mine = account()
    if not mine or not isinstance(mine.get("name"), str):
        return
    unlocked = set(mine["achievements"])
    unlocked.add("Player")
    if mine["name"].casefold() == "flixerxd":
        unlocked.add("Owner")
    if unlocked != set(mine["achievements"]):
        mine["achievements"] = [tag for tag in ACHIEVEMENTS if tag in unlocked]
        mine["dirty"] = True
        save_data()


def me():
    mine = account()
    return {"n": mine["name"], "e": mine["elo"]} if mine else {}


# ---- best scores: only for unchanged presets ----
def fair_run():
    keys_used = ("paddle", "ball", "map", "start", "speed_up", "no_max")
    return (endless_1p() and level in CATEGORIES and not abilities_on
            and all(CONFIG[k] == DEFAULTS[k] for k in keys_used))


def endless_1p():
    return endless and not sim and not two_players and not online


def run_score():
    return survived if level == "Perfect" else scores[0]


def record():
    mine = account()
    if mine and fair_run() and run_score() > mine["best"].get(level, 0):
        mine["best"][level] = run_score()
        mine["dirty"] = True
        save_data()


# ---- ranked ----
def elo_change(mine, theirs, won):
    if won:
        return max(1, 10 + 0.1 * (theirs - mine))
    return -min(100, 10 + 0.25 * max(0, mine - theirs))


def rate(won):
    global rated, note
    mine = account()
    if not (ranked and not rated and mine):
        return
    rated = True
    mine.pop("pending", None)
    change = elo_change(mine["elo"], data["players"].get(foe, ["", 1000])[1], won)
    mine["elo"] = round(max(0, mine["elo"] + change), 1)
    mine["dirty"] = True
    banner[:] = [f"{change:+.1f} ELO", 6.0]
    save_data()


def settle_unfinished():
    """Closing the app during a ranked match counts as a loss."""
    mine = account()
    if mine and "pending" in mine:
        theirs = mine.pop("pending")
        mine["elo"] = round(max(0, mine["elo"] + elo_change(mine["elo"], theirs, False)), 1)
        mine["dirty"] = True


_begin, _leave, _handle, _net = begin_match, leave_match, handle, net_tick


def begin_match(role, abilities):
    global ranked, rated, foe
    ranked, rated, foe = searching == "ranked", False, opponent
    _begin(role, abilities)
    if ranked and account():
        account()["pending"] = data["players"].get(foe, ["", 1000])[1]
        save_data()


def leave_match(message=""):
    global ranked
    if online and ranked and not rated:
        if message == "Opponent left":
            rate(True)
        elif message == "":
            rate(False)
        elif account():
            account().pop("pending", None)  # connection problem: no change
            save_data()
    ranked = False
    _leave(message)


def handle(topic, m):
    name, elo = m.get("n"), m.get("e")
    if (isinstance(name, str) and isinstance(elo, (int, float))
            and 0 < len(name) <= 12 and not set(name) - NAME_OK
            and m.get("id") != MY_ID):
        data["players"][str(m.get("id"))] = [name, elo]
        while len(data["players"]) > 50:
            del data["players"][next(iter(data["players"]))]
    _handle(topic, m)


def net_tick(dt):
    _net(dt)
    cloud_tick()
    if online and ranked and state == "over" and not rated:
        rate(scores[0] > scores[1])


# ---- screens ----
account_buttons = {"Log in": button(0.4), "Sign up": button(0.52),
                   "Log out": button(0.64), "Achievements": button(0.76)}
achievement_rows = {
    "Player": pygame.Rect(W // 20, int(H * 0.38), W * 9 // 10, H // 10),
    "Owner": pygame.Rect(W // 20, int(H * 0.52), W * 9 // 10, H // 10),
}
name_box, pass_box = button(0.17, 0.85), button(0.27, 0.85)
tabs = {"Bot": pygame.Rect(W // 20, H // 6, W * 43 // 100, H // 16),
        "Player": pygame.Rect(W * 52 // 100, H // 6, W * 43 // 100, H // 16)}
category_tabs = {name: pygame.Rect(W * (2 + 19.5 * i) // 100, H // 4,
                                   W * 18 // 100, H // 18)
                 for i, name in enumerate(CATEGORIES)}
_keyboards = {}


def keyboard():
    look = (form["symbols"], form["shift"])
    if look not in _keyboards:
        rows = (["1234567890", "!@#$%^&*()", "-_=+[]{};:", "'\",.<>/?\\|"]
                if form["symbols"] else
                ["1234567890", "qwertyuiop", "asdfghjkl", "zxcvbnm-_"])
        if form["shift"] and not form["symbols"]:
            rows = [r.upper() for r in rows]
        found = {}
        for y, row in enumerate(rows):
            left = (W - len(row) * (W // 10)) // 2
            for x, char in enumerate(row):
                found[char] = pygame.Rect(left + x * (W // 10) + 2,
                                          int(H * (0.46 + y * 0.07)),
                                          W // 10 - 4, int(H * 0.06))
        for i, label in enumerate(("Shift", "#+=", "Space", "Del", "OK")):
            found[label] = pygame.Rect(i * W // 5 + 3, int(H * 0.75),
                                       W // 5 - 6, int(H * 0.065))
        _keyboards[look] = found
    return _keyboards[look]


def type_key(key):
    field = form["field"]
    if key == "Shift":
        form["shift"] = not form["shift"]
    elif key == "#+=":
        form["symbols"] = not form["symbols"]
    elif key == "Del":
        form[field] = form[field][:-1]
    elif key == "OK":
        if field == "name":
            form["field"] = "password"
        else:
            submit_form()
    else:
        char = " " if key == "Space" else key
        if field == "name":
            if char in NAME_OK and len(form["name"]) < 12:
                form["name"] += char
        elif len(form["password"]) < 64:
            form["password"] += char


_tap2, _draw2 = tap, draw


def draw_gradient_text(label, x, y, colors):
    start, end = colors
    steps = max(1, len(label) - 1)
    for i, char in enumerate(label):
        ratio = i / steps
        colour = tuple(round(a + (b - a) * ratio)
                       for a, b in zip(start, end))
        image = font.render(char, True, colour)
        screen.blit(image, (x, y))
        x += image.get_width()


def tap(point):
    global state, searching, note
    if state == "home" and home_buttons["Account"].collidepoint(point):
        state = "account"
    elif state == "home" and home_buttons["Leaderboard"].collidepoint(point):
        state = "board"
    elif state == "account":
        if back_button.collidepoint(point):
            state = "home"
        for label, rect in account_buttons.items():
            if rect.collidepoint(point):
                if label == "Achievements":
                    state = "achievements"
                elif label == "Log out":
                    data["current"] = None
                    save_data()
                else:
                    form.update(mode=label, name="", password="",
                                field="name", message="")
                    state = "keyboard"
    elif state == "achievements":
        if back_button.collidepoint(point):
            state = "account"
        elif account():
            for tag, rect in achievement_rows.items():
                if rect.collidepoint(point):
                    equip_tag(tag)
                    break
    elif state == "keyboard":
        if back_button.collidepoint(point):
            state = "account"
        elif name_box.collidepoint(point):
            form["field"] = "name"
        elif pass_box.collidepoint(point):
            form["field"] = "password"
        for key, rect in keyboard().items():
            if rect.collidepoint(point):
                type_key(key)
                break
    elif state == "board":
        if back_button.collidepoint(point):
            state = "home"
        for name, rect in tabs.items():
            if rect.collidepoint(point):
                board_view[0] = name
        for name, rect in category_tabs.items():
            if rect.collidepoint(point):
                board_view[1] = name
    elif (state == "online" and not searching and relay.status == "online"
          and online_rows["ranked"].collidepoint(point)):
        if account():
            searching, note = "ranked", ""
        else:
            note = "Log in from the main menu first"
    else:
        _tap2(point)


def draw(flip=True):
    mine = account()
    if state == "account":
        screen.fill(BG)
        text("ACCOUNT", (W // 2, H // 9), use=big_font)
        text(f"{mine['name']}  |  {mine['elo']} ELO" if mine else "Not logged in",
             (W // 2, H // 4), GREEN)
        for label, rect in account_buttons.items():
            if mine or label != "Log out":
                draw_button(label, rect)
    elif state == "achievements":
        screen.fill(BG)
        text("ACHIEVEMENTS", (W // 2, H // 9), use=big_font)
        if not mine:
            text("Log in to earn and equip tags", (W // 2, H // 3))
        else:
            text("Tap an unlocked achievement to equip its tag",
                 (W // 2, int(H * 0.25)))
            for tag, rect in achievement_rows.items():
                unlocked = tag in mine["achievements"]
                selected = mine["tag"] == tag
                status = "EQUIPPED" if selected else "UNLOCKED" if unlocked else "LOCKED"
                draw_button(f"{tag}  -  {status}", rect,
                            (40, 140, 80) if selected else None)
                text(ACHIEVEMENTS[tag]["description"],
                     (W // 2, rect.bottom + H // 35))
            text("Tap the equipped tag again to unequip it",
                 (W // 2, int(H * 0.72)))
    elif state == "keyboard":
        screen.fill(BG)
        text(form["mode"], (W // 2, H // 12), use=big_font)
        for field, rect, shown in (("name", name_box, form["name"]),
                                   ("password", pass_box, "*" * len(form["password"]))):
            draw_button(f"{field.title()}: {shown[-20:]}", rect,
                        (40, 140, 80) if form["field"] == field else None)
        text(form["message"], (W // 2, int(H * 0.37)), RED)
        for key, rect in keyboard().items():
            draw_button(key, rect)
    elif state == "board":
        screen.fill(BG)
        text("LEADERBOARD", (W // 2, H // 10), use=big_font)
        for name, rect in tabs.items():
            draw_button(name, rect, (40, 140, 80) if name == board_view[0] else None)
        if board_view[0] == "Bot":
            for name, rect in category_tabs.items():
                draw_button(name, rect,
                            (40, 140, 80) if name == board_view[1] else None)
            text("Endless mode: times survived" if board_view[1] == "Perfect"
                 else "Endless mode: times scored", (W // 2, int(H * 0.33)))
        else:
            text("Ranked Elo, all players", (W // 2, int(H * 0.28)))
        _, rows, error = board_cache.get(board_key(), (0, None, None))
        for i, (name, value, tag) in enumerate(rows or []):
            label = f"{i + 1}. "
            prefix = f"[{tag}] " if tag else ""
            row = font.render(f"{label}{prefix}{name}   {value}", True, WHITE)
            x = (W - row.get_width()) // 2
            y = int(H * (0.39 + i * 0.055)) - row.get_height() // 2
            screen.blit(row, (x, y))
            if tag:
                tag_text = f"[{tag}]"
                tag_x = x + font.size(label)[0]
                if tag == "Owner":
                    outline = font.render(tag_text, True, (130, 155, 200))
                    for offset in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                        screen.blit(outline, (tag_x + offset[0], y + offset[1]))
                draw_gradient_text(tag_text, tag_x, y,
                                   ACHIEVEMENTS[tag]["colors"])
        if not rows:
            text("Can't connect" if error else
                 "Loading..." if rows is None else "No scores yet", (W // 2, H // 2))
    else:
        _draw2(False)
        if state == "home":
            text(mine["name"] if mine else "", (W // 2, int(H * 0.34)))
        elif state == "over" and endless_1p() and not mine:
            text("Log in to save scores", (W // 2, int(H * 0.42)))
    if state in ("account", "achievements", "keyboard", "board"):
        draw_button("Back", back_button)
    if flip:
        pygame.display.flip()


settle_unfinished()


# ============ CLOUD ACCOUNTS (Firebase) ============
# These two values are meant to be inside the app. The database rules
# are what protect the accounts.
API_KEY = "AIzaSyCJGTLrk-C7KyMFdFN0VvBQiTzYxChtjJE"
DB_URL = "https://flixpong-account-system-default-rtdb.firebaseio.com"
AUTH_URL = "https://identitytoolkit.googleapis.com/v1/accounts:"
TOKEN_URL = "https://securetoken.googleapis.com/v1/token?key="
EMAIL_END = "@flixpong.example.com"  # must match the database rules

cloud_results = queue.Queue()
tokens = {}  # uid -> (id token, time it expires)
busy = set()
last_sync = 0
board_cache = {}

try:
    import certifi
    SECURE = ssl.create_default_context(cafile=certifi.where())
except ImportError:
    SECURE = ssl.create_default_context()


class CloudError(Exception):
    pass


def http(url, body=None, method=None, as_form=False):
    headers, sent = {}, None
    if body is not None:
        if as_form:
            sent = urllib.parse.urlencode(body).encode()
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        else:
            sent = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, sent, headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=10, context=SECURE) as reply:
            return json.loads(reply.read())
    except urllib.error.HTTPError as error:
        try:
            detail = json.loads(error.read())["error"]
            raise CloudError(detail["message"] if isinstance(detail, dict) else detail)
        except (ValueError, KeyError, TypeError):
            raise CloudError(f"Server error {error.code}")
    except (OSError, ValueError):
        raise CloudError("OFFLINE")


def background(name, job, done):
    """Run a network job without freezing the game."""
    if name in busy:
        return
    busy.add(name)

    def work():
        try:
            cloud_results.put((name, done, job(), None))
        except Exception as error:  # report it, never crash the game
            cloud_results.put((name, done, None, str(error)))

    threading.Thread(target=work, daemon=True).start()


def token_for(uid, refresh):
    if uid not in tokens or time.time() > tokens[uid][1]:
        reply = http(TOKEN_URL + API_KEY, {"grant_type": "refresh_token",
                     "refresh_token": refresh}, as_form=True)
        tokens[uid] = (reply["id_token"], time.time() + int(reply["expires_in"]) - 60)
    return tokens[uid][0]


def save_profile(uid, profile, token):
    body = {"name": profile["name"], "elo": profile["elo"],
            "best": profile["best"],
            "achievements": profile["achievements"], "tag": profile["tag"]}
    http(f"{DB_URL}/players/{uid}.json?auth={token}", body, "PUT")


def profile_tag(profile):
    tag = profile.get("tag")
    unlocked = profile.get("achievements", [])
    if (not isinstance(tag, str) or tag not in ACHIEVEMENTS
            or not isinstance(unlocked, list)
            or tag not in unlocked):
        return None
    name = profile.get("name")
    if tag == "Owner" and (
            not isinstance(name, str) or name.casefold() != "flixerxd"):
        return None
    return tag


def sign_in(mode, name, password):
    """Runs in the background. Returns (uid, profile)."""
    action = "signUp" if mode == "Sign up" else "signInWithPassword"
    reply = http(AUTH_URL + action + "?key=" + API_KEY,
                 {"email": name.lower() + EMAIL_END, "password": password,
                  "returnSecureToken": True})
    uid, token = reply["localId"], reply["idToken"]
    tokens[uid] = (token, time.time() + int(reply["expiresIn"]) - 60)
    found = http(f"{DB_URL}/players/{uid}.json")
    profile = {"name": name, "elo": 1000, "best": {},
               "achievements": [], "tag": None}
    if found:
        profile.update(found)
    else:
        save_profile(uid, profile, token)
    profile["refresh"] = reply["refreshToken"]  # the password is never saved
    return uid, profile


def submit_form():
    name, password = form["name"], form["password"]
    if not 1 <= len(name) <= 12 or set(name) - NAME_OK:
        form["message"] = "Name: 1-12 letters, numbers, - _"
    elif len(password) < 6:
        form["message"] = "Password needs 6+ characters"
    else:
        form["message"] = "Connecting..."
        mode = form["mode"]
        background("login", lambda: sign_in(mode, name, password), signed_in)


def signed_in(result, error):
    global state
    if error:
        messages = {"EMAIL_EXISTS": "That name is taken",
                    "INVALID_LOGIN_CREDENTIALS": "Wrong name or password",
                    "INVALID_PASSWORD": "Wrong name or password",
                    "EMAIL_NOT_FOUND": "Wrong name or password",
                    "OFFLINE": "No internet connection",
                    "OPERATION_NOT_ALLOWED": "Email sign-in is turned off",
                    "Permission denied": "Database rules blocked it"}
        form["message"] = messages.get(error, error[:36])
        return
    uid, profile = result
    old = data["accounts"].get(uid, {})
    normalize_account(profile)
    if old:
        normalize_account(old)
    if old.get("dirty"):  # keep progress that wasn't uploaded yet
        profile["elo"] = old["elo"]
        for key, value in old["best"].items():
            profile["best"][key] = max(value, profile["best"].get(key, 0))
        profile["achievements"] = list(set(profile.get("achievements", []))
                                       | set(old.get("achievements", [])))
        if old.get("tag_dirty"):
            profile["tag"] = old["tag"]
            profile["tag_dirty"] = True
        profile["dirty"] = True
    if "pending" in old:
        profile["pending"] = old["pending"]
    data["accounts"][uid] = profile
    normalize_account(profile)
    data["current"] = uid
    settle_unfinished()
    save_data()
    form.update(name="", password="", message="")
    if state == "keyboard":
        state = "account"


def refresh_profile():
    """Upload new scores, or fetch what was earned on another phone."""
    uid, mine = data["current"], account()
    if not mine:
        return
    copy = json.loads(json.dumps(mine))

    def job():
        found = http(f"{DB_URL}/players/{uid}.json") or {}
        best = dict(found.get("best", {}))
        for key, value in copy["best"].items():
            best[key] = max(value, best.get(key, 0))
        remote_achievements = found.get("achievements", [])
        if not isinstance(remote_achievements, list):
            remote_achievements = []
        achievements = {tag for tag in remote_achievements
                        if isinstance(tag, str) and tag in ACHIEVEMENTS}
        achievements.update(copy["achievements"])
        if copy["name"].casefold() == "flixerxd":
            achievements.add("Owner")
        if copy.get("tag_dirty"):
            tag = copy["tag"]
        else:
            tag = found.get("tag")
            if not isinstance(tag, str) or tag not in achievements:
                tag = copy["tag"]
        if not isinstance(tag, str) or tag not in achievements:
            tag = None
        if copy.get("dirty"):
            upload = dict(copy)
            upload["best"] = best
            upload["achievements"] = [name for name in ACHIEVEMENTS
                                      if name in achievements]
            upload["tag"] = tag
            save_profile(uid, upload, token_for(uid, copy["refresh"]))
            return copy["elo"], best, upload["achievements"], tag
        return (found.get("elo", copy["elo"]), best,
                [tag for tag in ACHIEVEMENTS if tag in achievements], tag)

    def done(result, error):
        if error:
            return  # tried again later
        elo, best, achievements, tag = result
        for key, value in best.items():
            mine["best"][key] = max(value, mine["best"].get(key, 0))
        mine["achievements"] = [name for name in ACHIEVEMENTS
                                if name in set(mine["achievements"]) | set(achievements)]
        if mine.get("tag") == copy.get("tag"):
            mine["tag"] = tag
            if mine.get("tag_dirty") and tag == copy.get("tag"):
                mine.pop("tag_dirty", None)
        if mine["elo"] == copy["elo"]:  # nothing changed while uploading
            mine["elo"] = elo
            if (mine["best"] == best and mine["achievements"] == achievements
                    and mine["tag"] == tag):
                mine.pop("dirty", None)
        save_data()

    background("sync", job, done)


def fetch_board(key):
    order = "elo" if key == "Player" else "best/" + key

    def job():
        query = urllib.parse.urlencode({"orderBy": f'"{order}"', "limitToLast": 8})
        found = http(f"{DB_URL}/players.json?{query}") or {}
        rows = [(p["name"], p["elo"] if key == "Player"
                 else p.get("best", {}).get(key, 0), profile_tag(p))
                for p in found.values() if isinstance(p, dict) and "name" in p]
        return sorted((r for r in rows if r[1]), key=lambda r: -r[1])

    def done(rows, error):
        board_cache[key] = (time.time(), rows, error)

    background("board" + key, job, done)


def board_key():
    return "Player" if board_view[0] == "Player" else board_view[1]


def cloud_tick():
    global last_sync
    while not cloud_results.empty():
        name, done, result, error = cloud_results.get()
        busy.discard(name)
        done(result, error)
    mine = account()
    idle = state not in ("play", "countdown")
    if mine and idle and time.time() - last_sync > (5 if mine.get("dirty") else 60):
        last_sync = time.time()
        refresh_profile()
    if state == "board":
        cached = board_cache.get(board_key())
        if not cached or time.time() - cached[0] > 15:
            fetch_board(board_key())


# The loading screen picture, stored as text so the game stays one file
PICTURE = """
iVBORw0KGgoAAAANSUhEUgAAAWgAAAFoCAMAAABNO5HnAAABgFBMVEUfZ2ggamomYmpPoK4gbG1a
m+tUZmZSZWbpVV9SY2NTX2A13N1U3OEdW++MmJkpVZeqzNc3pqanFSBVqqpOepIdFRdbCA4FPj6L
uu8wPULiAA9De+n8ABH+ABAhndkFpqb////8ABHZ3+AsLHg/Pz8/fz8/Pz8IOd8AVap/fwBdgX2q
ERG1O0OZREuqqqoAAADm/v7Y/f56/v6s/v4A/f4y/v79ABBP/v4BR/4sdnYAAQJBQUGS/v5Uc3RP
amtmd3gpa2wSc3NmaGgTampTWVlBOjo4NzgMFhdUVVVvpqY1WVq05/ETVfsLJyg1RUgBfn5MiIpR
lZVsh4d0tbYAPfqPx8c3g4MoZ/cA5+jJ6uxumJgBVVUnKCmT5+mt1td35+cGNzd+fn4HWFnS2Nhz
xsfn5+h019cA1tcCR0cAt7iPxv03fHwzdfeIuLmO19evt7cAx8j/AAOOlpcAiIkAp6c8Pj5MaGhB
QDtJifmnp6io2PwAl5gA//9vqPxJycnHx8ihccazAAAAgHRSTlMhX+T/n/8hn/9f5//////////+
A//8/wf//+v/Xpr/AwEl/wOABFj/AwL/D///AwD////////+///+//7//v7+/v7+/f7//v8D//7/
///+A/////////7/////BP//////Av7//////////wn//////wX///8G0v//////Af///z6t45kA
ADeUSURBVHja7Z2JQ9tW9u+FDWTCFpKSNplOO/3NvN/b37MFaRNjLMsLNsYsNsbskLAnbEkJSRNC
kn/9d1fp3qur1bJs0p6ZtgSMY3109D3LPbpSEt1nizOnp7v0D/39/Xfv3r0D7P379xo0nVosFusF
1nP3bn+/Ql+/e3o6s9uFB6V018e5mTmdwV/NQMCQLkCboabxpKGR72cG7txhgIO3ufkLtI3tEsY3
ADEgbPBFcFnQmLTGngHDIO/+fvxGM+92/wItQp7BbKAXv+epSmi6mfYeejeiPNMtOtIFoBcxZOjH
hHFwxAxsSBsrSVfAVjquF4vwU1DIWhiM6bnCro11pOMqonRWMLBcCJBbpsxpO4KNHfvPCRod9ymg
zEP2iznLGEuZe0vtPYiQnWXdIdC7/0aqjFxZc6Cc4s2VdUY4aYwN3LmrdFBDOgH6BvrVO0RZgBEE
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
gg==
"""

splash()

while True:
    dt = min(clock.tick(60) / 1000, 0.05)
    was = state  # so one touch can't press buttons on two screens
    events = pygame.event.get()
    finger_down = [(event.x * W, event.y * H) for event in events
                   if event.type == pygame.FINGERDOWN]
    finger_motion = [(event.x * W, event.y * H) for event in events
                     if event.type == pygame.FINGERMOTION]

    for event in events:
        if event.type == pygame.QUIT:
            pygame.quit()
            sys.exit()
        if event.type == pygame.KEYDOWN and event.key in (pygame.K_AC_BACK,
                                                        pygame.K_ESCAPE):
            go_back()
        if event.type == pygame.MOUSEBUTTONDOWN:
            if (getattr(event, "touch", False)
                    and any(abs(event.pos[0] - point[0]) <= 2
                            and abs(event.pos[1] - point[1]) <= 2
                            for point in finger_down)):
                continue
            if state == was:
                tap(event.pos)
                if state in ("play", "countdown"):
                    drag_at(*event.pos)
        elif event.type == pygame.MOUSEMOTION:
            if (was in ("play", "countdown") and getattr(event, "touch", False)
                    and any(abs(event.pos[0] - point[0]) <= 2
                            and abs(event.pos[1] - point[1]) <= 2
                            for point in finger_motion)):
                continue
            if (state in ("play", "countdown") and state == was
                    and event.buttons[0]):
                drag_at(*event.pos)
        elif event.type == pygame.FINGERDOWN and state == was:
            tap((event.x * W, event.y * H))
            if state in ("play", "countdown"):
                drag(event)
        elif event.type == pygame.FINGERMOTION and state in ("play", "countdown"):
            drag(event)

    if state == "countdown":
        countdown -= dt
        if countdown <= 0:
            state = "play"
    elif state == "play":
        rate = sim_speed if sim else 1
        for _ in range(max(1, int(rate))):
            if state == "play":
                update(dt * min(1, rate))

    update_music()
    net_tick(dt)
    draw()
