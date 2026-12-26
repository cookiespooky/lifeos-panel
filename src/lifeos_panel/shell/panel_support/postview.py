"""Read-only post queue view retained for the Life OS panel.

Publishing and network code live in the external ``autoposter`` command. This module only parses local notes for
the panel and never contacts a network.
"""

import datetime
import json
import re
from pathlib import Path

from core import STATE, VAULT, _parse, cfg, path

POSTS = path("posts", "posts")
DONE = POSTS / "published"
JOURNAL = STATE / "posts.json"
LATE_H = float(cfg.get("post_late_hours", 12))
SEND = str(cfg.get("post_send", "")).strip().lower() in ("yes", "true", "да")
NETS = ("threads", "vk", "telegram", "instagram")
LIMITS = {"threads": 500, "vk": 15000, "telegram": 4096, "instagram": 2200}
SEP = re.compile(r"^[ \t]*---(?:[ \t].*)?$", re.M)


def now():
    return datetime.datetime.now()


def journal():
    try:
        value = json.loads(JOURNAL.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def read(filename):
    text = filename.read_text(encoding="utf-8")
    match = re.match(r"---\n(.*?)\n---\n?(.*)", text, re.S)
    front = _parse(match.group(1)) if match else {}
    body = (match.group(2) if match else text).strip()
    parts = [part.strip() for part in SEP.split(body) if part.strip()]
    nets = front.get("networks")
    nets = nets if isinstance(nets, list) else [nets] if nets else []
    note = {
        "file": filename,
        "key": filename.relative_to(VAULT).as_posix(),
        "front": front,
        "when": None,
        "problems": [],
        "image": str(front.get("image") or "").strip() or None,
        "parts": parts,
        "nets": nets,
        "out": {key[len("published_"):]: value for key, value in front.items() if key.startswith("published_")},
        "account": str(front.get("account") or "").strip() or None,
    }
    raw = str(front.get("publish") or "").strip()
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M:%S", "%d.%m.%Y %H:%M"):
        try:
            note["when"] = datetime.datetime.strptime(raw, fmt) if raw else None
            break
        except ValueError:
            continue
    if raw and not note["when"]:
        note["problems"].append(f"publish: «{raw}» — не дата и время")
    if raw and not nets:
        note["problems"].append("нет networks: куда публиковать")
    if raw and not parts:
        note["problems"].append("текста нет")
    for network in nets:
        if network not in NETS:
            note["problems"].append(f"нет сети «{network}»: есть {', '.join(NETS)}")
        elif network == "threads" and any(len(part) > LIMITS[network] for part in parts):
            note["problems"].append("Threads: часть длиннее 500 знаков")
        elif network != "threads" and len("\n\n".join(parts)) > LIMITS[network]:
            note["problems"].append(f"{network}: текст длиннее {LIMITS[network]} знаков")
    return note


def notes():
    if not POSTS.is_dir():
        return []
    return [read(filename) for filename in sorted(POSTS.glob("*.md")) if not filename.name.startswith("_")]


def _state(note, data):
    stored = data.get(note["key"], {}) if isinstance(data, dict) else {}
    return {
        network: note["out"].get(network) or ("unknown" if stored.get(network, {}).get("unknown") else stored.get(network, {}).get("url"))
        for network in note["nets"] if network in NETS
    }
