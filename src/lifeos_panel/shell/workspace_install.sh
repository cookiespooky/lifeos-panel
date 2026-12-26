#!/usr/bin/env bash
# Install macOS launchd jobs for the workspace and optional reverse tunnel.
# Run through lifeos-panel workspace install; the executable supplies the core CLI path.
# Each vault uses its own launchd prefix, ports and CONF; repeating replaces its jobs.
set -euo pipefail
export LIFEOS_VAULT="${1:-${LIFEOS_VAULT:-}}"
[ -n "$LIFEOS_VAULT" ] || { echo "vault required: lifeos-panel workspace install /path/to/vault" >&2; exit 2; }
LIFEOS_VAULT="$(cd "$LIFEOS_VAULT" && pwd)"
CLI="${LIFEOS_PANEL_CORE_CLI:?run lifeos-panel workspace install instead}"
PREFIX="$("$CLI" path launchd)"
cfg() { grep -E "^$1:" "$LIFEOS_VAULT/lifeos.yaml" | head -1 | sed -E "s/^$1:[[:space:]]*//; s/[[:space:]]+#.*$//" || true; }
PORT="$(cfg workspace_port)"; PORT="${PORT:-8794}"
TUNNEL="$(cfg workspace_tunnel)"
NODE_DIR="$(dirname "$(command -v node)")"
PY_DIR="$(dirname "$(command -v python3)")"             # Preserve the terminal Python and its dependencies.
PATH_ENV="$HOME/.local/bin:$PY_DIR:$NODE_DIR:/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin"
AGENTS="$HOME/Library/LaunchAgents"
LOGS="$HOME/Library/Logs"

plist() {   # label, arguments; PLIST_ENV supplies additional environment variables.
  local label="$1"; shift
  local args=""; for a in "$@"; do args+="    <string>$a</string>"$'\n'; done
  cat > "$AGENTS/$label.plist" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$label</string>
  <key>ProgramArguments</key>
  <array>
$args  </array>
  <key>WorkingDirectory</key><string>$LIFEOS_VAULT</string>
  <key>EnvironmentVariables</key>
  <dict>
    <key>LIFEOS_VAULT</key><string>$LIFEOS_VAULT</string>
    <key>PATH</key><string>$PATH_ENV</string>
${PLIST_ENV:-}  </dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>20</integer>
  <key>StandardOutPath</key><string>$LOGS/$label.log</string>
  <key>StandardErrorPath</key><string>$LOGS/$label.log</string>
</dict>
</plist>
PL
  launchctl bootout "gui/$(id -u)/$label" 2>/dev/null || true
  launchctl bootstrap "gui/$(id -u)" "$AGENTS/$label.plist"
}

# Replace an existing manual process on this workspace port.
pkill -f "workspace.py run --port $PORT( |$)" 2>/dev/null && sleep 1 || true   # Only this port; another vault uses its own workspace.
# Preserve the selected CONF so another vault never takes the default keys.
CONF_ENV=""; [ -n "${LIFEOS_CONF:-}" ] && CONF_ENV="    <key>LIFEOS_CONF</key><string>$(cd "$LIFEOS_CONF" && pwd)</string>
"
PLIST_ENV="$CONF_ENV" plist "$PREFIX.workspace" /usr/bin/caffeinate -s "$CLI" workspace run --port "$PORT"
for _ in $(seq 20); do curl -sf "http://127.0.0.1:$PORT/login" >/dev/null && break; sleep 0.5; done
curl -sf "http://127.0.0.1:$PORT/login" >/dev/null && echo "workspace: http://127.0.0.1:$PORT/" \
  || { echo "workspace did not respond; log: $LOGS/$PREFIX.workspace.log" >&2; exit 1; }

if [ -z "$TUNNEL" ]; then
  echo "workspace_tunnel is unset in lifeos.yaml; workspace is local only"
  exit 0
fi
KEY="$HOME/.ssh/lifeos_tunnel"
[ -f "$KEY" ] || { echo "key missing $KEY: ssh-keygen -t ed25519 -N '' -f $KEY" >&2; exit 2; }
AUTOSSH="$(command -v autossh)" || { echo "autossh missing: brew install autossh" >&2; exit 2; }
PLIST_ENV="    <key>AUTOSSH_GATETIME</key><string>0</string>
" plist "$PREFIX.workspace-tunnel" "$AUTOSSH" -M 0 -N \
  -o ServerAliveInterval=15 -o ServerAliveCountMax=3 -o ExitOnForwardFailure=yes -o ConnectTimeout=15 \
  -o BatchMode=yes -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes -i "$KEY" \
  -R "127.0.0.1:18794:127.0.0.1:$((PORT + 2))" -R "127.0.0.1:18795:127.0.0.1:$((PORT + 3))" "$TUNNEL"
echo "tunnel: $TUNNEL; log: $LOGS/$PREFIX.workspace-tunnel.log"
