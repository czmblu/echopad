#!/bin/bash
# Builds the release files in dist/ from the files committed in git (nothing untracked, no personal files):
#   echopad-X.Y.Z.tar.gz          light + full + control packages, with the newest Android app inside light/
#   echopad-control-X.Y.Z.tar.gz  EchoPad Control only (with the virtual EchoPad)
#   EchoPad-A.B.C.apk             the Android app
#   EchoPad-D.E.F.ipa, EchoPad-Security-D.E.F.ipa   the iPhone apps, unsigned, from ios/build/. They are built on GitHub:
#                                 gh run download <run of "iPhone apps"> -n ipa -D ios/build
#   SHA256SUMS.txt
set -e
cd "$(dirname "$0")/.."
VER="$(sed -n 's/^VERSION = "\([^"]*\)".*/\1/p' light/echopadlib/config.py)"
APK="$(ls android/EchoPad-*.apk 2>/dev/null | sort -V | tail -1)"
[ -n "$VER" ] || { echo "No VERSION in light/echopadlib/config.py"; exit 1; }
[ -n "$APK" ] || { echo "No APK in android/: run android/build.sh first"; exit 1; }
IVER="$(cat ios/VERSION)"
for a in EchoPad EchoPad-Security; do [ -f "ios/build/$a-$IVER.ipa" ] || { echo "No ios/build/$a-$IVER.ipa: download it from GitHub first (see the top of this file)"; exit 1; }; done
[ -z "$(git status --porcelain)" ] || { echo "Commit your changes first: the release is built from git"; exit 1; }
rm -rf dist && mkdir -p dist/tmp
TAR="tar -C dist/tmp --owner=0 --group=0 --numeric-owner"      # no user name of whoever builds it

# everything
FULL="dist/tmp/echopad-$VER"
mkdir -p "$FULL"
git ls-files README.md LICENSE THIRD_PARTY.md CHANGELOG.md "docs/*.md" docs/img android/README.md ios/README.md light full control windows | while read -r f; do
    mkdir -p "$FULL/$(dirname "$f")" && cp -p "$f" "$FULL/$f"
done
cp "$APK" "$FULL/light/"
$TAR -czf "dist/echopad-$VER.tar.gz" "echopad-$VER"

# EchoPad Control only
CTL="dist/tmp/echopad-control-$VER"
mkdir -p "$CTL"
cp light/echopad-control.py light/echopad.svg control/install.sh control/uninstall.sh control/README.md LICENSE "$CTL/"
cp light/echopad.py "$CTL/echopad-demo.py"
cp -r light/echopadlib "$CTL/"
find "$CTL" -name __pycache__ -type d -prune -exec rm -rf {} +
$TAR -czf "dist/echopad-control-$VER.tar.gz" "echopad-control-$VER"

# Windows: a zip to extract and double-click (install.cmd), the app files in app/
WIN="dist/tmp/echopad-windows-$VER"
mkdir -p "$WIN/app"
cp windows/install.cmd windows/install-full.cmd windows/install.ps1 windows/uninstall.cmd windows/uninstall.ps1 windows/README.txt LICENSE "$WIN/"
cp light/echopad.py light/echopad-control.py light/echopad.svg light/echopad.ico light/requirements-windows.txt light/echopad-*.png "$APK" "$WIN/app/"
cp -r light/echopadlib "$WIN/app/"
cp -r full/echo-voice "$WIN/app/echo-voice"                  # Echo, for install-full.cmd
cp full/requirements.txt full/requirements-windows.txt "$WIN/app/echo-voice/"
find "$WIN" -name __pycache__ -type d -prune -exec rm -rf {} +
(cd dist/tmp && python3 -c "import shutil; shutil.make_archive('../echopad-windows-$VER', 'zip', '.', 'echopad-windows-$VER')")

cp "$APK" "ios/build/EchoPad-$IVER.ipa" "ios/build/EchoPad-Security-$IVER.ipa" dist/
rm -rf dist/tmp
(cd dist && sha256sum ./*.tar.gz ./*.zip ./*.apk ./*.ipa | sed 's# \./# #' > SHA256SUMS.txt && cat SHA256SUMS.txt)
ls -la dist
