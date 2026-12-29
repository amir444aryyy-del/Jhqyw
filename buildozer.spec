[app]
title = NEBULA RUNNER QUANTUM
package.name = nebularunner
package.domain = org.nebularunner
source.dir = .
icon.filename = %(source.dir)s/assets/icon.png
source.include_exts = py,png,jpg,jpeg,ogg,wav,ttf,dat,json
source.exclude_dirs = .git,.github,.buildozer,bin,__pycache__
version = 2.0.0
requirements = python3,pygame
orientation = portrait
fullscreen = 1

# Android build settings
android.api = 35
android.minapi = 23
android.ndk = 25b
android.arch = arm64-v8a
android.accept_sdk_license = True
android.permissions = VIBRATE
android.private_storage = True

# Pygame uses SDL2 for its Android display/audio backend.
p4a.bootstrap = sdl2
p4a.branch = master

[buildozer]
log_level = 2
warn_on_root = 0
