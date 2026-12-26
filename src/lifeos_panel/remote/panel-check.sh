#!/bin/bash
# Check the panel from outside, as a phone would: through the server, with a device certificate and without. Never tries to log in.
#
#   IP=<server> ./panel-check.sh [device]   default: mac-check (the device whose key stays on the Mac)
#   SSH_CERT=… SSH_KEY=… IP=… ./panel-check.sh  SSH through the server too (on the administrator's computer)
#
# Names and ports come from panel.env. Each line is what should be; at the end "all as expected" or the mismatches.
# Runbook: docs/setups/remote-panel.md.
set -uo pipefail
DIR="${DIR:-${LIFEOS_CONF:-$HOME/.config/lifeos}/panel-tls}"
HERE="$(cd "$(dirname "$0")" && pwd)"
[ -f "$DIR/panel.env" ] && . "$DIR/panel.env"
DEV="${1:-mac-check}"
IP="${IP:?server IP: IP=192.0.2.4 ./panel-check.sh [device]}"
set -- $NAMES; NAME="$1"; PNAME="${2:-$1}"
PORT="${PORT:-8443}"; TPORT="${TPORT:-18796}"; SSH_TPORT="${SSH_TPORT:-18797}"; SSH_NAME="${SSH_NAME:-}"
IFACE="${IFACE:-$(route -n get 1.1.1.1 2>/dev/null | awk '/interface:/{print $2}')}"   # around a VPN, if there is one: IFACE=en0
base=(curl -s --noproxy '*' --interface "$IFACE" --max-time 15 --cacert "$DIR/root-ca.crt"
      --resolve "$NAME:$PORT:$IP" --resolve "$PNAME:$PORT:$IP")
dev=(--cert "$DIR/devices/$DEV.crt" --key "$DIR/devices/$DEV.key")
BAD=()

expect() {   # expect <what> <expected> <got>
  if [ "$2" = "$3" ]; then echo "  ✓ $1: $3"; else echo "  ✗ $1: expected $2, got $3"; BAD+=("$1"); fi
}
code() { "$@" -o /dev/null -w '%{http_code}' 2>/dev/null; echo ":$?"; }
closed() { nc -z -G 4 ${IFACE:+-b "$IFACE"} "$IP" "$1" >/dev/null 2>&1 && echo open || echo closed; }   # around a VPN: it "opens" any port

echo "Panel"
[ -f "$DIR/devices/$DEV.key" ] || echo "  ! no key for $DEV on the Mac: checks with a certificate will fail (./panel-tls.sh device mac-check)"
expect "without a device certificate: TLS cut" "000:56" "$(code "${base[@]}" "https://$NAME:$PORT/")"
expect "with a certificate: to the login" "302:0" "$(code "${base[@]}" "${dev[@]}" "https://$NAME:$PORT/")"
expect "data without login: 401" "401:0" "$(code "${base[@]}" "${dev[@]}" -H 'X-Workspace: 1' -H "Origin: https://$NAME:$PORT" "https://$NAME:$PORT/api/state")"
expect "pages: data without login: 401" "401:0" "$(code "${base[@]}" "${dev[@]}" "https://$PNAME:$PORT/api/page?id=today")"
expect "a swapped name in the request: 421" "421:0" "$(code "${base[@]}" "${dev[@]}" -H "Host: $PNAME:$PORT" "https://$NAME:$PORT/")"
hsts="$("${base[@]}" "${dev[@]}" -o /dev/null -D - "https://$NAME:$PORT/" 2>/dev/null | tr -d '\r' | awk -F': ' 'tolower($1)=="strict-transport-security"{print $2}')"
expect "HSTS" "max-age=31536000" "$hsts"
expect "a foreign name on :$PORT: cut" "000:35" "$(code curl -sk --noproxy '*' --interface "$IFACE" --max-time 10 --resolve "example.com:$PORT:$IP" "https://example.com:$PORT/")"
expect "no name (bare IP): cut" "000:35" "$(code curl -sk --noproxy '*' --interface "$IFACE" --max-time 10 "https://$IP:$PORT/")"
issuer="$(echo | openssl s_client -connect "$IP:$PORT" -servername "$NAME" 2>/dev/null | openssl x509 -noout -issuer 2>/dev/null | sed 's/^issuer= *//;s/ = /=/g;s|^/||')"   # LibreSSL writes /CN=…, OpenSSL 3 CN = …
expect "panel certificate: own root" "CN=Life OS panel root ($NAME)" "$issuer"
# DNS around the VPN too: a VPN on the Mac may intercept port 53 and answer only A (CAA empty although records exist)
SRC="$(ipconfig getifaddr "$IFACE")"
for n in "$NAME" "$PNAME"; do   # SSH_NAME needs no DNS: the client goes to the server IP; the panel name's CAA covers the subdomain too
  expect "CAA $n: nobody" '0 issue ";"' "$(dig +short -b "$SRC" CAA "$n" @8.8.8.8 | head -1)"
  expect "A $n: the server" "$IP" "$(dig +short -b "$SRC" A "$n" @8.8.8.8 | tail -1)"
done

if [ -n "$SSH_NAME" ]; then
  echo "SSH through the server"
  r="$(echo | openssl s_client -connect "$IP:$PORT" -servername "$SSH_NAME" 2>&1 | grep -c '^SSH-2.0')"
  expect "$SSH_NAME without a certificate: no sshd banner" "0" "$r"
  if [ -n "${SSH_CERT:-}" ] && [ -n "${SSH_KEY:-}" ]; then
    py="$(for p in "$HOME/.local/bin/python3" /opt/homebrew/bin/python3 /usr/local/bin/python3 python3; do "$p" -c 'import ssl' 2>/dev/null && { echo "$p"; break; }; done)"
    b="$( (sleep 3) | SSH_CERT="$SSH_CERT" SSH_KEY="$SSH_KEY" "$py" "$HERE/panel-ssh.py" connect "$IP" "$PORT" 2>/dev/null | head -1 | cut -c1-7)"
    expect "$SSH_NAME with a certificate: sshd banner" "SSH-2.0" "$b"
  else
    echo "  · not checked with a certificate: SSH_CERT and SSH_KEY live on the administrator's computer"
  fi
fi

echo "Server"
pw="$(ssh -F /dev/null -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=10 -o PreferredAuthentications=none \
      "root@$IP" true 2>&1 | grep -o 'Permission denied ([^)]*)')"
expect "server SSH: key only" "Permission denied (publickey)" "$pw"
for p in 80 443 "$TPORT" "$SSH_TPORT"; do expect "port $p from outside" "closed" "$(closed "$p")"; done

[ ${#BAD[@]} -eq 0 ] && echo "all as expected" || { echo "mismatches: ${#BAD[@]}"; exit 1; }
