#!/usr/bin/env python3
"""SSH to the Mac through a server without trusting the server: SSH runs inside TLS with a device certificate, like the panel.

    panel-ssh.py serve                     on the Mac (the launchd service is set up by panel-tls.sh install): listens on
                                           SSH_LISTEN, strips nginx's PROXY header, TLS only with a certificate from
                                           ssh-devices/, then the stream as is to SSH_TARGET (the Mac's sshd)
    panel-ssh.py connect <server> [port]   on the administrator's computer, the ProxyCommand for ssh (see docs/setups/remote-panel.md):
                                           TLS to the name SSH_NAME, the server certificate only from the own root;
                                           IFACE=en0 connects through that interface, around a VPN

Without a listed certificate the server in front of the Mac does not see even the sshd banner: the connection is cut at TLS.
The list is read again on every connection, so `panel-tls.sh revoke` acts at once on new connections (open ones stay).
Settings come from panel.env (DIR, default ~/.config/lifeos/panel-tls) or environment variables.
Runbook: docs/setups/remote-panel.md. Python 3.8+ standard library only.
"""
import hashlib
import os
import re
import socket
import ssl
import sys
import threading
import time
from pathlib import Path

DIR = Path(os.environ.get('DIR') or Path(os.environ.get('LIFEOS_CONF', Path.home() / '.config/lifeos')) / 'panel-tls')


def env():
    """panel.env (lines KEY="value"), with environment variables on top."""
    conf = {}
    f = DIR / 'panel.env'
    if f.exists():
        for line in f.read_text(encoding='utf-8').splitlines():
            m = re.match(r'^([A-Z_]+)="?(.*?)"?$', line.strip())
            if m:
                conf[m.group(1)] = m.group(2)
    return {**conf, **{k: v for k, v in os.environ.items() if k.isupper()}}


def addr(s):
    host, _, port = s.rpartition(':')
    return host.strip('[]'), int(port)


def log(*a):
    print(time.strftime('%Y-%m-%d %H:%M:%S'), *a, file=sys.stderr, flush=True)


def pump(a, b):
    """Bytes from a to b until a closes; then a half-close of b."""
    try:
        while True:
            data = a.recv(65536)
            if not data:
                break
            b.sendall(data)
    except OSError:
        pass
    finally:
        try:
            b.shutdown(socket.SHUT_WR)
        except OSError:
            pass


def read_proxy_header(sock):
    """PROXY protocol v1 from nginx: "PROXY TCP4 <client> <server> <port> <port>\\r\\n". The client address is the server's word."""
    buf = b''
    while not buf.endswith(b'\r\n'):
        ch = sock.recv(1)
        if not ch or len(buf) > 107:
            raise ValueError('no PROXY header')
        buf += ch
    parts = buf.decode('ascii', 'replace').split()
    if not parts or parts[0] != 'PROXY':
        raise ValueError('no PROXY header')
    return parts[2] if len(parts) > 2 else '?'


def pinned():
    """Fingerprints of allowed certificates: ssh-devices/*.crt (not the panel devices)."""
    out = {}
    for f in sorted((DIR / 'ssh-devices').glob('*.crt')):
        try:
            der = ssl.PEM_cert_to_DER_cert(f.read_text(encoding='utf-8'))
            out[hashlib.sha256(der).hexdigest()] = f.stem
        except (OSError, ValueError):
            pass
    return out


def serve():
    c = env()
    name = c.get('SSH_NAME') or sys.exit('no SSH_NAME in panel.env')
    listen, target = addr(c.get('SSH_LISTEN', '127.0.0.1:8444')), addr(c.get('SSH_TARGET', '127.0.0.1:22'))
    if listen[0] not in ('127.0.0.1', '::1'):
        sys.exit('SSH_LISTEN must be 127.0.0.1: the tunnel leads there')
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(DIR / 'server.crt', DIR / 'server.key')
    ctx.verify_mode = ssl.CERT_REQUIRED
    ctx.load_verify_locations(DIR / 'client-ca.crt')
    ctx.set_alpn_protocols(['ssh'])

    def sni(sslobj, server_name, _ctx):
        if (server_name or '').lower() != name:
            return ssl.ALERT_DESCRIPTION_UNRECOGNIZED_NAME
    ctx.sni_callback = sni

    def handle(raw, peer):
        who, ip = '?', '?'
        try:
            raw.settimeout(10)
            if peer[0] not in ('127.0.0.1', '::1'):
                raise ValueError(f'not from 127.0.0.1: {peer[0]}')
            ip = read_proxy_header(raw)
            tls = ctx.wrap_socket(raw, server_side=True)
            der = tls.getpeercert(binary_form=True)
            who = pinned().get(hashlib.sha256(der).hexdigest())
            if not who:
                cn = dict(x[0] for x in (tls.getpeercert() or {}).get('subject', ())).get('commonName', '?')
                who = f'CN={cn}'
                raise ValueError('certificate not in ssh-devices (revoked, or a panel device)')
            tls.settimeout(None)
            up = socket.create_connection(target, timeout=10)
            up.settimeout(None)
            log('allowed', who, 'address by the server', ip)
            t = threading.Thread(target=pump, args=(up, tls), daemon=True)
            t.start()
            pump(tls, up)
            t.join()
            up.close()
            tls.close()
        except (OSError, ValueError, ssl.SSLError) as e:
            log('refused', who, 'address by the server', ip, '—', str(e)[:160])
            try:
                raw.close()
            except OSError:
                pass

    srv = socket.create_server(listen, family=socket.AF_INET6 if ':' in listen[0] else socket.AF_INET, reuse_port=False)
    log(f'SSH gateway: {listen[0]}:{listen[1]} → {target[0]}:{target[1]}, name {name}, devices {len(pinned())}')
    while True:
        s, peer = srv.accept()
        threading.Thread(target=handle, args=(s, peer), daemon=True).start()


def connect(host, port):
    c = env()
    name = c.get('SSH_NAME') or sys.exit('no SSH_NAME (panel.env next to the certificate, or a variable)')
    ca = Path(c.get('SSH_CA') or DIR / 'root-ca.crt')
    cert, key = c.get('SSH_CERT'), c.get('SSH_KEY')
    if not (cert and key):
        sys.exit('SSH_CERT and SSH_KEY are needed: this computer\'s certificate and key (panel-tls.sh ssh-device)')
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)        # no system roots are loaded: only the own root is trusted
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_verify_locations(ca)
    ctx.load_cert_chain(cert, key)
    ctx.set_alpn_protocols(['ssh'])
    iface = c.get('IFACE')                               # around a VPN: it "opens" the port and cuts TLS for a name without DNS
    if iface:
        raw = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if sys.platform == 'darwin':
            raw.setsockopt(socket.IPPROTO_IP, 25, socket.if_nametoindex(iface))   # IP_BOUND_IF
        else:
            raw.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, iface.encode())
        raw.settimeout(15)
        raw.connect((host, port))
    else:
        raw = socket.create_connection((host, port), timeout=15)
    tls = ctx.wrap_socket(raw, server_hostname=name)
    tls.settimeout(None)

    def out():
        try:
            while True:
                data = tls.recv(65536)
                if not data:
                    break
                os.write(1, data)
        except OSError:
            pass
        os._exit(0)
    threading.Thread(target=out, daemon=True).start()
    try:
        while True:
            data = os.read(0, 65536)
            if not data:
                break
            tls.sendall(data)
    except OSError:
        pass
    os._exit(0)                                          # ssh closed its end: the session is over


if __name__ == '__main__':
    a = sys.argv[1:]
    if a[:1] == ['serve']:
        serve()
    elif a[:1] == ['connect'] and len(a) >= 2:
        connect(a[1], int(a[2]) if len(a) > 2 else int(env().get('PORT', '8443')))
    else:
        print(__doc__)
        sys.exit(2)
