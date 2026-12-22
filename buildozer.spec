[app]

title = Dnevnik Pro
package.name = dnevnikpro
package.domain = org.dnevnikpro
source.dir = .
source.include_exts = py,png,jpg,jpeg,kv,atlas,json,ttf,otf
version = 3.8.0
requirements = python3,kivy
orientation = portrait
fullscreen = 0

# Поддержка большинства современных Android-смартфонов.
android.archs = arm64-v8a
android.minapi = 23
android.api = 35
android.accept_sdk_license = True
android.allow_backup = True

[buildozer]
log_level = 2
warn_on_root = 1
