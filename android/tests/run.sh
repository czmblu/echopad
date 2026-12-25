#!/bin/bash
# Checks of the Security tab that don't need a device. "./run.sh page" also serves the phone page with a fake
# camera on http://127.0.0.1:8781 (https on 8782, code abcde-23456) for 30 minutes, with a fake intercom.
set -e
cd "$(dirname "$0")/.."
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
javac -d "$T" src/io/github/czmblu/echopad/{Lock,Web,Nv21,Mp4Mirror,Hub,Ws,Tls}.java tests/*.java tests/flip/*.java
java -cp "$T" io.github.czmblu.echopad.LockTest
java -cp "$T" io.github.czmblu.echopad.FlipTest
java -cp "$T" io.github.czmblu.echopad.HubTest
if [ "$1" = page ]; then mkdir -p "$T/clips"; java -cp "$T" io.github.czmblu.echopad.PhonePage "${2:-$T/clips}" 1800 ${3:+"$3"}; fi
