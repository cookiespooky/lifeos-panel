#!/usr/bin/env bash
# The panel's drop box on a server (lifeos/server/drop.py): notes the phone seals while the hub is off. Safe to repeat.
#
#   HOST=root@<server> ORIGIN=https://<panel>:8443 VHOST=/etc/nginx/sites-available/<stats site> lifeos/server/drop_deploy.sh
#
# KEY (default ~/.ssh/id_ed25519) — the SSH key for HOST. VHOST is the nginx site of the stats service: the drop box
# lives on its origin, so the panel's connect-src already allows it. What it does on the server:
#   - user lifeosdrop without a shell; /opt/lifeos-drop/drop.py; /var/lib/lifeos-drop (700, the sealed items);
#   - /etc/lifeos-drop/env (600): only the token's sha256 and the panel origin — the token itself stays in CONF/drop-token;
#   - systemd unit lifeos-drop: 127.0.0.1:8792, no new privileges, the file system read-only but its folder;
#   - in VHOST, before `location / {`: `location = /drop` with a rate limit and a 300 KB body cap; nginx -t, else undone.
# The hub takes the items over SSH as root (`lifeos drop pull`); the service never reads or returns them.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
HOST="${HOST:?HOST=root@<server>}"
ORIGIN="${ORIGIN:?ORIGIN=https://<panel host>:<port>, the panel origin}"
VHOST="${VHOST:?VHOST=/etc/nginx/sites-available/<the stats site>}"
KEY="${KEY:-$HOME/.ssh/id_ed25519}"
CONF="${LIFEOS_CONF:-$HOME/.config/lifeos}"
SSH=(ssh -o BatchMode=yes -o ConnectTimeout=20 -i "$KEY" "$HOST")

case "$ORIGIN" in https://*) ;; *) echo "ORIGIN must be https://…" >&2; exit 2 ;; esac
TOKEN_FILE="$CONF/drop-token"
if [ ! -s "$TOKEN_FILE" ]; then
  mkdir -p "$CONF"; (umask 077; openssl rand -hex 32 > "$TOKEN_FILE")
  echo "write token made: $TOKEN_FILE"
fi
HASH="$(tr -d '\r\n' < "$TOKEN_FILE" | openssl dgst -sha256 -r | cut -d' ' -f1)"

scp -q -o BatchMode=yes -i "$KEY" "$HERE/drop.py" "$HOST:/tmp/lifeos-drop.py"
"${SSH[@]}" "HASH='$HASH' ORIGIN='$ORIGIN' VHOST='$VHOST' bash -s" <<'REMOTE'
set -euo pipefail
id lifeosdrop >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin lifeosdrop
install -d -m 755 /opt/lifeos-drop
install -m 644 /tmp/lifeos-drop.py /opt/lifeos-drop/drop.py && rm -f /tmp/lifeos-drop.py
install -d -m 700 -o lifeosdrop -g lifeosdrop /var/lib/lifeos-drop
install -d -m 755 /etc/lifeos-drop
umask 077
printf 'TOKEN_SHA256=%s\nORIGIN=%s\nDIR=/var/lib/lifeos-drop\nLISTEN=127.0.0.1:8792\n' "$HASH" "$ORIGIN" > /etc/lifeos-drop/env
chmod 600 /etc/lifeos-drop/env
cat > /etc/systemd/system/lifeos-drop.service <<UNIT
[Unit]
Description=LifeOS — the panel's drop box (sealed notes only)
After=network.target

[Service]
User=lifeosdrop
EnvironmentFile=/etc/lifeos-drop/env
ExecStart=/usr/bin/python3 /opt/lifeos-drop/drop.py
Restart=always
RestartSec=5
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
ReadWritePaths=/var/lib/lifeos-drop

[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
systemctl enable --now lifeos-drop >/dev/null 2>&1
systemctl restart lifeos-drop

[ -f "$VHOST" ] || { echo "no $VHOST" >&2; exit 1; }
if ! grep -q 'location = /drop' "$VHOST"; then
  cp -p "$VHOST" "$VHOST.bak-drop"
  python3 - "$VHOST" <<'PY'
import sys, re
p = sys.argv[1]
s = open(p, encoding="utf-8").read()
zone = "limit_req_zone $binary_remote_addr zone=lifeos_drop:1m rate=30r/m;\n"
block = ("    # The panel's drop box: sealed notes from the phone while the hub is off (lifeos-drop, write only).\n"
         "    location = /drop {\n        limit_req zone=lifeos_drop burst=10 nodelay;\n        client_max_body_size 300k;\n"
         "        proxy_pass http://127.0.0.1:8792;\n        proxy_read_timeout 20s;\n    }\n")
m = re.search(r"^\s*location / \{", s, re.M)
if not m:
    sys.exit("no `location / {` to put /drop before")
s = s[:m.start()] + block + s[m.start():]
if "limit_req_zone $binary_remote_addr zone=lifeos_drop" not in s:   # not just "zone=…": the block above names it too
    s = zone + s
open(p, "w", encoding="utf-8", newline="\n").write(s)
PY
  if ! out="$(nginx -t 2>&1)"; then
    echo "$out" | grep -v 'syntax is ok\|test is successful' >&2
    mv "$VHOST.bak-drop" "$VHOST"; echo "nginx rejected the drop block: undone" >&2; exit 1
  fi
  systemctl reload nginx
fi
sleep 1
systemctl is-active lifeos-drop
REMOTE
echo "drop box: $ORIGIN → the stats site /drop → lifeos-drop on $HOST; token in $TOKEN_FILE"
