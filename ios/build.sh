#!/bin/bash
# Builds EchoPad and EchoPad Security for iPhone and iPad, without an Xcode project. Needs a Mac with Xcode
# (on GitHub: Actions → iPhone apps). "ios/build.sh" makes the two unsigned .ipa files, to sign with Sideloadly or
# SideStore; "ios/build.sh simulator" makes the two .app for the simulator in ios/build/simulator/.
set -euo pipefail
cd "$(dirname "$0")"
VER="$(cat VERSION)"
if [ "${1:-}" = simulator ]; then SDK=iphonesimulator; TARGET="$(uname -m)-apple-ios15.0-simulator"; PLATFORM=iPhoneSimulator; OUT=build/simulator
else SDK=iphoneos; TARGET=arm64-apple-ios15.0; PLATFORM=iPhoneOS; OUT=build/device; fi
rm -rf "$OUT" && mkdir -p "$OUT"

# name, executable, bundle id, icon, compiler flags
make_app() {
    local name="$1" exe="$2" id="$3" icon="$4"; shift 4
    local app="$OUT/$exe.app" tmp="$OUT/$exe.tmp"
    mkdir -p "$app" "$tmp/Assets.xcassets/AppIcon.appiconset"
    xcrun -sdk "$SDK" swiftc -target "$TARGET" -swift-version 5 -O -whole-module-optimization -parse-as-library \
        -module-name "${exe//-/}" "$@" Sources/*.swift -o "$app/$exe"
    cp "$icon" "$tmp/Assets.xcassets/AppIcon.appiconset/icon.png"
    echo '{"images":[{"filename":"icon.png","idiom":"universal","platform":"ios","size":"1024x1024"}],"info":{"author":"xcode","version":1}}' \
        > "$tmp/Assets.xcassets/AppIcon.appiconset/Contents.json"
    echo '{"info":{"author":"xcode","version":1}}' > "$tmp/Assets.xcassets/Contents.json"
    xcrun actool "$tmp/Assets.xcassets" --compile "$app" --platform "$SDK" --minimum-deployment-target 15.0 \
        --target-device iphone --target-device ipad --app-icon AppIcon --output-partial-info-plist "$tmp/icon.plist" > "$tmp/actool.log" \
        || { cat "$tmp/actool.log"; return 1; }
    sed -e "s/@NAME@/$name/g" -e "s/@EXE@/$exe/g" -e "s/@ID@/$id/g" -e "s/@VERSION@/$VER/g" -e "s/@PLATFORM@/$PLATFORM/g" Info.plist > "$app/Info.plist"
    # the panel is made for a wide screen, like on an Echo Show: EchoPad is landscape only
    if [ "$exe" = EchoPad ]; then sed -i '' '/InterfaceOrientationPortrait/d' "$app/Info.plist"; fi
    /usr/libexec/PlistBuddy -c "Merge $tmp/icon.plist" "$app/Info.plist"
    plutil -lint "$app/Info.plist"
    printf 'APPL????' > "$app/PkgInfo"
    if [ "$SDK" = iphonesimulator ]; then codesign --force --sign - "$app"
    else
        mkdir -p "$tmp/Payload" && cp -R "$app" "$tmp/Payload/"
        (cd "$tmp" && zip -qry "../../$exe-$VER.ipa" Payload)
        echo "ios/build/$exe-$VER.ipa"
    fi
    rm -rf "$tmp"
}

make_app "EchoPad" EchoPad io.github.czmblu.echopad EchoPad.png
make_app "EchoPad Security" EchoPad-Security io.github.czmblu.echopad.security EchoPadSecurity.png -D SECURITY
