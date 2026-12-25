#!/bin/bash
# Opens the two apps in the iPhone simulator, on the virtual EchoPad and on the Security page with a fake camera,
# and saves the screenshots in ios/build/screens/. Run "ios/build.sh simulator" first.
set -euo pipefail
cd "$(dirname "$0")/.."
OUT="$PWD/ios/build/screens"; mkdir -p "$OUT"
T="$(mktemp -d)"
trap 'kill $(jobs -p) 2>/dev/null || true' EXIT
id="$(xcrun simctl list devices available -j | python3 -c '
import json, sys
d = json.load(sys.stdin)["devices"]
l = [(k, x["udid"], x["name"]) for k in sorted(d) if "iOS" in k for x in d[k] if x["name"].startswith("iPhone")]
print(l[-1], file=sys.stderr); print(l[-1][1])')"
xcrun simctl boot "$id"; xcrun simctl bootstatus "$id" -b > /dev/null
xcrun simctl install "$id" ios/build/simulator/EchoPad.app
xcrun simctl install "$id" ios/build/simulator/EchoPad-Security.app

ECHOPAD_HOME="$T/pad" ECHOPAD_PORT=8799 ECHOPAD_NO_OPEN=1 ECHOPAD_DEMO=1 python3 light/echopad.py > "$OUT/echopad.log" 2>&1 &
mkdir -p "$T/clips" "$T/classes"
javac -d "$T/classes" android/src/io/github/czmblu/echopad/{Lock,Web,Hub,Ws,Tls}.java android/tests/*.java
(cd android && exec java -Djava.awt.headless=true -cp "$T/classes" io.github.czmblu.echopad.PhonePage "$T/clips" 900) > "$OUT/security.log" 2>&1 &
sleep 8
key="$(cat "$T/pad/token" 2>/dev/null || true)"
curl -s -o /dev/null -w 'EchoPad %{http_code}\n' "http://127.0.0.1:8799/?k=$key" || true
curl -s -o /dev/null -w 'Security %{http_code}\n' "http://127.0.0.1:8781/" || true

shot() { # name, app, seconds, arguments
    local n="$1" app="$2" s="$3"; shift 3
    xcrun simctl launch --terminate-running-process "$id" "$app" "$@"
    sleep "$s"
    xcrun simctl io "$id" screenshot "$OUT/$n.png"
    xcrun simctl spawn "$id" launchctl list | grep "UIKitApplication:$app\\[" > /dev/null || { echo "FAIL: $app is not running ($n)"; exit 1; }
}
E=io.github.czmblu.echopad; S=io.github.czmblu.echopad.security
shot echopad-setup $E 15
shot security-setup $S 6
shot echopad $E 20 -address "http://127.0.0.1:8799/?k=$key"
shot security-wrong-code $S 12 -address "http://127.0.0.1:8781/#c=wrong-23456"
# the first address doesn't exist: it must find the second one
shot security $S 15 -address "http://192.0.2.1:8780/#c=abcde-23456&a=127.0.0.1:8781"
shot security-it $S 8 -AppleLanguages "(it)" -address "http://127.0.0.1:8781/#c=abcde-23456"
shot security-offline $S 12 -address "http://127.0.0.1:8999/#c=abcde-23456"
ls -la "$OUT"
