#!/bin/bash
# Install (or reinstall) the 15-minute Reddit job-post reader as a launchd job for this user.
# Usage: bash install_reddit_mac.sh /path/to/claude-jobs   (the clone; defaults to the one this script is in)
# Remove with: launchctl bootout gui/$(id -u)/com.claude-jobs.reddit; rm ~/Library/LaunchAgents/com.claude-jobs.reddit.plist
REPO="$(cd "${1:-$(dirname "$0")/..}" && pwd)"
HOME_DIR="$HOME/Library/Application Support/claude-jobs-reddit"
mkdir -p "$HOME_DIR"
SRC="$(dirname "$0")/reddit_mac.sh"
if [ -f "$SRC" ]; then cp "$SRC" "$HOME_DIR/reddit_mac.sh"
else git -C "$REPO" fetch -q origin reddit-feed && git -C "$REPO" show origin/reddit-feed:tools/reddit_mac.sh > "$HOME_DIR/reddit_mac.sh"; fi
PLIST="$HOME/Library/LaunchAgents/com.claude-jobs.reddit.plist"
mkdir -p "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"
cat > "$PLIST" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.claude-jobs.reddit</string>
  <key>ProgramArguments</key><array><string>/bin/bash</string><string>$HOME_DIR/reddit_mac.sh</string><string>$REPO</string></array>
  <key>StartInterval</key><integer>900</integer>
  <key>RunAtLoad</key><true/>
  <key>StandardOutPath</key><string>$HOME/Library/Logs/claude-jobs-reddit.log</string>
  <key>StandardErrorPath</key><string>$HOME/Library/Logs/claude-jobs-reddit.log</string>
  <key>EnvironmentVariables</key><dict><key>PATH</key><string>/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin</string></dict>
</dict></plist>
PL
launchctl bootout "gui/$(id -u)/com.claude-jobs.reddit" 2>/dev/null
launchctl bootstrap "gui/$(id -u)" "$PLIST" && echo "Installed: reads Reddit every 15 minutes (log: ~/Library/Logs/claude-jobs-reddit.log)"
