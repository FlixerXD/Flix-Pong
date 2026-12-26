[app]
title = Ping Pong
package.name = pingpong
package.domain = com.flixerxd
source.dir = .
source.include_exts = py,png,jpg,jpeg,json,atlas,kv
version = 13.0
requirements = python3==3.11.5,hostpython3==3.11.5,pygame
orientation = portrait
fullscreen = 1

# Online multiplayer uses a public MQTT relay.
android.permissions = INTERNET,ACCESS_NETWORK_STATE
android.minapi = 23
android.api = 35
android.archs = arm64-v8a,armeabi-v7a
android.accept_sdk_license = True

# Pin the Android Python toolchain to a NDK-compatible release.
p4a.branch = v2024.01.21
p4a.commit = v2024.01.21

[buildozer]
log_level = 2
warn_on_root = 1
