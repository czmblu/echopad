"""Checks that every example phrase in full/COMMANDS.md is understood by Echo's command parser.

Only the parser runs: nothing is said, played or done on the PC. It needs Echo's own Python, for example
    ~/.local/share/echo-voice/venv/bin/python tools/check_commands.py [path/to/echo-voice]
(the default is the copy in full/echo-voice). Exit code 1 if a phrase isn't understood.
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ECHO = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(ROOT, "full", "echo-voice")
sys.path.insert(0, ECHO)
sys.argv = [sys.argv[0]]
import echo_voice as ev  # noqa: E402

# phrases that are only a part of a command, or that stand for one only together with the row's other words
SKIP = {"off"}

md = open(os.path.join(ROOT, "full", "COMMANDS.md"), encoding="utf-8").read()
phrases = []
for quoted in re.findall(r'"([^"]{3,80})"', md):
    parts = re.split(r"\s*/\s*(?=[A-Za-z])", quoted) if " / " in quoted else [quoted]
    phrases += [p.replace("…", "call mum").strip(" ?!.") for p in parts]

bad = []
for p in dict.fromkeys(phrases):
    if p.lower() in SKIP or p.lower().startswith("hey echo"):
        continue
    intent, sure = ev.parse_intent(p), ev.intent_confidence(p)
    if intent in ("unknown", "robot_hint") or sure < 3:
        bad.append((p, intent, round(sure, 1)))

print(f"{len(phrases)} phrases, {len(bad)} not understood")
for p, intent, sure in bad:
    print(f"  {p!r}: {intent} ({sure})")
sys.exit(1 if bad else 0)
