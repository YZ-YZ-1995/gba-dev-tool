#!/bin/bash
# Build locally with Apple's Command Line Tools. No package manager required.
set -euo pipefail
cd "$(dirname "$0")"
app="../究极绿宝石开发工具.app"
resources="$app/Contents/Resources"
icons=build/Launcher.iconset
mkdir -p "$app/Contents/MacOS" "$resources" "$icons"
cp Info.plist "$app/Contents/Info.plist"
xcrun clang -fobjc-arc -O2 -Wall -Wextra -Werror -mmacosx-version-min=11.0 \
    -arch arm64 -arch x86_64 -framework Cocoa Launcher.m -o "$app/Contents/MacOS/GBALauncher"
sips -s format png Launcher.svg --out build/Launcher.png >/dev/null
for size in 16 32 128 256 512; do
    sips -z "$size" "$size" build/Launcher.png --out "$icons/icon_${size}x${size}.png" >/dev/null
    sips -z "$((size * 2))" "$((size * 2))" build/Launcher.png --out "$icons/icon_${size}x${size}@2x.png" >/dev/null
done
iconutil -c icns "$icons" -o "$resources/Launcher.icns"
codesign --force --sign - --timestamp=none "$app"
codesign --verify --strict "$app"
echo "已生成 $app"
