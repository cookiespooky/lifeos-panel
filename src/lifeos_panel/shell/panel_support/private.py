"""What is closed in the vault — for the shell and for sessions with a model.

- **Private** — notes with the private tag (`private_tag` in lifeos.yaml, `private` by default; `tagged()` is the one
  rule). `observe.py build` writes the list: `chat-settings.json` in the vault's state, Read bans in Claude's
  settings. The same file goes to Claude in the Obsidian chat, the walk and the shell's session (`--settings`), and
  here it closes the shell's vault view and `lifeos read`. No file (a vault without `observe`) — nothing is private,
  nothing changes.
- **Ignored in Obsidian** — `userIgnoreFilters` of the vault's `.obsidian/app.json`: the shell does not show it, as
  Obsidian does not. A session may read it — this is not a ban but order on the screen.
"""
import json
import re
from pathlib import Path

from core import STATE, VAULT, cfg

SETTINGS = STATE / 'chat-settings.json'
# The tag that closes a note, in the vault's own language: `private_tag` in lifeos.yaml, `private` by default.
TAG = str(cfg.get('private_tag') or 'private').lstrip('#')
_TAG = re.compile(r'(^|\s)#' + re.escape(TAG) + r'(?![\w-])|^tags:.*(?<![\w-])' + re.escape(TAG) + r'(?![\w-])', re.M)


_TAG_LIST = re.compile(r'^tags:[ \t]*(?:#.*)?\r?\n((?:(?:[ \t]*-[ \t]+[^\n]*|[ \t]*(?:#.*)?)\r?\n)+)', re.M)
_LIST_VALUE = re.compile(r'^[ \t]*-[ \t]+[\x22\x27#]*' + re.escape(TAG) + r'(?=[\x22\x27\s,\]]|$)', re.M)


def tagged(text):
    """Check inline tags and both inline and block YAML tag lists."""
    return bool(_TAG.search(text) or any(_LIST_VALUE.search(m[1]) for m in _TAG_LIST.finditer(text + '\n')))


_seen = {}


def _cached(path, build):
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return build(None)
    hit = _seen.get(path)
    if not hit or hit[0] != mtime:
        hit = _seen[path] = (mtime, build(path))
    return hit[1]


def _deny(path):
    """Read bans from Claude's settings → (files, folders) as absolute paths."""
    files, dirs = set(), []
    if not path:
        return files, dirs
    try:
        rules = json.loads(path.read_text(encoding='utf-8')).get('permissions', {}).get('deny', [])
    except (OSError, ValueError):
        return files, dirs
    for rule in rules:
        m = re.fullmatch(r'Read\((.+)\)', str(rule))
        if not m:
            continue
        p = m.group(1)
        p = p[1:] if p.startswith('//') else str(VAULT / p.lstrip('/'))
        if p.endswith('/**'):
            dirs.append(str(Path(p[:-3]).resolve()))
        else:
            files.add(str(Path(p).resolve()))
    return files, dirs


def _ignore(path):
    """Plain paths from Obsidian's `userIgnoreFilters`; expression filters (`/…/`) are skipped."""
    if not path:
        return []
    try:
        filters = json.loads(path.read_text(encoding='utf-8')).get('userIgnoreFilters') or []
    except (OSError, ValueError):
        return []
    return [f.strip().strip('/') for f in filters if isinstance(f, str) and f.strip() and not f.startswith('/')]


def private(p):
    """A file or folder is closed by the private tag (a folder — when the ban covers it whole)."""
    files, dirs = _cached(SETTINGS, _deny)
    real = str(Path(p).resolve())
    return real in files or any(real == d or real.startswith(d + '/') for d in dirs)


def ignored(rel):
    """A path from the vault root is ignored in Obsidian."""
    rel = str(rel).strip('/')
    return any(rel == f or rel.startswith(f + '/') for f in _cached(VAULT / '.obsidian' / 'app.json', _ignore))


def settings_args():
    """The flag for `claude -p`: the read bans of private notes, if this vault has them."""
    return ['--settings', str(SETTINGS)] if SETTINGS.is_file() else []
