#!/bin/bash
# The Life OS panel from outside without trusting the server: TLS ends on the Mac (Caddy), entry only from devices with a certificate.
#
#   ./panel-tls.sh init                  panel root, device root, panel certificate; settings → panel.env
#   ./panel-tls.sh config                rewrite panel.env from variables (roots untouched), then server
#   ./panel-tls.sh server                reissue the panel certificate (yearly, after a name change; same root)
#   ./panel-tls.sh device <name>         a phone for the panel: an iPhone profile (.mobileconfig) or Android files (.p12, root)
#   ./panel-tls.sh handed <name>         files handed over and installed: wipe the key, .p12, password, profile from the Mac
#   ./panel-tls.sh ssh-device <name> [csr|-]  an administrator's computer for SSH through the server (best with its CSR; - reads stdin)
#   ./panel-tls.sh revoke <name>         the device is no longer let in, at once (panel and SSH)
#   ./panel-tls.sh list                  devices, expiry dates
#   ./panel-tls.sh caddyfile             build the Caddyfile from the device list and restart Caddy
#   ./panel-tls.sh install | uninstall   launchd services: Caddy, the tunnel to the server, the SSH gateway and its tunnel
#
# Everything lives in $DIR (default ~/.config/lifeos/panel-tls, 700): root keys never leave the Mac. The panel root
# is limited to the panel names (nameConstraints) and vouches for no IP address, so even on a phone it cannot
# vouch for someone else's site. Runbook: docs/setups/remote-panel.md.
set -euo pipefail
DIR="${DIR:-${LIFEOS_CONF:-$HOME/.config/lifeos}/panel-tls}"
HERE="$(cd "$(dirname "$0")" && pwd)"
# Environment variables beat panel.env: that is how config changes one setting and leaves the rest
_SAVED="$(export -p | grep -E ' (NAMES|PORT|LISTEN|WS_PORT|SHELL_PORT|PAGES_PORT|LABEL|TUNNEL|TPORT|SSH_NAME|SSH_LISTEN|SSH_TARGET|SSH_TUNNEL|SSH_TPORT)=' || true)"
[ -f "$DIR/panel.env" ] && . "$DIR/panel.env"
eval "$_SAVED"

lifeos_path() { command -v lifeos >/dev/null && lifeos path 2>/dev/null | sed -n "s/^$1=//p" | head -1 || true; }
if [ -z "${WS_PORT:-}" ]; then              # the panel port comes from the installation's lifeos.yaml (lifeos path → vault)
  _v="$(lifeos_path vault)"
  WS_PORT="$( [ -n "$_v" ] && awk '/^workspace_port:/{print $2; exit}' "$_v/lifeos.yaml" 2>/dev/null || true)"
  WS_PORT="${WS_PORT:-8794}"
fi
NAMES="${NAMES:-}"
PORT="${PORT:-8443}"                        # the port on the server, also in the panel address
LISTEN="${LISTEN:-127.0.0.1:$PORT}"         # where Caddy listens on the Mac (the tunnel leads here); the port equals PORT:
                                            # Caddy listens on the port of the site address, and the site address carries the port the phone sees
SHELL_PORT="${SHELL_PORT:-$((WS_PORT + 2))}"  # the panel's login-only ports: +2 shell, +3 pages
PAGES_PORT="${PAGES_PORT:-$((WS_PORT + 3))}"
_l="$(lifeos_path launchd)"
LABEL="${LABEL:-${_l:-lifeos}.panel-tls}"   # services: $LABEL (Caddy), -tunnel, -ssh, -ssh-tunnel
TUNNEL="${TUNNEL:-}"                        # paneltunnel@<server>
TPORT="${TPORT:-18796}"                     # the tunnel port on the server (the server's 127.0.0.1 only)
SSH_NAME="${SSH_NAME:-}"                    # empty: no SSH through the server
SSH_LISTEN="${SSH_LISTEN:-127.0.0.1:8444}"
SSH_TARGET="${SSH_TARGET:-127.0.0.1:22}"
SSH_TUNNEL="${SSH_TUNNEL:-${TUNNEL:+sshtunnel@${TUNNEL#*@}}}"
SSH_TPORT="${SSH_TPORT:-18797}"
OSSL="${OSSL:-$(command -v openssl)}"
CADDY="${CADDY:-$(command -v caddy || true)}"
SSH="${SSH:-/usr/bin/ssh}"
umask 077
mkdir -p "$DIR/devices" "$DIR/ssh-devices" "$DIR/revoked"
chmod 700 "$DIR"
cd "$DIR"

is_windows() { case "$(uname -s 2>/dev/null)" in MINGW*|MSYS*|CYGWIN*) return 0 ;; esac; return 1; }
die() { echo "$*" >&2; exit 1; }
first_name() { set -- $NAMES; echo "$1"; }
second_name() { set -- $NAMES; echo "${2:-}"; }
need_names() { [ -n "$NAMES" ] || die 'set NAMES, the panel name and its pages name: NAMES="os.example.ru os-pages.example.ru"'; }
valid_name() { case "$1" in *[!a-z0-9-]*|''|-*) die "a name is lowercase Latin letters, digits, hyphen: $1" ;; esac; }
python() {   # python3 with the ssl module; /usr/bin/python3 without Xcode tools is a stub
  local p
  for p in "${PY:-}" "$HOME/.local/bin/python3" /opt/homebrew/bin/python3 /usr/local/bin/python3 "$(command -v python3 || true)"; do
    [ -n "$p" ] && [ -x "$p" ] && "$p" -c 'import ssl' 2>/dev/null && { echo "$p"; return; }
  done
  die "no python3 with ssl (PY=<path>)"
}

check_ssh_name() {   # the SSH name must sit under a panel name, or the root will not vouch for it
  [ -z "$SSH_NAME" ] && return
  local n
  for n in $NAMES; do case "$SSH_NAME" in *."$n") return ;; esac; done
  die "SSH_NAME=$SSH_NAME — must be a subdomain of the panel name, e.g. ssh.$(first_name)"
}

write_env() {
  {
    echo "# panel-tls.sh: this installation's settings; change with <VARIABLE>=… ./panel-tls.sh config"
    for v in NAMES PORT LISTEN SHELL_PORT PAGES_PORT LABEL TUNNEL TPORT SSH_NAME SSH_LISTEN SSH_TARGET SSH_TUNNEL SSH_TPORT; do
      printf '%s="%s"\n' "$v" "${!v}"
    done
  } > panel.env
}

# Extensions go through a file in $DIR, not <(…): a native openssl.exe on Windows cannot open /dev/fd/N.
extfile() { printf "$@" > ext.tmp; }
uuid() { command -v uuidgen >/dev/null && uuidgen || "$(python)" -c 'import uuid; print(str(uuid.uuid4()).upper())'; }

issue() {   # issue <file> <name…>: a key and a certificate from the panel root
  local out="$1" san="" n; shift
  for n in "$@"; do san="${san:+$san,}DNS:$n"; done
  "$OSSL" ecparam -name prime256v1 -genkey -noout -out "$out.key"
  "$OSSL" req -new -key "$out.key" -subj "/CN=$1" -out "$out.csr"
  # 397 days: browsers accept no longer, even from an own root
  extfile 'basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\nextendedKeyUsage=serverAuth\nsubjectAltName=%s\n' "$san"
  "$OSSL" x509 -req -in "$out.csr" -CA root-ca.crt -CAkey root-ca.key -CAcreateserial -days 397 -sha256 \
    -extfile ext.tmp -out "$out.crt" 2>/dev/null
  rm -f "$out.csr" ext.tmp
  echo "certificate $out: $*, until $("$OSSL" x509 -in "$out.crt" -noout -enddate | cut -d= -f2)"
}

# The panel and its pages get separate certificates. One for both names let Safari merge them into one
# HTTP/2 connection (same address, the certificate fits), and Caddy with client_auth answers a pages request on the panel
# connection with 421, which an iPhone shows as "the page is not responding".
server_cert() {
  local p2; p2="$(second_name)"
  issue server "$(first_name)" $SSH_NAME
  if [ -n "$p2" ]; then issue pages "$p2"; else rm -f pages.crt pages.key; fi
}

cmd_init() {
  need_names; check_ssh_name
  if [ -f root-ca.key ]; then echo "roots already exist in $DIR (settings: config; a new root: docs/setups/remote-panel.md, \"Change the root\")"; return; fi
  write_env
  local nc="" n
  for n in $NAMES; do nc="${nc:+$nc,}permitted;DNS:$n"; done
  # no IP address at all: without these lines the name constraint would not cover IPs
  nc="$nc,excluded;IP:0.0.0.0/0.0.0.0,excluded;IP:0:0:0:0:0:0:0:0/0:0:0:0:0:0:0:0"
  "$OSSL" ecparam -name prime256v1 -genkey -noout -out root-ca.key
  "$OSSL" req -x509 -new -key root-ca.key -sha256 -days 3650 -subj "/CN=Life OS panel root ($(first_name))" \
    -addext "basicConstraints=critical,CA:TRUE,pathlen:0" -addext "keyUsage=critical,keyCertSign,cRLSign" \
    -addext "nameConstraints=critical,$nc" -out root-ca.crt
  "$OSSL" ecparam -name prime256v1 -genkey -noout -out client-ca.key
  "$OSSL" req -x509 -new -key client-ca.key -sha256 -days 3650 -subj "/CN=Life OS panel devices ($(first_name))" \
    -addext "basicConstraints=critical,CA:TRUE,pathlen:0" -addext "keyUsage=critical,keyCertSign,cRLSign" -out client-ca.crt
  server_cert
  echo "roots in $DIR: root-ca (panel, only $NAMES, no IP), client-ca (devices); settings in panel.env:"
  sed 's/^/  /' panel.env | grep -v '^  #'
}

cmd_config() {
  need_names; check_ssh_name
  write_env
  echo "panel.env:"; sed 's/^/  /' panel.env | grep -v '^  #'
  [ -f root-ca.key ] && { server_cert; cmd_caddyfile; }
  return 0
}

sign_client() {   # sign_client <csr> <crt> <days>
  extfile 'basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\nextendedKeyUsage=clientAuth\n'
  "$OSSL" x509 -req -in "$1" -CA client-ca.crt -CAkey client-ca.key -CAcreateserial -days "$3" -sha256 \
    -extfile ext.tmp -out "$2" 2>/dev/null
  rm -f ext.tmp
}

taken() { [ ! -f "devices/$1.crt" ] && [ ! -f "ssh-devices/$1.crt" ] || die "name $1 is taken (revoke it to issue again)"; }

cmd_device() {
  local name="${1:?device name, e.g. owner-iphone}"
  valid_name "$name"; taken "$name"
  local key="devices/$name.key" pass
  "$OSSL" ecparam -name prime256v1 -genkey -noout -out "$key"
  "$OSSL" req -new -key "$key" -subj "/CN=$name" -out "devices/$name.csr"
  sign_client "devices/$name.csr" "devices/$name.crt" 730
  rm -f "devices/$name.csr"
  pass="$("$OSSL" rand -base64 24 | tr -d '/+=' | cut -c1-20)"
  printf '%s\n' "$pass" > "devices/$name.pass"
  # 3DES/SHA1 is what iOS and Android surely import; the password protects the file only on its way to the phone
  "$OSSL" pkcs12 -export -inkey "$key" -in "devices/$name.crt" -name "Life OS - $name" \
    -certpbe PBE-SHA1-3DES -keypbe PBE-SHA1-3DES -macalg sha1 -passout "pass:$pass" -out "devices/$name.p12"
  local uuid1 uuid2 uuid3
  uuid1="$(uuid)"; uuid2="$(uuid)"; uuid3="$(uuid)"
  cat > "devices/$name.mobileconfig" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>PayloadType</key><string>Configuration</string>
  <key>PayloadVersion</key><integer>1</integer>
  <key>PayloadIdentifier</key><string>lifeos.panel.$name</string>
  <key>PayloadUUID</key><string>$uuid1</string>
  <key>PayloadDisplayName</key><string>Life OS panel ($name)</string>
  <key>PayloadDescription</key><string>The panel root (only $NAMES) and this device's certificate for entry.</string>
  <key>PayloadContent</key>
  <array>
    <dict>
      <key>PayloadType</key><string>com.apple.security.root</string>
      <key>PayloadVersion</key><integer>1</integer>
      <key>PayloadIdentifier</key><string>lifeos.panel.$name.root</string>
      <key>PayloadUUID</key><string>$uuid2</string>
      <key>PayloadDisplayName</key><string>Life OS panel root</string>
      <key>PayloadContent</key><data>$("$OSSL" x509 -in root-ca.crt -outform der | base64)</data>
    </dict>
    <dict>
      <key>PayloadType</key><string>com.apple.security.pkcs12</string>
      <key>PayloadVersion</key><integer>1</integer>
      <key>PayloadIdentifier</key><string>lifeos.panel.$name.identity</string>
      <key>PayloadUUID</key><string>$uuid3</string>
      <key>PayloadDisplayName</key><string>Life OS — $name</string>
      <key>PayloadContent</key><data>$(base64 < "devices/$name.p12")</data>
    </dict>
  </array>
</dict>
</plist>
PLIST
  cp root-ca.crt "devices/$name-root.cer"            # Android installs the root as a separate file
  echo "device $name, password in $DIR/devices/$name.pass:"
  echo "  iPhone:  $DIR/devices/$name.mobileconfig (AirDrop)"
  echo "  Android: $DIR/devices/$name-root.cer (CA certificate) and $DIR/devices/$name.p12 (user certificate), by cable or Quick Share"
  echo "  after installing on the phone: ./panel-tls.sh handed $name"
  cmd_caddyfile
}

cmd_handed() {   # only the phone needs the device key; the Mac keeps the certificate, by which Caddy knows the phone
  local name="${1:?device name}" f n=0
  [ -f "devices/$name.crt" ] || [ -f "ssh-devices/$name.crt" ] || die "no device $name"
  for f in "devices/$name.key" "devices/$name.p12" "devices/$name.pass" "devices/$name.mobileconfig" "devices/$name-root.cer" \
           "ssh-devices/$name.key"; do
    [ -e "$f" ] && { rm -f "$f"; n=$((n + 1)); }
  done
  echo "$name: files wiped: $n; the certificate stays (revoke to withdraw it)"
}

cmd_ssh_device() {
  check_ssh_name
  [ -n "$SSH_NAME" ] || die "SSH through the server is off: SSH_NAME=ssh.$(first_name) ./panel-tls.sh config"
  local name="${1:?computer name, e.g. admin-mac}" csr="${2:-}" cn
  valid_name "$name"; taken "$name"
  if [ -n "$csr" ]; then   # copy first: so the CSR can come on stdin too (… ssh-device <name> - < x.csr)
    if [ "$csr" = - ]; then cat > "ssh-devices/$name.csr"; else cp "$csr" "ssh-devices/$name.csr"; fi
    csr="ssh-devices/$name.csr"
    "$OSSL" req -in "$csr" -noout -verify >/dev/null 2>&1 || { rm -f "$csr"; die "the CSR fails its signature check"; }
    cn="$("$OSSL" req -in "$csr" -noout -subject | sed -n 's/.*CN *= *\([a-z0-9-]*\).*/\1/p')"
    [ "$cn" = "$name" ] || { rm -f "$csr"; die "the CSR has CN=$cn but the name is $name: make the CSR with -subj /CN=$name"; }
  else
    echo "the key is made here and will have to be moved; a CSR from the administrator's computer is better (docs/setups/remote-panel.md, \"SSH through the server\")" >&2
    "$OSSL" ecparam -name prime256v1 -genkey -noout -out "ssh-devices/$name.key"
    "$OSSL" req -new -key "ssh-devices/$name.key" -subj "/CN=$name" -out "ssh-devices/$name.csr"
  fi
  sign_client "ssh-devices/$name.csr" "ssh-devices/$name.crt" 397
  rm -f "ssh-devices/$name.csr"
  echo "SSH device $name, until $("$OSSL" x509 -in "ssh-devices/$name.crt" -noout -enddate | cut -d= -f2)"
  echo "  to the administrator's computer: $DIR/ssh-devices/$name.crt and $DIR/root-ca.crt${csr:+ (the key is already there)}"
  [ -n "$csr" ] || echo "  and the key $DIR/ssh-devices/$name.key, then ./panel-tls.sh handed $name"
  echo "  the gateway reads the list on every connection: no restart needed"
}

cmd_revoke() {
  local name="${1:?device name}" stamp f was=""
  valid_name "$name"
  stamp="$(date +%Y-%m-%d)"
  [ -f "devices/$name.crt" ] && was=devices
  [ -f "ssh-devices/$name.crt" ] && was=ssh-devices
  [ -n "$was" ] || die "no device $name"
  mv "$was/$name.crt" "revoked/$stamp-$was-$name.crt"
  for f in "$was/$name".* "$was/$name"-root.cer; do [ -e "$f" ] && rm -f "$f"; done
  echo "device $name revoked ($was)"
  if [ "$was" = devices ]; then cmd_caddyfile; return; fi
  if launchctl print "gui/$(id -u)/$LABEL-ssh" >/dev/null 2>&1; then   # the gateway restarts: open sessions are cut
    launchctl kickstart -k "gui/$(id -u)/$LABEL-ssh" && echo "SSH gateway restarted: open sessions closed"
  fi
}

cmd_list() {
  local f d
  echo "panel: $("$OSSL" x509 -in server.crt -noout -enddate | cut -d= -f2) ($(first_name)${SSH_NAME:+ $SSH_NAME})"
  [ -f pages.crt ] && echo "pages: $("$OSSL" x509 -in pages.crt -noout -enddate | cut -d= -f2) ($(second_name))"
  for d in devices ssh-devices; do
    for f in "$d"/*.crt; do
      [ -e "$f" ] || continue
      echo "$d/$(basename "$f" .crt): until $("$OSSL" x509 -in "$f" -noout -enddate | cut -d= -f2)$( [ -e "${f%.crt}.key" ] && echo ' · key still on the Mac')"
    done
  done
}

cmd_caddyfile() {
  local leaves="" f p1 p2 logdir="$HOME/Library/Logs" CD="$DIR"
  if is_windows; then              # Caddy for Windows reads C:/… paths, not Git Bash /c/…; no ~/Library there
    CD="$(cygpath -m "$DIR")"; logdir="$CD/logs"; mkdir -p "$DIR/logs"
  fi
  need_names
  [ "${LISTEN##*:}" = "$PORT" ] || die "LISTEN=$LISTEN: the port must equal PORT=$PORT"
  for f in devices/*.crt; do [ -e "$f" ] && leaves="$leaves
				file $CD/$f"; done
  p1="$(first_name)"; p2="$(second_name)"
  [ -z "$p2" ] || [ -f pages.crt ] || die "no pages certificate $p2: ./panel-tls.sh server"
  cat > Caddyfile.new <<CADDY
# Built by panel-tls.sh: do not edit by hand. Panel TLS ends here, on the Mac; the server only forwards ciphertext.
{
	admin off
	auto_https off
	persist_config off
	servers $LISTEN {
		listener_wrappers {
			proxy_protocol {
				timeout 5s
				fallback_policy require
			}
			tls
		}
		protocols h1 h2
	}
}

(panel_tls) {
	bind ${LISTEN%:*}
	tls $CD/{args[0]}.crt $CD/{args[0]}.key {
		protocols tls1.2 tls1.3
		client_auth {
			mode require_and_verify
			trust_pool file $CD/client-ca.crt
			verifier leaf {$leaves
			}
		}
	}
	header {
		Strict-Transport-Security "max-age=31536000"
		X-Content-Type-Options nosniff
		Referrer-Policy no-referrer
		-Server
	}
	request_body {
		max_size 26MB
	}
	log {
		output file $logdir/$LABEL-access.log {
			roll_size 10MiB
			roll_keep 5
		}
	}
}

# The panel counts a request as remote by its port (+2/+3) and, to be safe, by X-Lifeos-Remote. The client address is the
# server's word (PROXY protocol; Caddy sets X-Forwarded-For itself and drops the client's), the device name comes from its
# certificate, which the server cannot forge. header_up replaces a client header of the same name.
(panel_proxy) {
	reverse_proxy 127.0.0.1:{args[0]} {
		header_up X-Real-IP {remote_host}
		header_up X-Forwarded-Proto https
		header_up X-Lifeos-Remote 1
		header_up X-Lifeos-Device {http.request.tls.client.subject}
		flush_interval -1
		transport http {
			read_timeout 1h
		}
	}
}

https://$p1:$PORT {
	import panel_tls server
	import panel_proxy $SHELL_PORT
}
CADDY
  if [ -n "$p2" ]; then cat >> Caddyfile.new <<CADDY

https://$p2:$PORT {
	import panel_tls pages
	import panel_proxy $PAGES_PORT
}
CADDY
  fi
  if [ -z "$leaves" ]; then
    # without a list Caddy would let in any device with a client-ca certificate, and the old list keeps the revoked one,
    # so neither: the Caddyfile is removed, Caddy stopped, the panel closed from outside until the next device
    rm -f Caddyfile.new Caddyfile
    if command -v launchctl >/dev/null && launchctl print "gui/$(id -u)/$LABEL" >/dev/null 2>&1; then
      launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
    fi
    echo "no devices: Caddy stopped, the panel closed from outside; a new device: device <name>, then install" >&2
    return 0
  fi
  if [ -n "$CADDY" ] && ! out="$("$CADDY" validate --adapter caddyfile --config Caddyfile.new 2>&1)"; then
    echo "$out" | tail -5 >&2; rm -f Caddyfile.new; die "the Caddyfile failed validation: the previous one stays"
  fi
  mv Caddyfile.new Caddyfile
  echo "Caddyfile built: $DIR/Caddyfile (panel → 127.0.0.1:$SHELL_PORT, pages → 127.0.0.1:$PAGES_PORT)"
  if command -v launchctl >/dev/null && launchctl print "gui/$(id -u)/$LABEL" >/dev/null 2>&1; then
    launchctl kickstart -k "gui/$(id -u)/$LABEL" && echo "Caddy restarted"
  fi
}

plist() {   # plist <label> <log> <arguments…>
  local label="$1" log="$2" a args=""; shift 2
  for a in "$@"; do args="$args
    <string>$a</string>"; done
  cat > "$HOME/Library/LaunchAgents/$label.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$label</string>
  <key>ProgramArguments</key>
  <array>$args
  </array>
  <key>EnvironmentVariables</key><dict><key>DIR</key><string>$DIR</string></dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>20</integer>
  <key>StandardOutPath</key><string>$log</string>
  <key>StandardErrorPath</key><string>$log</string>
</dict>
</plist>
PLIST
  plutil -lint "$HOME/Library/LaunchAgents/$label.plist" >/dev/null
}

tunnel_plist() {   # tunnel_plist <label> <user@server> <key> <port on the server> <target on the Mac>
  local host="${2#*@}"
  [ -f "$3" ] || die "no tunnel key $3: ssh-keygen -t ed25519 -N '' -f $3"
  ssh-keygen -F "$host" -f "$HOME/.ssh/known_hosts" >/dev/null || \
    die "the server key of $host is not in ~/.ssh/known_hosts: first docs/setups/remote-panel.md, step \"server key\" (compare the fingerprint with the console)"
  # the system ssh; launchd starts it again if it exits (ServerAlive + ExitOnForwardFailure). -F /dev/null:
  # not a line from ~/.ssh/config (it may hold ForwardAgent and other keys)
  plist "$1" "$HOME/Library/Logs/$1.log" "$SSH" -N -F /dev/null \
    -o ServerAliveInterval=15 -o ServerAliveCountMax=3 -o ExitOnForwardFailure=yes -o ConnectTimeout=15 \
    -o BatchMode=yes -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile="$HOME/.ssh/known_hosts" \
    -o UpdateHostKeys=no -o ForwardAgent=no -o ForwardX11=no -o PermitLocalCommand=no -o RequestTTY=no -o ControlMaster=no \
    -i "$3" -R "127.0.0.1:$4:$5" "$2"
}

start() { launchctl bootout "gui/$(id -u)/$1" 2>/dev/null || true; launchctl enable "gui/$(id -u)/$1"; launchctl bootstrap "gui/$(id -u)" "$HOME/Library/LaunchAgents/$1.plist"; }

cmd_install() {   # the tunnels lead only to Caddy and the SSH gateway, never to the panel ports
  [ -f Caddyfile ] || die "no Caddyfile: run init and device first"
  [ -n "$CADDY" ] || die "no caddy (https://caddyserver.com/download → ~/.local/bin/caddy)"
  # not grep -q: it closes the pipe early, caddy gets SIGPIPE, and with pipefail the check fails falsely
  [[ "$("$CADDY" list-modules 2>/dev/null)" == *$'\n'caddy.listeners.proxy_protocol$'\n'* ]] || die "caddy lacks proxy_protocol (Caddy ≥ 2.7 needed)"
  [ -n "$TUNNEL" ] || die "set TUNNEL: TUNNEL=paneltunnel@<server> ./panel-tls.sh config"
  plist "$LABEL" "$HOME/Library/Logs/$LABEL.log" "$CADDY" run --adapter caddyfile --config "$DIR/Caddyfile"
  tunnel_plist "$LABEL-tunnel" "$TUNNEL" "${TKEY:-$HOME/.ssh/lifeos_panel_tunnel}" "$TPORT" "$LISTEN"
  start "$LABEL"; start "$LABEL-tunnel"
  echo "services: $LABEL (Caddy on $LISTEN), $LABEL-tunnel ($TUNNEL, 127.0.0.1:$TPORT → $LISTEN)"
  if [ -n "$SSH_NAME" ]; then
    [ -n "$SSH_TUNNEL" ] || die "set SSH_TUNNEL: SSH_TUNNEL=sshtunnel@<server> ./panel-tls.sh config"
    local py; py="$(python)"
    install -m 600 "$HERE/panel-ssh.py" "$DIR/panel-ssh.py"     # its own copy: the service does not depend on where the code lives
    plist "$LABEL-ssh" "$HOME/Library/Logs/$LABEL-ssh.log" "$py" "$DIR/panel-ssh.py" serve
    tunnel_plist "$LABEL-ssh-tunnel" "$SSH_TUNNEL" "${SKEY:-$HOME/.ssh/lifeos_ssh_tunnel}" "$SSH_TPORT" "$SSH_LISTEN"
    start "$LABEL-ssh"; start "$LABEL-ssh-tunnel"
    echo "        $LABEL-ssh (gateway $SSH_LISTEN → $SSH_TARGET), $LABEL-ssh-tunnel ($SSH_TUNNEL, 127.0.0.1:$SSH_TPORT → $SSH_LISTEN)"
  fi
}

cmd_uninstall() {
  local l
  for l in "$LABEL-ssh-tunnel" "$LABEL-ssh" "$LABEL-tunnel" "$LABEL"; do
    [ -f "$HOME/Library/LaunchAgents/$l.plist" ] || continue
    launchctl bootout "gui/$(id -u)/$l" 2>/dev/null || true
    launchctl disable "gui/$(id -u)/$l"
  done
  echo "services stopped and disabled; keys and certificates stay in $DIR"
}

case "${1:-}" in
  init) cmd_init ;;
  config) cmd_config ;;
  install) cmd_install ;;
  uninstall) cmd_uninstall ;;
  server) need_names; check_ssh_name; server_cert; cmd_caddyfile ;;
  device) shift; need_names; cmd_device "$@" ;;
  handed) shift; cmd_handed "$@" ;;
  ssh-device) shift; need_names; cmd_ssh_device "$@" ;;
  revoke) shift; cmd_revoke "$@" ;;
  list) cmd_list ;;
  caddyfile) cmd_caddyfile ;;
  *) sed -n '2,15p' "$HERE/$(basename "$0")" | sed 's/^# \{0,1\}//'; exit 2 ;;
esac
