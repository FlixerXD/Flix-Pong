[app]
title = FlixerXD Ping Pong
package.name = flixpong
package.domain = com.flixerxd
source.dir = .
source.include_exts = py,png
version = 1.2.1
requirements = python3,pygame==2.5.2,cython==0.29.36,openssl,certifi
icon.filename = %(source.dir)s/icon.png
presplash.color = #000000
orientation = portrait
fullscreen = 1
android.permissions = INTERNET
android.api = 34
android.minapi = 21
android.ndk = 25b
android.archs = arm64-v8a, armeabi-v7a
android.accept_sdk_license = True
p4a.bootstrap = sdl2
p4a.local_recipes = p4a-recipes
p4a.branch = v2024.01.21

[buildozer]
log_level = 2
warn_on_root = 0
