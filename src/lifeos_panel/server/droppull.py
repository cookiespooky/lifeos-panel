#!/usr/bin/env python3
"""Notes the phone left in the server's drop box while the hub was off: take them, open them, put them in the inbox.

    lifeos drop pull              # take every sealed note from the server, open it, write it to the inbox, delete it there
    lifeos drop pull --every 120  # the same in a loop (the services supervisor runs it so)
    lifeos drop status            # how many wait on the server; whether the panel can use the drop box
    lifeos drop key               # the owner's public key as the panel gets it (base64 SPKI)

Every command takes --json; pull takes --dry-run (open and show, write and delete nothing).
How a note is sealed (shell.js, `sealNote`): a fresh AES-256-GCM key encrypts {"id", "at", "text"}; RSA-OAEP with
SHA-256 wraps that key with the owner's public key (CONF/bot/owner.crt, the intake bot's — one key pair for both).
Only CONF/bot/owner.key opens it, and it never leaves the hub. A note is written by the same function as one sent
from the panel (`workspace_app/edit.py`, `new`): its id is remembered, so a note never lands twice.
Where: `drop_host` (default `bot_host`), `drop_dir` on it (default /var/lib/lifeos-drop), SSH key `bot_key`. Tests:
LIFEOS_DROP_LOCAL=<folder> reads a local folder instead of the server.
"""

import argparse
import base64
import json
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "shell"))
from core import cli  # noqa: E402


def parse_args(argv=None):
    for name in ("stdout", "stderr"):            # pythonw (the supervisor) has no console
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8", newline="\n"))
    ap = argparse.ArgumentParser(prog="lifeos drop", description=__doc__.split("\n")[0])
    ap.add_argument("what", choices=["pull", "status", "key"])
    ap.add_argument("--every", type=int, default=0, help="pull: repeat every N seconds")
    cli.add_common(ap, writes=True)
    return ap.parse_args(argv)


# Parse command-line help before importing values that need a configured vault.
_args = parse_args() if __name__ == "__main__" else None
from core import CONF, cfg  # noqa: E402

KEY, CRT = CONF / "bot" / "owner.key", CONF / "bot" / "owner.crt"
REMOTE = cfg.get("drop_dir") or "/var/lib/lifeos-drop"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def crypto():
    try:
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import padding
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    except ImportError:
        cli.fail("the cryptography package is missing", hint="install or update lifeos-panel with its declared dependencies")
    return x509, hashes, serialization, padding, AESGCM


def public_key_b64():
    """The owner's public key as SPKI DER in base64: what WebCrypto imports on the phone."""
    if not CRT.is_file():
        return ""
    x509, _, serialization, _, _ = crypto()
    cert = x509.load_pem_x509_certificate(CRT.read_bytes())
    return base64.b64encode(cert.public_key().public_bytes(serialization.Encoding.DER,
                                                           serialization.PublicFormat.SubjectPublicKeyInfo)).decode()


def oaep():
    _, hashes, _, padding, _ = crypto()
    return padding.OAEP(mgf=padding.MGF1(algorithm=hashes.SHA256()), algorithm=hashes.SHA256(), label=None)


def seal(note, spki_b64):
    """The phone's sealing, in Python: for the check and for tools that write to the drop box."""
    _, _, serialization, _, AESGCM = crypto()
    pub = serialization.load_der_public_key(base64.b64decode(spki_b64))
    k, iv = AESGCM.generate_key(bit_length=256), os.urandom(12)
    c = AESGCM(k).encrypt(iv, json.dumps(note, ensure_ascii=False).encode("utf-8"), None)
    return {"v": 1, "k": base64.b64encode(pub.encrypt(k, oaep())).decode(), "iv": base64.b64encode(iv).decode(),
            "c": base64.b64encode(c).decode()}


def unseal(item):
    _, _, serialization, _, AESGCM = crypto()
    if item.get("v") != 1:
        raise ValueError(f"unknown version {item.get('v')}")
    priv = serialization.load_pem_private_key(KEY.read_bytes(), password=None)
    k = priv.decrypt(base64.b64decode(item["k"]), oaep())
    note = json.loads(AESGCM(k).decrypt(base64.b64decode(item["iv"]), base64.b64decode(item["c"]), None).decode("utf-8"))
    if not isinstance(note, dict) or not isinstance(note.get("text"), str):
        raise ValueError("not a note")
    return note


# --- transport: the server over SSH, or a local folder in tests ----------------------------------------------------

def local():
    v = os.environ.get("LIFEOS_DROP_LOCAL")
    return Path(v) if v else None


def ssh(script):
    host = cfg.get("drop_host") or cfg.get("bot_host")
    if not host:
        raise RuntimeError("no drop_host or bot_host in lifeos.yaml: where the drop box is")
    cmd = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=20"]
    if cfg.get("bot_key"):
        cmd += ["-i", os.path.expanduser(cfg["bot_key"])]
    r = subprocess.run(cmd + [host, script], capture_output=True, text=True, encoding="utf-8", errors="replace",
                       creationflags=NO_WINDOW)
    if r.returncode != 0:
        raise RuntimeError(f"ssh {host}: {(r.stderr or r.stdout).strip()[-300:]}")
    return r.stdout


def waiting():
    """[(name, sealed item)] in the drop box, oldest first."""
    lp = local()
    if lp:
        return [(f.name, json.loads(f.read_text(encoding="utf-8"))) for f in sorted(lp.glob("*.drop"))]
    out = ssh(f"cd {REMOTE} 2>/dev/null || exit 0; for f in $(ls *.drop 2>/dev/null); do printf '%s\\t' \"$f\"; cat \"$f\"; echo; done")
    rows = []
    for ln in out.splitlines():
        if "\t" in ln:
            name, body = ln.split("\t", 1)
            rows.append((name, json.loads(body)))
    return rows


def remove(names):
    if not names:
        return
    lp = local()
    if lp:
        for n in names:
            (lp / n).unlink(missing_ok=True)
        return
    ssh(f"cd {REMOTE} && rm -f -- " + " ".join(f"'{n}'" for n in names if n.endswith(".drop") and "'" not in n))


# --- commands -------------------------------------------------------------------------------------------------------

def cmd_pull(a):
    if not KEY.is_file():
        cli.fail(f"no owner key {KEY}", hint="lifeos bot keys makes one; the old notes need the old key", args=a)
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "shell"))
    from workspace_app import edit                    # the panel's own writer: same note, same id memory
    done, written, failed = [], [], []
    for name, item in waiting():
        try:
            note = unseal(item)
        except Exception as e:                        # a damaged or foreign item stays there, named
            failed.append({"file": name, "error": str(e)[:200]})
            continue
        if cli.dry(a):
            written.append({"file": name, "id": note.get("id"), "preview": note["text"][:80]})
            continue
        r = edit.new(note["text"], cid=note.get("id"), at=note.get("at"))
        written.append({"file": name, "path": r["path"], "again": bool(r.get("again"))})
        done.append(name)
    if not cli.dry(a):
        remove(done)
    return {"dry_run": cli.dry(a), "notes": written, "failed": failed}


def pull_text(d):
    new = [n for n in d["notes"] if not n.get("again")]
    head = ("would write" if d["dry_run"] else "written") + f": {len(new)}" + (f", already there: {len(d['notes']) - len(new)}" if len(d["notes"]) > len(new) else "")
    return "\n".join([head] + [f"  {n.get('path') or n.get('preview')}" for n in new] + [f"  failed {f['file']}: {f['error']}" for f in d["failed"]])


def cmd_status(a):
    try:
        n, err = len(waiting()), ""
    except RuntimeError as e:
        n, err = None, str(e)
    return {"waiting": n, "error": err, "key": KEY.is_file(), "public_key": bool(public_key_b64()),
            "token": (CONF / "drop-token").is_file()}


def main(argv=None):
    a = _args if _args is not None and argv is None else parse_args(argv)
    if a.what == "key":
        k = public_key_b64() or cli.fail(f"no owner certificate {CRT}", hint="lifeos bot keys", args=a)
        return cli.emit(a, {"spki": k}, k)
    if a.what == "status":
        return cli.emit(a, cmd_status(a), lambda d: (f"waiting on the server: {d['waiting']}" if d["waiting"] is not None else f"server: {d['error']}")
                        + f"\nowner key: {'yes' if d['key'] else 'no'} · write token: {'yes' if d['token'] else 'no'}")
    from core import hub_status  # Only the working machine empties the drop box.
    while True:
        try:
            if a.every and hub_status()["role"] != "active":
                time.sleep(a.every)
                continue
            d = cmd_pull(a)
            if d["notes"] or d["failed"] or not a.every:
                cli.emit(a, d, pull_text)
        except RuntimeError as e:
            if not a.every:
                cli.fail(str(e), args=a)
            print(f"{time.strftime('%H:%M:%S')} {e}", flush=True)   # the server is away: try again next round
        if not a.every:
            return
        time.sleep(a.every)


if __name__ == "__main__":
    sys.exit(main())
