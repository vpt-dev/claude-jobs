#!/bin/bash
# Install jobd's 5-minute tick on this Mac (launchd). Runs alongside the current system; changes nothing else.
# Usage: bash tools/install_jobd_mac.sh            (from the claude-jobs folder)
#        bash tools/install_jobd_mac.sh --uninstall
set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"
LABEL=com.vptdev.jobd.tick
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
DATA="${JOBD_HOME:-$HOME/jobd-data}"
PY="$(command -v python3)"
if [ "${1:-}" = "--uninstall" ]; then
  launchctl bootout "gui/$(id -u)" "$PLIST" 2>/dev/null || true
  rm -f "$PLIST"; echo "removed $LABEL (data kept in $DATA)"; exit 0
fi
mkdir -p "$DATA/logs" "$HOME/Library/LaunchAgents"
cat > "$PLIST" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key><array><string>$PY</string><string>-m</string><string>jobd.jobctl</string><string>--as</string><string>schedule</string><string>tick</string></array>
  <key>WorkingDirectory</key><string>$REPO</string>
  <key>EnvironmentVariables</key><dict><key>JOBD_HOME</key><string>$DATA</string></dict>
  <key>StartInterval</key><integer>300</integer>
  <key>RunAtLoad</key><true/>
  <key>StandardOutPath</key><string>$DATA/logs/tick.log</string>
  <key>StandardErrorPath</key><string>$DATA/logs/tick.err</string>
</dict></plist>
PL
launchctl bootout "gui/$(id -u)" "$PLIST" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"
echo "installed $LABEL: every 5 minutes, data in $DATA"
