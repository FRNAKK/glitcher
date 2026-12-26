#!/bin/bash
# Mount Glitcher-Mac.dmg read-only and run Glitcher from it, as a user who
# double-clicks the app in the .dmg window: command line, then the window
# (must still be alive after 25 s, no traceback in the log).
set -euo pipefail
MNT="$(mktemp -d)"
hdiutil attach -readonly -nobrowse -mountpoint "$MNT" "$1" >/dev/null
trap 'hdiutil detach "$MNT" -force >/dev/null || true' EXIT
ls "$MNT"
APP="$MNT/Glitcher.app"
"$APP/Contents/MacOS/Glitcher" list-effects | head -3
QT_QPA_PLATFORM=offscreen "$APP/Contents/MacOS/Glitcher" &
PID=$!
sleep 25
kill -0 $PID
kill $PID || true
wait $PID 2>/dev/null || true
LOG=~/.image_glitcher/logs/glitcher.log
if [ -f "$LOG" ]; then cat "$LOG"; ! grep -q Traceback "$LOG"; fi
echo "runs from the read-only .dmg"
