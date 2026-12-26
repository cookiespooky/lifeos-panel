#!/usr/bin/env python3
"""Check of lifeos drop on an invented vault, CONF and a local drop box: a note sealed as the phone seals it is opened
and written to the inbox, deleted from the box, never written twice; a damaged item stays; --dry-run writes nothing.
No network: LIFEOS_DROP_LOCAL instead of the server."""

import datetime
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

T = Path(tempfile.mkdtemp(prefix="lifeos-drop-pull-check-"))
V, CONF, BOX = T / "vault", T / "conf", T / "box"
for d in (V, CONF / "bot", BOX):
    d.mkdir(parents=True)
(V / "lifeos.yaml").write_text("owner: Check\n", encoding="utf-8", newline="\n")
os.environ.update(LIFEOS_VAULT=str(V), LIFEOS_CONF=str(CONF), LIFEOS_DROP_LOCAL=str(BOX))

from cryptography import x509  # noqa: E402
from cryptography.hazmat.primitives import hashes, serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import rsa  # noqa: E402
from cryptography.x509.oid import NameOID  # noqa: E402

key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "check-owner")])
now = datetime.datetime.now(datetime.timezone.utc)
cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
        .serial_number(1).not_valid_before(now).not_valid_after(now + datetime.timedelta(days=1)).sign(key, hashes.SHA256()))
(CONF / "bot" / "owner.key").write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                           serialization.NoEncryption()))
(CONF / "bot" / "owner.crt").write_bytes(cert.public_bytes(serialization.Encoding.PEM))

sys.path.insert(0, str(Path(__file__).resolve().parent))
import droppull as P  # noqa: E402
import contextlib, io  # noqa: E401,E402

fails = 0


def ok(cond, what):
    global fails
    print(("ok   " if cond else "FAIL ") + what)
    fails += not cond


def call(*argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        try:
            code = P.main(list(argv)) or 0
        except SystemExit as e:
            code = e.code if isinstance(e.code, int) else 1
    return code, out.getvalue()


SECRET = "Мысль с телефона, unmistakable-4c2e"
spki = P.public_key_b64()
ok(len(spki) > 400, "key: the owner's public key as base64 SPKI for the phone")
item = P.seal({"id": "note-0001-check", "at": 1795940000000, "text": SECRET}, spki)
(BOX / "20261129T100000_aa.drop").write_text(json.dumps(item), encoding="utf-8", newline="\n")
(BOX / "20261129T100001_bb.drop").write_text(json.dumps({**item, "c": item["k"]}), encoding="utf-8", newline="\n")
ok(SECRET.encode() not in (BOX / "20261129T100000_aa.drop").read_bytes(), "a sealed item holds no plaintext")

code, out = call("pull", "--dry-run", "--json")
d = json.loads(out)
ok(code == 0 and len(d["notes"]) == 1 and not (V / "inbox").exists() and len(list(BOX.iterdir())) == 2,
   "dry run: opens and shows, writes and deletes nothing")

code, out = call("pull", "--json")
d = json.loads(out)
notes = list((V / "inbox").glob("*.md")) if (V / "inbox").exists() else []
ok(code == 0 and len(notes) == 1 and SECRET in notes[0].read_text(encoding="utf-8"), "pull: the note is in the inbox")
ok("source: \"workspace\"" in notes[0].read_text(encoding="utf-8") and "2026-11-" in notes[0].read_text(encoding="utf-8"),
   "the note is the panel's own kind, dated when it was written on the phone")
left = sorted(p.name for p in BOX.iterdir())
ok(left == ["20261129T100001_bb.drop"] and len(d["failed"]) == 1, "the opened item is deleted, the damaged one stays and is named")

(BOX / "20261129T100002_cc.drop").write_text(json.dumps(P.seal({"id": "note-0001-check", "at": 1795940000000, "text": SECRET}, spki)),
                                             encoding="utf-8", newline="\n")
code, out = call("pull", "--json")
d = json.loads(out)
ok(len(list((V / "inbox").glob("*.md"))) == 1 and d["notes"] and d["notes"][0]["again"], "the same note id again: no second note")

shutil.rmtree(T, ignore_errors=True)
print("all passed" if not fails else f"{fails} failed")
sys.exit(1 if fails else 0)
