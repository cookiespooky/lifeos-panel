#!/usr/bin/env bash
# Install macOS launchd jobs through lifeos-panel server install. Existing tokens are preserved.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
export LIFEOS_VAULT="${1:-${LIFEOS_VAULT:-}}"
[ -n "$LIFEOS_VAULT" ] || { echo "vault required: lifeos-panel server install /path/to/vault" >&2; exit 2; }
LIFEOS_VAULT="$(cd "$LIFEOS_VAULT" && pwd)"
CLI="${LIFEOS_PANEL_CORE_CLI:?run lifeos-panel server install instead}"
PY="${LIFEOS_PANEL_PYTHON:?run lifeos-panel server install instead}"
LABEL="$("$CLI" path launchd).lifeos"
CONF="$("$CLI" path conf)"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
TOKEN_FILE="$CONF/token"
PORT=8790
mkdir -p "$CONF" "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"
if [ ! -s "$TOKEN_FILE" ]; then
  (umask 077; "$PY" -c 'import secrets; print(secrets.token_urlsafe(24))' > "$TOKEN_FILE")
fi
"$PY" - "$PLIST" "$LABEL" "$HERE/lifeos_server.py" "$PORT" "$LIFEOS_VAULT" "$CONF" "$CLI" <<'PYPLIST'
import os, plistlib, sys
from pathlib import Path
plist, label, script, port, vault, conf, cli = sys.argv[1:]
python = sys.executable
log = str(Path.home() / 'Library/Logs/lifeos-server.log')
env = {'LIFEOS_VAULT': vault, 'LIFEOS_CONF': conf, 'LIFEOS_CLI': cli,
       'PATH': os.pathsep.join((str(Path.home() / '.local/bin'), '/usr/local/bin', '/opt/homebrew/bin',
                               str(Path(python).parent), '/usr/bin', '/bin'))}
with open(plist, 'wb') as out:
    plistlib.dump({'Label': label, 'ProgramArguments': [python, script, '--port', port],
                  'WorkingDirectory': vault, 'EnvironmentVariables': env, 'RunAtLoad': True,
                  'KeepAlive': True, 'StandardOutPath': log, 'StandardErrorPath': log}, out)
PYPLIST
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"
sleep 2
if curl -sf "http://127.0.0.1:$PORT/health" >/dev/null; then
  echo "server responds on :$PORT"
else
  echo "server did not respond; log: $HOME/Library/Logs/lifeos-server.log" >&2
  exit 1
fi
echo "plugin address: http://$(scutil --get LocalHostName).local:$PORT"
echo "               http://$(ipconfig getifaddr en0 2>/dev/null || echo '<local IP>'):$PORT"
echo "token file: $TOKEN_FILE"
