#!/bin/bash
# Builds EchoPad.apk without Android Studio or Gradle: aapt2 + javac + d8 + zipalign + apksigner.
#   Needs: a JDK (17+), and from the Android SDK one "platforms;android-NN" and one "build-tools" package
#   in $ANDROID_SDK (default ~/android-sdk).
#   Signing key: $ECHOPAD_KEYSTORE (default ~/.config/echopad-android/release.jks), created on the first build.
#   Keep it safe: updates must be signed with the same key, or Android refuses to install them over the old app.
set -e
cd "$(dirname "$0")"
SDK="${ANDROID_SDK:-$HOME/android-sdk}"
BT="$(ls -d "$SDK"/build-tools/* | sort -V | tail -1)"
JAR="$(ls -d "$SDK"/platforms/android-* | sort -V | tail -1)/android.jar"
VERSION="$(sed -n 's/.*VERSION = "\(.*\)";/\1/p' src/io/github/czmblu/echopad/MainActivity.java)"
CODE="$(echo "$VERSION" | awk -F. '{print $1*10000 + $2*100 + $3}')"
OUT=build
rm -rf "$OUT" && mkdir -p "$OUT/classes" "$OUT/gen"

echo "== resources"
"$BT/aapt2" compile --dir res -o "$OUT/res.zip"
"$BT/aapt2" link -o "$OUT/unsigned.apk" -I "$JAR" --manifest AndroidManifest.xml -A assets \
    --min-sdk-version 24 --target-sdk-version 35 --version-code "$CODE" --version-name "$VERSION" \
    --java "$OUT/gen" "$OUT/res.zip"

echo "== code"
javac -nowarn -Xlint:-options --release 11 -classpath "$JAR" -d "$OUT/classes" \
    $(find src "$OUT/gen" -name '*.java') 2>&1 | grep -v '^Note:' || true
[ -n "$(find "$OUT/classes" -name 'MainActivity.class')" ] || { echo "javac failed"; exit 1; }
"$BT/d8" --min-api 24 --lib "$JAR" --output "$OUT" $(find "$OUT/classes" -name '*.class')
(cd "$OUT" && zip -q unsigned.apk classes.dex)

echo "== signing"
KS="${ECHOPAD_KEYSTORE:-$HOME/.config/echopad-android/release.jks}"
PASS="$KS.pass"
if [ ! -f "$KS" ]; then
    mkdir -p "$(dirname "$KS")"; chmod 700 "$(dirname "$KS")"
    head -c 24 /dev/urandom | base64 | tr -d '/+=' > "$PASS"; chmod 600 "$PASS"
    keytool -genkeypair -keystore "$KS" -storepass:file "$PASS" -keypass:file "$PASS" -alias echopad \
        -keyalg RSA -keysize 3072 -validity 10000 -dname "CN=EchoPad" >/dev/null
    chmod 600 "$KS"
    echo "   new signing key: $KS (password in $PASS). Back them up!"
fi
"$BT/zipalign" -f -p 4 "$OUT/unsigned.apk" "$OUT/aligned.apk"
"$BT/apksigner" sign --ks "$KS" --ks-pass "file:$PASS" --out "EchoPad-$VERSION.apk" "$OUT/aligned.apk"
"$BT/apksigner" verify "EchoPad-$VERSION.apk"
rm -f "EchoPad-$VERSION.apk.idsig"
echo "== done: $(pwd)/EchoPad-$VERSION.apk ($(du -h "EchoPad-$VERSION.apk" | cut -f1))"
