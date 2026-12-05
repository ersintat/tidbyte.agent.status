#!/bin/bash
# Tidbyt Agent Status — one-command hub installation.
#
#   bash setup-hub.sh                    # venv + pillow + hooks + service
#   bash setup-hub.sh --no-service       # prepare only, do not install the service
#   bash setup-hub.sh --no-venv          # use the system python
#   bash setup-hub.sh --api-token X --device-id Y
#
# Prints a "HANDOFF" block at the end; send that block to the other machine.
set -uo pipefail

PROJECT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$PROJECT"

SERVICE=1
VENV=1
API_TOKEN="${TIDBYT_API_TOKEN:-}"
DEVICE_ID="${TIDBYT_DEVICE_ID:-}"

while [ $# -gt 0 ]; do
  case "$1" in
    --no-service) SERVICE=0 ;;
    --no-venv)    VENV=0 ;;
    --api-token)  API_TOKEN="$2"; shift ;;
    --device-id)  DEVICE_ID="$2"; shift ;;
    -h|--help)    sed -n '2,12p' "$0"; exit 0 ;;
    *) echo "unknown argument: $1"; exit 2 ;;
  esac
  shift
done

step() { printf '\n\033[1m▶ %s\033[0m\n' "$*"; }
warn() { printf '  ! %s\n' "$*"; }

step "1/6 Python"
PY="${PYTHON:-$(command -v python3 || true)}"
if [ -z "$PY" ]; then
  echo "python3 not found. Install it: brew install python   (or xcode-select --install)"
  exit 1
fi
"$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3,9) else 1)' \
  || { echo "Python 3.9+ required (found: $("$PY" -V 2>&1))"; exit 1; }
echo "  python: $PY ($("$PY" -V 2>&1))"

step "2/6 Virtualenv + Pillow"
if [ "$VENV" = "1" ]; then
  if [ ! -x ".venv/bin/python" ]; then
    "$PY" -m venv .venv || { warn "could not create the venv, falling back to system python"; VENV=0; }
  fi
  if [ "$VENV" = "1" ]; then
    PY="$PROJECT/.venv/bin/python"
    "$PY" -m pip install --quiet --upgrade pip >/dev/null 2>&1
    "$PY" -m pip install --quiet pillow \
      || warn "could not install pillow (network?) — doctor will report it"
    echo "  venv: $PY"
  fi
fi
if [ "$VENV" = "0" ]; then
  "$PY" -c 'import PIL' 2>/dev/null || {
    echo "  Pillow missing, installing (--user)..."
    "$PY" -m pip install --quiet --user pillow \
      || "$PY" -m pip install --quiet --break-system-packages pillow \
      || warn "Pillow could not be installed: python3 -m pip install --user pillow"
  }
fi
"$PY" -c 'import PIL, PIL.Image; print("  Pillow:", PIL.__version__)' 2>/dev/null \
  || { echo "Rendering does not work without Pillow."; exit 1; }

step "3/6 Health check"
"$PY" doctor.py --role hub | sed 's/^/  /' || true

step "4/6 Hooks + config"
"$PY" install.py --role hub --apply --quiet >/tmp/tidbyt-install.log 2>&1
RC=$?
grep -E "backup|written|config" /tmp/tidbyt-install.log | sed 's/^/  /' || true
[ $RC -ne 0 ] && { echo "install.py failed (exit code $RC)"; exit $RC; }

CFG="$HOME/.tidbyt-agents/config.json"
if [ -n "$API_TOKEN" ] || [ -n "$DEVICE_ID" ]; then
  "$PY" - "$CFG" "$API_TOKEN" "$DEVICE_ID" <<'PYEOF'
import json, sys
cfg_path, tok, dev = sys.argv[1], sys.argv[2], sys.argv[3]
cfg = json.load(open(cfg_path))
if tok:  cfg.setdefault("device", {})["api_token"] = tok
if dev:  cfg.setdefault("device", {})["device_id"] = dev
json.dump(cfg, open(cfg_path, "w"), indent=2)
print("  Tidbyt credentials written to config")
PYEOF
fi

step "5/6 Service"
if [ "$SERVICE" = "1" ]; then
  if launchctl print "gui/$(id -u)/com.tidbyt.agents" >/dev/null 2>&1; then
    warn "service already installed, reloading"
  fi
  PYTHON="$PY" ./service/install-service.sh | sed 's/^/  /'
else
  echo "  skipped (--no-service). Manually: PYTHON=$PY ./service/install-service.sh"
fi

step "6/6 Summary"
"$PY" - "$PROJECT" "$SERVICE" <<'PYEOF'
import json, os, socket, subprocess, sys
project, service = sys.argv[1], sys.argv[2]
cfg_path = os.path.expanduser("~/.tidbyt-agents/config.json")

ip = ""
for iface in ("en0", "en1", "en2"):
    try:
        ip = subprocess.run(["ipconfig", "getifaddr", iface], capture_output=True,
                            text=True, timeout=2).stdout.strip()
        if ip:
            break
    except Exception:
        pass
if not ip:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80)); ip = s.getsockname()[0]; s.close()
    except Exception:
        ip = "?"

host = subprocess.run(["scutil", "--get", "LocalHostName"], capture_output=True,
                      text=True).stdout.strip() or socket.gethostname()
try:
    cfg = json.load(open(cfg_path))
except Exception:
    cfg = {}
daemon = cfg.get("daemon") or {}
device = cfg.get("device") or {}
hooks_ok = "bridge.py" in json.dumps(
    (json.load(open(os.path.expanduser("~/.claude/settings.json")))
     if os.path.exists(os.path.expanduser("~/.claude/settings.json")) else {}))

handoff = {
    "host": host,
    "lan_ip": ip,
    "daemon_url": f"http://{ip}:{daemon.get('port', 7777)}",
    "daemon_token": daemon.get("token", ""),
    "hooks_installed": bool(hooks_ok),
    "tidbyt_device_id": device.get("device_id", ""),
    "tidbyt_token_set": bool(device.get("api_token")),
    "service": "installed" if service == "1" else "skipped",
    "project": project,
}
out = os.path.join(project, "handoff.json")
json.dump(handoff, open(out, "w"), indent=2)

print()
print("=== HANDOFF (send this to the other machine) ===")
print(json.dumps(handoff, indent=2, ensure_ascii=False))
print("=== END ===")
print()
print("Client (second machine) command:")
print(f"  python3 install.py --role client --hub {handoff['daemon_url']} "
      f"--token {handoff['daemon_token']} --label MBA --apply")
if not handoff["tidbyt_token_set"]:
    print("\nWARNING: no Tidbyt API token. Tidbyt app → Settings → API.")
    print(f"Add it: python3 -c \"import json;p='{cfg_path}';c=json.load(open(p));"
          "c['device']['api_token']='TOKEN';c['device']['device_id']='ID';"
          "json.dump(c,open(p,'w'),indent=2)\"")
    print("Then: ./service/install-service.sh")
PYEOF
