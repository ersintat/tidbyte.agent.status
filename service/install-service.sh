#!/bin/bash
# Installs the hub daemon as a launchd service (starts automatically at login).
#   ./service/install-service.sh            install
#   ./service/install-service.sh --remove   remove
#   ./service/install-service.sh --status   status
set -euo pipefail

LABEL="com.tidbyt.agents"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
PROJECT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# Prefer the project venv: the system python3 may not have Pillow.
if [ -n "${PYTHON:-}" ]; then
  PY="$PYTHON"
elif [ -x "$PROJECT/.venv/bin/python" ]; then
  PY="$PROJECT/.venv/bin/python"
else
  PY="$(command -v python3)"
fi

case "${1:-install}" in
  --remove)
    launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
    rm -f "$PLIST"
    echo "removed"
    ;;
  --status)
    launchctl print "gui/$(id -u)/$LABEL" 2>/dev/null | head -20 || echo "not installed"
    ;;
  *)
    mkdir -p "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"
    sed -e "s|__PYTHON__|$PY|g" \
        -e "s|__PROJECT__|$PROJECT|g" \
        -e "s|__HOME__|$HOME|g" \
        "$PROJECT/service/$LABEL.plist" > "$PLIST"
    launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
    launchctl bootstrap "gui/$(id -u)" "$PLIST"
    echo "installed: $PLIST"
    echo "python: $PY"
    echo "log:    $HOME/Library/Logs/tidbyt-agents.log"
    echo "status: ./service/install-service.sh --status"
    ;;
esac
