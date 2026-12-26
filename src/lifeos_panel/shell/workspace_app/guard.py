"""Файлы оболочки неприкосновенны для модели, у которой нет своего запрета на правку.

Claude Code получает запрет списком (`--disallowedTools Edit(…)`), а у Codex такого нет: его песочница
`workspace-write` разрешает запись во всю рабочую папку, а у владельца это может быть общая папка проектов — вместе с кодом оболочки.
Поэтому оболочка снимает копию своих файлов перед ходом и после хода возвращает их. Отвергнутая версия не
пропадает: она кладётся в `keep/` с теми же относительными путями — посмотреть, что модель пыталась изменить.
"""
import time
from pathlib import Path

SKIP_DIRS = {'__pycache__', 'node_modules', '.git'}


def _files(paths):
    for p in map(Path, paths):
        if p.is_file():
            yield p
        elif p.is_dir():
            for f in sorted(p.rglob('*')):
                if f.is_file() and not SKIP_DIRS & set(f.relative_to(p).parts) and f.suffix != '.pyc':
                    yield f


def take(paths):
    """Снимок: путь → содержимое; и список корней, чтобы после хода найти новые файлы в тех же папках."""
    roots = [Path(p) for p in paths]
    files = {}
    for f in _files(roots):
        try:
            files[f] = f.read_bytes()
        except OSError:
            pass
    return {'roots': roots, 'files': files}


def _rel(f, roots):
    for r in roots:                                      # от папки корня: workspace.py, workspace_app/chat.py
        try:
            return f.relative_to(r.parent)
        except ValueError:
            continue
    return Path(f.name)


def restore(snapshot, keep):
    """Вернуть файлы как были. → список относительных путей, которые модель меняла (пусто — ничего не трогала).
    Изменённый и новый файл сначала копируется в `keep/<путь>`, удалённый — восстанавливается из снимка."""
    roots, before = snapshot['roots'], snapshot['files']
    now = {f: None for f in _files(roots)}
    changed = []
    for f in sorted(set(before) | set(now)):
        old = before.get(f)
        try:
            cur = f.read_bytes() if f.is_file() else None
        except OSError:
            cur = None
        if cur == old:
            continue
        rel = _rel(f, roots)
        changed.append(rel.as_posix())
        if cur is not None:                              # версию модели — в сторону, не в никуда
            dst = Path(keep) / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(cur)
        if old is None:
            f.unlink()
        else:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(old)
    return changed


def keep_dir(base):
    """Папка для отвергнутого одного хода: base/ГГГГ-ММ-ДД_ЧЧММСС."""
    return Path(base) / time.strftime('%Y-%m-%d_%H%M%S')
