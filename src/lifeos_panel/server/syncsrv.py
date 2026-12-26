"""Хаб синка телефона с Маком: сервер LifeOS отдаёт и принимает файлы хранилища (решение 2026-09-27).

Мак — эталон: хранилище на диске и есть хаб, на Маке синкать нечего. Телефон (плагин LifeOS Chat, кнопка «Синк»)
сравнивает три состояния — у себя, на Маке и на прошлом синке — и зовёт четыре команды:

    GET  /sync/list              — файлы с отпечатками (sha1), отпечатки файлов плагина, правила пропуска
    GET  /sync/file?path=…       — файл (base64)
    POST /sync/put    {path, base, data}   — записать, если на Маке всё ещё версия `base` (иначе 409)
    POST /sync/delete {path, base}         — удалить в корзину, если на Маке всё ещё версия `base` (иначе 409)

`base` — отпечаток, который телефон видел на прошлом синке: запись поверх чужой правки невозможна, конфликт решает
плагин. Перезаписанное и удалённое не пропадает — `sync-trash/<дата>/` в папке состояния хранилища, 30 дней.
Что синкается — `sync_skip` в `lifeos.yaml` плюс правило: имя, начинающееся с «.» или «_», не синкается.
"""

import base64
import hashlib
import json
import os
import shutil
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "shell"))
from core import STATE, VAULT, lst  # noqa: E402

SKIP = tuple(lst("sync_skip"))
PLUGIN_DIR = ".obsidian/plugins/lifeos-chat/"
PLUGIN_FILES = ["main.js", "manifest.json", "styles.css"]   # плагин обновляет сам себя; data.json — у каждого свой
TRASH_DAYS = 30
_lock = threading.Lock()      # одна запись за раз: проверка base и запись — одно действие


class Conflict(Exception):
    def __init__(self, current):
        self.current = current


class Forbidden(Exception):
    pass


def syncable(rel):
    parts = [p for p in rel.split("/") if p]
    if not parts or any(p in (".", "..") for p in parts):
        return False
    return not rel.startswith(SKIP) and not any(p.startswith((".", "_")) for p in parts) \
        and not rel.endswith((".tmp", ".sync-part", ".session", ".session-journal", ".session-wal", ".session-shm"))


def sha1(data):
    return hashlib.sha1(data).hexdigest()


def trash_dir(root):
    return STATE / "sync-trash"


def _gc_trash(root):
    t = trash_dir(root)
    if not t.is_dir():
        return
    for d in t.iterdir():
        if d.is_dir() and time.time() - d.stat().st_mtime > TRASH_DAYS * 86400:
            shutil.rmtree(d, ignore_errors=True)


def _to_trash(root, rel, move=False):
    dest = trash_dir(root) / time.strftime("%Y-%m-%d") / (rel + time.strftime(".%H%M%S"))
    dest.parent.mkdir(parents=True, exist_ok=True)
    (shutil.move if move else shutil.copy2)(str(Path(root) / rel), str(dest))


def listing(root=VAULT):
    _gc_trash(root)
    root = Path(root)
    files = {}
    for d, dirs, names in os.walk(root):
        rel_d = os.path.relpath(d, root).replace(os.sep, '/')
        rel_d = "" if rel_d == "." else rel_d + "/"
        dirs[:] = [x for x in dirs if syncable(rel_d + x + "/")]
        for n in names:
            rel = rel_d + n
            if syncable(rel):
                data = (root / rel).read_bytes()
                files[rel] = {"hash": sha1(data), "size": len(data)}
    plugin = {f: sha1((root / PLUGIN_DIR / f).read_bytes()) for f in PLUGIN_FILES if (root / PLUGIN_DIR / f).exists()}
    return {"files": files, "plugin": plugin, "skip": list(SKIP)}


def read(rel, root=VAULT):
    plugin = rel.startswith(PLUGIN_DIR) and rel[len(PLUGIN_DIR):] in PLUGIN_FILES
    if not (syncable(rel) or plugin):
        raise Forbidden(rel)
    p = Path(root) / rel
    if not p.is_file():
        raise FileNotFoundError(rel)
    data = p.read_bytes()
    return {"path": rel, "hash": sha1(data), "data": base64.b64encode(data).decode()}


def writable(rel):
    """system/ пишет только Мак: телефон его читает, но не пишет и не удаляет."""
    return syncable(rel) and not rel.startswith("system/")


INCOMING = STATE / "sync-incoming.json"   # новые файлы, пришедшие с телефона: путь → время
INCOMING_KEEP = 3600


def _mark_incoming(root, rel):
    """Obsidian на Маке видит файл, записанный синком, как только что созданный. Плагин привязывает новые заметки
    к дневной — а эта уже привязана на телефоне, где её создали. По этой отметке плагин её пропускает."""
    f = INCOMING
    try:
        seen = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        seen = {}
    now = time.time()
    seen = {k: v for k, v in seen.items() if now - v < INCOMING_KEEP}
    seen[rel] = now
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(json.dumps(seen, ensure_ascii=False), encoding="utf-8", newline='\n')
    os.replace(tmp, f)


def put(rel, base, data_b64, root=VAULT):
    if not writable(rel):
        raise Forbidden(rel)
    data = base64.b64decode(data_b64)
    p = Path(root) / rel
    with _lock:
        current = sha1(p.read_bytes()) if p.is_file() else None
        if current != (base or None):
            raise Conflict(current)
        if not p.is_file():
            _mark_incoming(root, rel)       # до записи: плагин должен увидеть отметку раньше файла
        if p.is_file():
            _to_trash(root, rel)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".sync-part")
        tmp.write_bytes(data)
        os.replace(tmp, p)
    return {"hash": sha1(data)}


def delete(rel, base, root=VAULT):
    if not writable(rel):
        raise Forbidden(rel)
    p = Path(root) / rel
    with _lock:
        if not p.is_file():
            return {"deleted": False}
        current = sha1(p.read_bytes())
        if current != base:
            raise Conflict(current)
        _to_trash(root, rel, move=True)
        d = p.parent                       # пустые папки после переноса не копятся
        while d != Path(root) and d.is_dir() and not any(d.iterdir()):
            d.rmdir()
            d = d.parent
    return {"deleted": True}
