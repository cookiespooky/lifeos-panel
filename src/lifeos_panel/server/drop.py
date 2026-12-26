#!/usr/bin/env python3
"""The panel's drop box on the server: notes written on the phone while the hub (the owner's computer) is off.

The phone encrypts each note to the owner's public key before it leaves (RSA-OAEP-256 wraps a fresh AES-256-GCM key);
this service only checks the token and the shape and stores the sealed item as a file. It never sees a note's text,
holds no key that opens one and gives nothing back: the hub takes the files over SSH (`lifeos drop pull`), opens them
with the owner's private key and deletes them here.

    POST    /drop     {"v": 1, "k": <b64>, "iv": <b64>, "c": <b64>}   Authorization: Bearer <token>
    OPTIONS /drop     CORS preflight, only for ORIGIN

Settings (environment, on a server from /etc/lifeos-drop/env read by systemd):
    TOKEN_SHA256=…   sha256 of the write token, hex (the token itself is only on the hub and in the panel)
    ORIGIN=…         the panel's origin, the only one CORS lets in, e.g. https://os.example.ru:8443
    DIR=…            where sealed items go (default /var/lib/lifeos-drop)
    LISTEN=…         host:port (default 127.0.0.1:8792; nginx proxies /drop of the stats domain here)
Standard library only.
"""

import base64
import hashlib
import hmac
import http.server
import json
import os
import secrets
import sys
import time
from pathlib import Path

TOKEN_SHA256 = os.environ.get("TOKEN_SHA256", "").strip().lower()
ORIGIN = os.environ.get("ORIGIN", "").strip()
DIR = Path(os.environ.get("DIR", "/var/lib/lifeos-drop"))
LISTEN = os.environ.get("LISTEN", "127.0.0.1:8792")
ITEM_MAX = 256 * 1024             # one note, sealed and base64: far above any typed text, far below abuse
DIR_MAX = 50 * 1024 * 1024        # the hub has not taken them for long: stop accepting rather than fill the disk


def b64len(v, lo, hi):
    """Length in bytes of a base64 string, or -1 if it is not one or is out of [lo, hi]."""
    if not isinstance(v, str) or len(v) > hi * 2:
        return -1
    try:
        n = len(base64.b64decode(v, validate=True))
    except (ValueError, TypeError):
        return -1
    return n if lo <= n <= hi else -1


def valid(item):
    return (isinstance(item, dict) and item.get("v") == 1 and set(item) == {"v", "k", "iv", "c"}
            and b64len(item["k"], 256, 1024) > 0 and b64len(item["iv"], 12, 12) > 0 and b64len(item["c"], 17, ITEM_MAX) > 0)


def authorized(header):
    if not TOKEN_SHA256 or not header.startswith("Bearer "):
        return False
    got = hashlib.sha256(header[7:].strip().encode()).hexdigest()
    return hmac.compare_digest(got, TOKEN_SHA256)


def stored_bytes():
    return sum(f.stat().st_size for f in DIR.glob("*.drop"))


def store(item):
    DIR.mkdir(parents=True, exist_ok=True)
    name = time.strftime("%Y%m%dT%H%M%S", time.gmtime()) + "_" + secrets.token_hex(6) + ".drop"
    tmp = DIR / (name + ".tmp")
    tmp.write_text(json.dumps(item, separators=(",", ":")), encoding="utf-8", newline="\n")
    os.chmod(tmp, 0o600)
    os.replace(tmp, DIR / name)
    return name


class Handler(http.server.BaseHTTPRequestHandler):
    def cors(self):
        if ORIGIN and self.headers.get("Origin") == ORIGIN:
            self.send_header("Access-Control-Allow-Origin", ORIGIN)
            self.send_header("Vary", "Origin")

    def reply(self, code, data):
        body = json.dumps(data).encode()
        self.send_response(code)
        self.cors()
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        if self.path != "/drop" or not ORIGIN or self.headers.get("Origin") != ORIGIN:
            return self.reply(403, {"error": "origin"})
        self.send_response(204)
        self.cors()
        self.send_header("Access-Control-Allow-Methods", "POST")
        self.send_header("Access-Control-Allow-Headers", "authorization, content-type")
        self.send_header("Access-Control-Max-Age", "600")
        self.end_headers()

    def do_POST(self):
        if self.path != "/drop":
            return self.reply(404, {"error": "not found"})
        if not authorized(self.headers.get("Authorization", "")):
            return self.reply(401, {"error": "token"})
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0 or n > ITEM_MAX + 4096:
            return self.reply(413, {"error": "size"})
        try:
            item = json.loads(self.rfile.read(n).decode("utf-8"))
        except ValueError:
            return self.reply(400, {"error": "json"})
        if not valid(item):
            return self.reply(400, {"error": "shape"})
        if stored_bytes() > DIR_MAX:
            return self.reply(507, {"error": "full: the hub has not taken the drop box for long"})
        store(item)
        return self.reply(200, {"ok": True})

    def do_GET(self):
        return self.reply(404, {"error": "write only"})

    def log_message(self, fmt, *args):     # no addresses, no paths with data in the journal
        sys.stderr.write(f"{self.command} {self.path.split('?')[0]} {args[1] if len(args) > 1 else ''}\n")


def main():
    if not TOKEN_SHA256 or not ORIGIN:
        sys.exit("set TOKEN_SHA256 and ORIGIN")
    host, port = LISTEN.rsplit(":", 1)
    http.server.ThreadingHTTPServer((host, int(port)), Handler).serve_forever()


if __name__ == "__main__":
    main()
