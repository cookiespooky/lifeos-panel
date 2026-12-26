"""Раздел «Хранилище» оболочки: дерево папок и содержимое файла. Только чтение — здесь нет ни одной записи.

Показывается всё хранилище, кроме служебного: имён с точки (`.git`, `.obsidian`, `.lifeos`), папки состояния,
того, что ссылкой уводит за пределы хранилища, исключённого в Obsidian и заметок с тегом «приватное» (`private.py`). Текст файла отдаётся как есть, свойства заметки — отдельно;
картинка и PDF — своим адресом, чтобы открыть в браузере; документы, архивы, svg (`DOWNLOAD`) — только скачиванием.
Остальные виды файлов только называются.
"""
import datetime
import os
import re
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core import STATE, VAULT, lst  # noqa: E402
from core import ignored, is_private as private  # noqa: E402

ROOT = VAULT.resolve()
SKIP = {'node_modules', '__pycache__'}
TEXT = {'.md', '.txt', '.yaml', '.yml', '.json', '.csv', '.canvas', '.py', '.js', '.sh', '.css', '.html', '.toml'}
RAW = {'.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.gif': 'image/gif', '.webp': 'image/webp',
       '.pdf': 'application/pdf'}                            # что отдаётся файлом; разметка с кодом (svg, html) — никогда
# что отдаётся только скачиванием: octet-stream + attachment + nosniff — браузер файл не открывает и не исполняет
# (svg и html тоже: показом не отдаются никогда). Предел — чтобы не тащить в память видео и архивы на гигабайты.
DOWNLOAD = {'.docx', '.doc', '.xlsx', '.xls', '.pptx', '.ppt', '.odt', '.ods', '.rtf', '.csv', '.txt', '.zip', '.rar', '.7z',
            '.svg', '.ai', '.eps', '.psd', '.cdr', '.heic', '.tif', '.tiff', '.mp4', '.mov', '.mp3', '.m4a', '.ogg', '.json', '.xml'}
DOWNLOAD_MAX = 200 * 1024 * 1024
LIMIT = 300_000                                              # знаков текста на страницу
MANY = 5000                                                  # записей дерева
META = ('position', 'created', 'updated', 'modified', 'author', 'cssclasses', 'cssclass')   # служебные свойства


def frontmatter(path):
    """Свойства заметки парами [ключ, значение] — разобранный YAML (списки и вложенное как есть) — и текст после шапки.
    Шапка не читается как YAML — строки «ключ: значение» как есть, и третьим значением True («шапка кривая»)."""
    text = open(path, encoding='utf-8').read()
    m = re.match(r'---\n(.*?)\n---\n?', text, re.S)
    if not m:
        return [], text, False
    head, text = m.group(1), text[m.end():]
    try:
        data = yaml.safe_load(head)
    except yaml.YAMLError:
        data = None
    if isinstance(data, dict):
        return [(str(k), _plain(v)) for k, v in data.items()], text, False
    fm = []
    for line in head.split('\n'):
        k, _, v = line.partition(':')
        fm.append((k.strip(), v.strip()))
    return fm, text, bool(head.strip())


def _plain(v):
    """Значение свойства для JSON: даты — строкой ISO, остальное как есть."""
    if isinstance(v, (datetime.date, datetime.datetime)):
        return v.isoformat()
    if isinstance(v, list):
        return [_plain(x) for x in v]
    if isinstance(v, dict):
        return {str(k): _plain(x) for k, x in v.items()}
    return v


def meta():
    """Служебные свойства: страница и редактор их прячут (они остаются в заметке). `note_meta` в lifeos.yaml — свой список."""
    return [str(x) for x in lst('note_meta', META)]


LINK = re.compile(r'\[\[([^\]|#]+)')
BACK = 200                                                   # ссылающихся заметок на страницу


def backlinks(p):
    """Видные заметки, где есть [[имя этой заметки]] (по имени или по пути), — путями, по алфавиту."""
    me = {p.stem.lower(), p.relative_to(ROOT).with_suffix('').as_posix().lower()}
    out = []
    for r, ds, fs in os.walk(ROOT):
        ds[:] = sorted(d for d in ds if not d.startswith('.') and d not in SKIP)
        for f in sorted(fs):
            if not f.endswith('.md'):
                continue
            q = Path(r) / f
            if q == p or not shown(q):
                continue
            try:
                body = q.read_text(encoding='utf-8')
            except (OSError, UnicodeDecodeError):
                continue
            if '[[' in body and any(n.strip().removesuffix('.md').lower() in me
                                    or Path(n.strip()).stem.lower() in me for n in LINK.findall(body)):
                out.append(q.relative_to(ROOT).as_posix())
                if len(out) >= BACK:
                    return out
    return out


def shown(p):
    """Файл или папка видны в разделе: не служебные и лежат внутри хранилища."""
    try:
        real = p.resolve()
        rel = p.relative_to(ROOT)
    except (OSError, ValueError):
        return False
    if any(x.startswith('.') or x in SKIP for x in rel.parts) or not real.is_relative_to(ROOT):
        return False
    state = STATE.resolve()
    if real == state or real.is_relative_to(state):
        return False
    return not (ignored(rel.as_posix()) or private(p))      # исключённое в Obsidian и приватное — не показываются


def safe(rel):
    """Путь из запроса → файл хранилища или None."""
    if not rel or '\0' in rel:
        return None
    p = ROOT / rel
    return p if shown(p) and p.is_file() else None


def tree():
    """Дерево папок с числом файлов и недавно изменённые файлы."""
    left, recent = [MANY], []

    def walk(folder):
        dirs, files = [], []
        try:
            items = sorted(folder.iterdir(), key=lambda x: x.name.lower())
        except OSError:
            items = []
        for x in items:
            if left[0] <= 0 or not shown(x):
                continue
            left[0] -= 1
            rel = x.relative_to(ROOT).as_posix()
            if x.is_dir():
                sub = walk(x)
                dirs.append({'name': x.name, 'path': rel, **sub})
            elif x.is_file():
                st = x.stat()
                files.append({'name': x.name, 'path': rel})
                recent.append((st.st_mtime, rel))
        return {'dirs': dirs, 'files': files, 'count': len(files) + sum(d['count'] for d in dirs)}

    out = walk(ROOT)
    out['recent'] = [{'path': p, 'at': f'{datetime.datetime.fromtimestamp(t):%d.%m.%Y %H:%M}'}
                     for t, p in sorted(recent, reverse=True)[:12]]
    out['cut'] = left[0] <= 0
    return out


def read(rel):
    """Содержимое файла для страницы: свойства и текст заметки, текст файла или адрес картинки и PDF."""
    p = safe(rel)
    if not p:
        return None
    st, ext = p.stat(), p.suffix.lower()
    out = {'path': p.relative_to(ROOT).as_posix(), 'name': p.name, 'size': st.st_size,
           'at': f'{datetime.datetime.fromtimestamp(st.st_mtime):%d.%m.%Y %H:%M}', 'kind': 'other'}
    out['download'] = ext in RAW or (ext in DOWNLOAD and st.st_size <= DOWNLOAD_MAX)   # кнопка «Скачать»
    if ext in RAW:
        out['kind'] = 'pdf' if ext == '.pdf' else 'image'
    elif ext in TEXT:
        try:
            fm, text, bad = frontmatter(str(p)) if ext == '.md' else ([], p.read_text(encoding='utf-8'), False)
        except (OSError, UnicodeDecodeError):
            return out
        out.update(kind='md' if ext == '.md' else 'text', fm=[[k, v] for k, v in fm if k], text=text[:LIMIT],
                   cut=len(text) > LIMIT)
        if ext == '.md':                                     # связи внизу заметки: кто ссылается на неё
            out.update(meta=meta(), fm_bad=bad, backlinks=backlinks(p))
    return out


def raw(rel, download=False):
    """Файл хранилища: (файл, вид, скачиванием ли) или None. Картинка и PDF — показом (с `download` — скачиванием),
    виды из `DOWNLOAD` — только скачиванием и как `application/octet-stream`."""
    p = safe(rel)
    if not p:
        return None
    ext = p.suffix.lower()
    if ext in RAW:
        return p, RAW[ext], download
    if ext in DOWNLOAD and p.stat().st_size <= DOWNLOAD_MAX:
        return p, 'application/octet-stream', True
    return None
