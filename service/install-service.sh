#!/bin/bash
# Hub daemon'ını launchd servisi olarak kurar (Mac açılınca kendiliğinden başlar).
#   ./service/install-service.sh            kur
#   ./service/install-service.sh --remove   kaldır
#   ./service/install-service.sh --status   durum
set -euo pipefail

LABEL="com.tidbyt.agents"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
PROJECT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# Proje venv'i varsa onu kullan: sistem python3'ünde Pillow olmayabilir.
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
    echo "kaldırıldı"
    ;;
  --status)
    launchctl print "gui/$(id -u)/$LABEL" 2>/dev/null | head -20 || echo "kurulu değil"
    ;;
  *)
    mkdir -p "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"
    sed -e "s|__PYTHON__|$PY|g" \
        -e "s|__PROJECT__|$PROJECT|g" \
        -e "s|__HOME__|$HOME|g" \
        "$PROJECT/service/$LABEL.plist" > "$PLIST"
    launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
    launchctl bootstrap "gui/$(id -u)" "$PLIST"
    echo "kuruldu: $PLIST"
    echo "python: $PY"
    echo "log:    $HOME/Library/Logs/tidbyt-agents.log"
    echo "durum:  ./service/install-service.sh --status"
    ;;
esac
