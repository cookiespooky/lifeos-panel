#!/usr/bin/env python3
"""Check of the drop box service on 127.0.0.1: token, CORS only for the panel, the shape of a sealed item, write-only,
nothing but the sealed item on disk. No network beyond localhost."""

import base64
import hashlib
import http.client
import json
import os
import secrets
import sys
import tempfile
import threading
from pathlib import Path

T = Path(tempfile.mkdtemp(prefix="lifeos-drop-check-"))
TOKEN = secrets.token_urlsafe(24)
ORIGIN = "https://panel.example.org:8443"
os.environ.update(TOKEN_SHA256=hashlib.sha256(TOKEN.encode()).hexdigest(), ORIGIN=ORIGIN, DIR=str(T), LISTEN="127.0.0.1:0")
sys.path.insert(0, str(Path(__file__).resolve().parent))
import drop as D  # noqa: E402

srv = D.http.server.ThreadingHTTPServer(("127.0.0.1", 0), D.Handler)
threading.Thread(target=srv.serve_forever, daemon=True).start()
PORT = srv.server_address[1]
fails = 0


def ok(cond, what):
    global fails
    print(("ok   " if cond else "FAIL ") + what)
    fails += not cond


def req(method, path, body=None, headers=None):
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    data = json.dumps(body).encode() if isinstance(body, dict) else body
    c.request(method, path, body=data, headers=headers or {})
    r = c.getresponse()
    return r.status, dict(r.getheaders()), r.read()


b = lambda n: base64.b64encode(secrets.token_bytes(n)).decode()
item = {"v": 1, "k": b(384), "iv": b(12), "c": b(200)}
auth = {"Authorization": "Bearer " + TOKEN, "Content-Type": "application/json", "Origin": ORIGIN}

code, h, _ = req("OPTIONS", "/drop", headers={"Origin": ORIGIN, "Access-Control-Request-Method": "POST"})
ok(code == 204 and h.get("Access-Control-Allow-Origin") == ORIGIN, "preflight: the panel's origin is let in")
code, h, _ = req("OPTIONS", "/drop", headers={"Origin": "https://evil.example.org"})
ok(code == 403 and "Access-Control-Allow-Origin" not in h, "preflight: another origin is refused")

code, _, _ = req("POST", "/drop", item, {**auth, "Authorization": "Bearer wrong"})
ok(code == 401, "a wrong token: refused")
code, _, _ = req("POST", "/drop", {**item, "text": "plain"}, auth)
ok(code == 400, "an extra field (e.g. plaintext): refused")
code, _, _ = req("POST", "/drop", {**item, "iv": b(16)}, auth)
ok(code == 400, "a wrong IV length: refused")
code, _, _ = req("POST", "/drop", b"not json", auth)
ok(code == 400, "not JSON: refused")
ok(not list(T.glob("*.drop")), "nothing refused reached the disk")

code, h, body = req("POST", "/drop", item, auth)
files = list(T.glob("*.drop"))
ok(code == 200 and h.get("Access-Control-Allow-Origin") == ORIGIN and len(files) == 1, "a sealed item: stored, CORS header for the panel")
ok(json.loads(files[0].read_text(encoding="utf-8")) == item, "on disk exactly the sealed item, nothing added")
code, _, _ = req("GET", "/drop")
ok(code == 404, "write only: nothing can be read back")

srv.shutdown()
for f in T.glob("*"):
    f.unlink()
T.rmdir()
print("all passed" if not fails else f"{fails} failed")
sys.exit(1 if fails else 0)
