#!/bin/bash
# The server (VPS) only forwards ciphertext to the Mac: the Life OS panel and SSH on :PORT, TLS ends on the Mac (panel-tls.sh).
#
#   HOST=root@<server> ./panel-passthrough.sh          harden the server, nginx stream, forwarding by name, firewall,
#                                                      tunnel users (safe to repeat)
#   HOST=… ./panel-passthrough.sh --off                remove the forwarding and the firewall port (hardening stays)
#
# The root key is KEY (default ~/.ssh/lifeos_vps_root); the server's host key must be in ~/.ssh/known_hosts beforehand
# (docs/setups/remote-panel.md, "server key"). Names and ports come from panel.env (panel-tls.sh init). Tunnel keys: TUNNEL_PUB
# (~/.ssh/lifeos_panel_tunnel.pub) and, if panel.env has SSH_NAME, SSH_TUNNEL_PUB (~/.ssh/lifeos_ssh_tunnel.pub).
#
# What it does on the server:
#   - hardening (HARDEN=0 skips it): SSH login by key only, root by key only, 3 attempts; ufw firewall closes
#     everything but SSH (rate-limited) and :PORT; automatic security updates. After changing sshd it
#     checks with a new connection that key login still works, or undoes the change.
#   - nginx stream: :PORT reads only the name from the TLS hello (ssl_preread) and sends the stream as is to the Mac's tunnel:
#     panel names → 127.0.0.1:TPORT, SSH_NAME → 127.0.0.1:SSH_TPORT; a foreign name or none is cut. The client address goes
#     by PROXY protocol. No connection log. At most LIMIT connections from one address.
#   - tunnel users without a shell: each key can only listen on its own port on 127.0.0.1, no login, no commands.
# The server sees no requests, answers, cookies or SSH: it has no panel key. Runbook: docs/setups/remote-panel.md.
set -euo pipefail
DIR="${DIR:-${LIFEOS_CONF:-$HOME/.config/lifeos}/panel-tls}"
[ -f "$DIR/panel.env" ] && . "$DIR/panel.env"
HOST="${HOST:?HOST=root@<server>}"
KEY="${KEY:-$HOME/.ssh/lifeos_vps_root}"
NAMES="${NAMES:?no panel.env: run panel-tls.sh init first}"
PORT="${PORT:-8443}"
TPORT="${TPORT:-18796}"
TUSER="${TUSER:-paneltunnel}"
PUB="${TUNNEL_PUB:-$HOME/.ssh/lifeos_panel_tunnel.pub}"
SSH_NAME="${SSH_NAME:-}"
SSH_TPORT="${SSH_TPORT:-18797}"
SSH_TUSER="${SSH_TUSER:-sshtunnel}"
SSH_PUB="${SSH_TUNNEL_PUB:-$HOME/.ssh/lifeos_ssh_tunnel.pub}"
HARDEN="${HARDEN:-1}"
LIMIT="${LIMIT:-64}"
MODE=on
[ "${1:-}" = "--off" ] && MODE=off
[ -f "$KEY" ] || { echo "no root key $KEY: ssh-keygen -t ed25519 -f $KEY, then ssh-copy-id (docs/setups/remote-panel.md, step \"Server\")" >&2; exit 2; }
if [ "$MODE" = on ]; then
  [ -s "$PUB" ] || { echo "no tunnel key $PUB: ssh-keygen -t ed25519 -N '' -f ${PUB%.pub}" >&2; exit 2; }
  [ -z "$SSH_NAME" ] || [ -s "$SSH_PUB" ] || { echo "no SSH tunnel key $SSH_PUB: ssh-keygen -t ed25519 -N '' -f ${SSH_PUB%.pub}" >&2; exit 2; }
fi
for k in "$PUB" "$SSH_PUB"; do   # authorized_keys gets one key line: no newlines, no quotes
  [ -s "$k" ] || continue
  [ "$(wc -l < "$k")" -le 1 ] && grep -qE '^ssh-(ed25519|rsa) [A-Za-z0-9+/=]+( [^"]*)?$' "$k" || { echo "odd key $k" >&2; exit 2; }
done

CM="$HOME/.ssh/cm-pp-%C"
OPTS=(-i "$KEY" -F /dev/null -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=yes
      -o UserKnownHostsFile="$HOME/.ssh/known_hosts" -o ForwardAgent=no)
SSHC=(ssh "${OPTS[@]}" -o ControlMaster=auto -o ControlPath="$CM" -o ControlPersist=300 "$HOST")
trap 'ssh -o ControlPath="$CM" -O exit "$HOST" 2>/dev/null || true' EXIT

"${SSHC[@]}" MODE="$MODE" HARDEN="$HARDEN" NAMES="'$NAMES'" PORT="$PORT" TPORT="$TPORT" TUSER="$TUSER" \
  SSH_NAME="'$SSH_NAME'" SSH_TPORT="$SSH_TPORT" SSH_TUSER="$SSH_TUSER" LIMIT="$LIMIT" \
  PUBKEY="'$([ "$MODE" = off ] || cat "$PUB")'" SSH_PUBKEY="'$([ "$MODE" = off ] || [ -z "$SSH_NAME" ] || cat "$SSH_PUB")'" \
  bash -s <<'REMOTE'
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive NEEDRESTART_SUSPEND=1   # no needrestart report after apt
CONF=/etc/nginx/streams-enabled/lifeos-panel.conf

if [ "$MODE" = off ]; then
  rm -f "$CONF"
  nginx -t 2>&1 | tail -1 && systemctl reload nginx
  ! ufw status 2>/dev/null | grep -q "Status: active" || ufw delete allow "$PORT/tcp" >/dev/null 2>&1 || true
  echo "forwarding on :$PORT removed"
  exit 0
fi

# a fresh server's package lists are stale: without update apt looks for removed versions (404)
apt-get update -q >/dev/null

SSHD_PORTS="$(sshd -T 2>/dev/null | awk '$1=="port"{print $2}' | sort -u)"
[ -n "$SSHD_PORTS" ] || SSHD_PORTS=22

if [ "$HARDEN" = 1 ]; then
  echo "--> hardening: sshd by key only"
  # 01- sorts before 50-cloud-init.conf: in sshd the first value wins
  cat > /etc/ssh/sshd_config.d/01-lifeos-harden.conf <<'SSHD'
# panel-passthrough.sh: login by key only (the server password no longer opens SSH)
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitEmptyPasswords no
PermitRootLogin prohibit-password
MaxAuthTries 3
LoginGraceTime 20
X11Forwarding no
SSHD
  mkdir -p /run/sshd
  sshd -t || { rm -f /etc/ssh/sshd_config.d/01-lifeos-harden.conf; echo "sshd -t failed: the sshd hardening is removed" >&2; exit 1; }
  systemctl reload ssh 2>/dev/null || systemctl reload sshd
  sshd -T | grep -E '^(passwordauthentication|kbdinteractiveauthentication|permitrootlogin) ' | sed 's/^/    /'

  echo "--> automatic security updates"
  dpkg -s unattended-upgrades >/dev/null 2>&1 || apt-get install -y -q unattended-upgrades >/dev/null
  printf 'APT::Periodic::Update-Package-Lists "1";\nAPT::Periodic::Unattended-Upgrade "1";\n' > /etc/apt/apt.conf.d/20auto-upgrades

  echo "--> firewall: only SSH ($SSHD_PORTS) and :$PORT"
  command -v ufw >/dev/null || apt-get install -y -q ufw >/dev/null
  ufw default deny incoming >/dev/null
  ufw default allow outgoing >/dev/null
  for p in $SSHD_PORTS; do ufw limit "$p/tcp" >/dev/null; done
fi

echo "--> nginx and the stream module"
FRESH=0
command -v nginx >/dev/null || { apt-get install -y -q nginx >/dev/null; FRESH=1; }
dpkg -s libnginx-mod-stream >/dev/null 2>&1 || apt-get install -y -q --no-upgrade libnginx-mod-stream >/dev/null
ls /etc/nginx/modules-enabled/ | grep -q stream
# a fresh nginx serves a Welcome page on :80: here it is needed only for forwarding
[ "$FRESH" = 1 ] && rm -f /etc/nginx/sites-enabled/default
sed -i 's/^\(\s*\)# *server_tokens off;/\1server_tokens off;/' /etc/nginx/nginx.conf

echo "--> forwarding :$PORT by name"
install -d /etc/nginx/streams-enabled
grep -q 'streams-enabled' /etc/nginx/nginx.conf || {
  cp /etc/nginx/nginx.conf "/etc/nginx/nginx.conf.bak-$(date +%Y-%m-%d)"
  printf '\n# Stream forwarding without decryption (panel-passthrough.sh)\ninclude /etc/nginx/streams-enabled/*.conf;\n' >> /etc/nginx/nginx.conf
}
{
  echo "# Life OS panel: the stream as is to the Mac through a reverse tunnel (panel-passthrough.sh)."
  echo "# The server reads only the name from the TLS hello; no log; no panel key here."
  echo "stream {"
  echo "    limit_conn_zone \$binary_remote_addr zone=lifeos_panel:1m;"
  echo "    map \$ssl_preread_server_name \$lifeos_panel {"
  for n in $NAMES; do echo "        $n 127.0.0.1:$TPORT;"; done
  [ -z "$SSH_NAME" ] || echo "        $SSH_NAME 127.0.0.1:$SSH_TPORT;"
  echo "        default 127.0.0.1:1;   # a foreign name or none: cut"
  echo "    }"
  echo "    server {"
  echo "        listen $PORT;"
  echo "        listen [::]:$PORT;"
  echo "        ssl_preread on;"
  echo "        preread_timeout 10s;"
  echo "        limit_conn lifeos_panel $LIMIT;"
  echo "        proxy_pass \$lifeos_panel;"
  echo "        proxy_protocol on;      # the client address to the Mac, inside the stream before TLS"
  echo "        proxy_connect_timeout 5s;"
  echo "        proxy_timeout 1h;       # the panel event stream and SSH live long"
  echo "    }"
  echo "}"
} > "$CONF.new"
mv "$CONF.new" "$CONF"
if ! nginx -t 2>/tmp/nginx-t.log; then
  cat /tmp/nginx-t.log; rm -f "$CONF"; echo "nginx -t failed: forwarding removed, nginx not reloaded" >&2; exit 1
fi
systemctl reload nginx || systemctl start nginx

if ufw status 2>/dev/null | grep -q "Status: active" || [ "$HARDEN" = 1 ]; then
  ufw allow "$PORT/tcp" >/dev/null
  [ "$HARDEN" = 1 ] && ufw --force enable >/dev/null
  ufw status | sed 's/^/    /'
else
  echo "    ufw not enabled (HARDEN=0): port $PORT is open by whatever is there"
fi

tunnel_user() {   # tunnel_user <name> <port> <key>
  local u="$1" p="$2" k="$3"
  echo "--> tunnel user $u: only 127.0.0.1:$p"
  id "$u" >/dev/null 2>&1 || useradd --system --create-home --home-dir "/var/lib/$u" --shell /usr/sbin/nologin "$u"
  install -d -m 700 -o "$u" -g "$u" "/var/lib/$u/.ssh"
  echo "restrict,port-forwarding,permitlisten=\"127.0.0.1:$p\" $k" > "/var/lib/$u/.ssh/authorized_keys"
  chown "$u:$u" "/var/lib/$u/.ssh/authorized_keys"
  chmod 600 "/var/lib/$u/.ssh/authorized_keys"
  cat > "/etc/ssh/sshd_config.d/61-$u.conf" <<SSHD
# Life OS tunnel from the Mac (panel-passthrough.sh). The Match block lasts to the end of this file.
Match User $u
    AllowTcpForwarding remote
    PermitOpen none
    PermitListen 127.0.0.1:$p
    GatewayPorts no
    X11Forwarding no
    AllowAgentForwarding no
    AllowStreamLocalForwarding no
    PermitTTY no
    PermitUserRC no
    ForceCommand /usr/sbin/nologin
    ClientAliveInterval 15
    ClientAliveCountMax 3
SSHD
}
tunnel_user "$TUSER" "$TPORT" "$PUBKEY"
if [ -n "$SSH_NAME" ]; then
  tunnel_user "$SSH_TUSER" "$SSH_TPORT" "$SSH_PUBKEY"
else
  rm -f "/etc/ssh/sshd_config.d/61-$SSH_TUSER.conf" "/var/lib/$SSH_TUSER/.ssh/authorized_keys" 2>/dev/null || true
fi
mkdir -p /run/sshd
sshd -t
systemctl reload ssh 2>/dev/null || systemctl reload sshd
for u in "$TUSER" ${SSH_NAME:+"$SSH_TUSER"}; do
  echo "    $u: $(sshd -T -C "user=$u,host=mac,addr=203.0.113.1" | grep -E '^(permitlisten|allowtcpforwarding|permittty) ' | tr '\n' ' ')"
done
ss -ltn | grep -E ":$PORT " | head -2
echo "done: :$PORT → 127.0.0.1:$TPORT for $NAMES${SSH_NAME:+; $SSH_NAME → 127.0.0.1:$SSH_TPORT}"
REMOTE

if [ "$MODE" = on ] && [ "$HARDEN" = 1 ]; then
  # a new connection, not the open one: does key login work after hardening? If not, undo it while the old one lives
  if ssh "${OPTS[@]}" -o ControlPath=none -o ConnectTimeout=15 "$HOST" true; then
    echo "--> key login after hardening: works"
  else
    echo "!!! a new key connection failed: the sshd hardening is being removed" >&2
    "${SSHC[@]}" 'rm -f /etc/ssh/sshd_config.d/01-lifeos-harden.conf; systemctl reload ssh 2>/dev/null || systemctl reload sshd'
    exit 1
  fi
fi
