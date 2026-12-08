#!/bin/bash
# Install (or reinstall) the 30-minute career-site watcher as a launchd job for this user.
# Usage: bash install_watch_mac.sh /path/to/claude-jobs   (the clone; defaults to the one this script is in)
# Remove with: launchctl bootout gui/$(id -u)/com.claude-jobs.watch; rm ~/Library/LaunchAgents/com.claude-jobs.watch.plist
REPO="$(cd "${1:-$(dirname "$0")/..}" && pwd)"
HOME_DIR="$HOME/Library/Application Support/claude-jobs-watch"
mkdir -p "$HOME_DIR"
SRC="$(dirname "$0")/watch_mac.sh"
[ -f "$SRC" ] || git -C "$REPO" show origin/ats-watch:tools/watch_mac.sh > "$HOME_DIR/watch_mac.sh"
[ -f "$SRC" ] && cp "$SRC" "$HOME_DIR/watch_mac.sh"
PLIST="$HOME/Library/LaunchAgents/com.claude-jobs.watch.plist"
mkdir -p "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"
cat > "$PLIST" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.claude-jobs.watch</string>
  <key>ProgramArguments</key><array><string>/bin/bash</string><string>$HOME_DIR/watch_mac.sh</string><string>$REPO</string></array>
  <key>StartCalendarInterval</key><array>
    <dict><key>Minute</key><integer>9</integer></dict>
    <dict><key>Minute</key><integer>39</integer></dict>
  </array>
  <key>RunAtLoad</key><true/>
  <key>StandardOutPath</key><string>$HOME/Library/Logs/claude-jobs-watch.log</string>
  <key>StandardErrorPath</key><string>$HOME/Library/Logs/claude-jobs-watch.log</string>
  <key>EnvironmentVariables</key><dict><key>PATH</key><string>/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin</string></dict>
</dict></plist>
PL
launchctl bootout "gui/$(id -u)/com.claude-jobs.watch" 2>/dev/null
launchctl bootstrap "gui/$(id -u)" "$PLIST" && echo "Installed: runs at :09 and :39 past each hour (log: ~/Library/Logs/claude-jobs-watch.log)"
