"""Задачи с пульта (решение владельца 10.11): карточка задачи, правка её строки и «создать заметку». Одна точка записи
задач для пульта — не запись файла целиком из браузера, а правка одной строки на сервере.

- **Задача — строка `- [ ]` в формате Tasks** (`vault/tasklines.py`): в бэклоге или единственной строкой в своей
  заметке `tasks/<название>.md` (`type: task`; в свойствах — кто, о ком, сделка, источник). Статус, день ⏳, время,
  срок 📅 и приоритет — только в строке.
- **Строка находится** по 🆔, если он у неё есть; иначе по месту — файл и номер строки, со сверкой текста; строка
  съехала — по тому же тексту, если он в файле один. Не нашлась — отказ: файл изменили в другом месте, и чужую правку
  пульт не перепишет. Та же правка второй раз (ответ потерялся, очередь телефона дослала) — не ошибка: строка уже
  такая, какой её хотели сделать.
- **«Создать заметку»** — только у строки вне своей заметки: заметка `tasks/<текст задачи>.md` (`type: task`, пустые
  `who` и `about`), строка с вложенными **переезжает** в неё и получает 🆔 — в бэклоге не остаётся ни строки, ни ссылки.
- Читать карточку может страница (порт страниц: `/api/data?view=task`); писать — только оболочка после входа
  (`/api/task/set`, `/api/task/note`). Проверка — `workspace_check.py`, «Задачи с пульта».
"""
import datetime
import json
import os
import re
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core import cfg  # noqa: E402
from core import tasklines  # noqa: E402
from workspace_app import vault  # noqa: E402
from workspace_app.edit import DENY, Refuse, _atomic  # noqa: E402

TASKS = str(cfg.get('tasks') or 'tasks').strip('/')
BLOCK = re.compile(r'%%вычислено: пишет (?:calc\.py|lifeos model)%%.*?%%/вычислено%%\n?', re.S)
FM = re.compile(r'^---\n(.*?)\n---\n', re.S)
NOTE_KEYS = ('kind', 'who', 'about', 'deal', 'source', 'basis', 'text')
LOCK = threading.Lock()


def _today():
    return datetime.date.today().isoformat()


def _file(rel):
    """Заметка, где лежит задача: .md в хранилище, не в папке, которую пишет система (кроме папки задач)."""
    rel = str(rel or '').strip().lstrip('/')
    p = vault.safe(rel) if rel.endswith('.md') else None
    if not p or not p.is_file():
        raise Refuse('такой заметки в хранилище нет')
    for d in DENY:
        d = str(d).strip('/')
        if d and d != TASKS and (rel == d or rel.startswith(d + '/')):
            raise Refuse(f'папку {d}/ пишет система — задачу там правьте в Obsidian')
    return rel, p


def _props(text):
    """Плоские свойства заметки: ключ → значение (JSON-строка разбирается, иначе как есть)."""
    m = FM.match(text)
    out = {}
    for row in (m.group(1).split('\n') if m else []):
        k, sep, v = row.partition(':')
        if not sep or not re.fullmatch(r'[\w-]+', k):
            continue
        v = v.strip()
        try:
            out[k] = json.loads(v)
        except ValueError:
            out[k] = v
    return out


def _is_task_note(rel, text):
    return rel.startswith(TASKS + '/') and _props(text).get('type') == 'task'


def _find(lines, line, raw):
    """Номер строки задачи: по 🆔, по месту со сверкой текста, по тому же тексту, если он один; иначе None."""
    t = tasklines.parse(raw or '')
    if t is None:
        raise Refuse('это не строка задачи')
    if t['id']:
        hit = [i for i, l in enumerate(lines) if (x := tasklines.parse(l)) and x['id'] == t['id']]
        if len(hit) == 1:
            return hit[0]
    if isinstance(line, int) and 0 <= line < len(lines) and lines[line] == raw:
        return line
    hit = [i for i, l in enumerate(lines) if l == raw]
    return hit[0] if len(hit) == 1 else None


def _block(lines, i):
    """Строка задачи с вложенными (отступ глубже) — конец блока, не включая."""
    base = len(lines[i]) - len(lines[i].lstrip())
    j = i + 1
    while j < len(lines) and lines[j].strip() and len(lines[j]) - len(lines[j].lstrip()) > base:
        j += 1
    return j


def card(params):
    """Карточка задачи: разбор строки, где лежит, и — если задача в своей заметке — её свойства и текст."""
    rel, p = _file(params.get('file'))
    text = p.read_text(encoding='utf-8')
    lines = text.split('\n')
    i = _find(lines, params.get('line'), params.get('raw'))
    if i is None:
        raise Refuse('задача изменилась в файле — обновите страницу')
    t = tasklines.parse(lines[i])
    out = {'file': rel, 'line': i, 'raw': lines[i], 'task': t, 'today': _today(), 'note': None,
           'can_note': not _is_task_note(rel, text)}
    if not out['can_note']:
        props = _props(text)
        body = BLOCK.sub('', FM.sub('', text, count=1)).split('\n')
        body = [l for l in body if l != lines[i] and not re.match(r'^# ', l)]
        out['note'] = {'path': rel[:-3], 'props': {k: props[k] for k in NOTE_KEYS if props.get(k) not in (None, '')},
                       'text': '\n'.join(body).strip()}
    return out


def change(params):
    """Правка строки: done (true/false), day, time, due, priority — что передано; '' убирает. Возвращает новую строку."""
    ch = params.get('change')
    if not isinstance(ch, dict) or not ch:
        raise Refuse('нечего менять')
    kw = {}
    for k, v in ch.items():
        if k == 'done':
            kw['done'] = bool(v)
        elif k in ('day', 'due'):
            v = str(v or '')
            if v and not re.fullmatch(r'\d{4}-\d{2}-\d{2}', v):
                raise Refuse(f'{k} — дата ГГГГ-ММ-ДД')
            kw[k] = v
        elif k in ('time', 'priority'):
            kw[k] = str(v or '')
        else:
            raise Refuse(f'с пульта не меняется: {k}')
    raw = str(params.get('raw') or '')
    try:
        want = tasklines.edit(raw, _today(), **kw)
    except ValueError as e:
        raise Refuse(str(e))
    rel, p = _file(params.get('file'))
    with LOCK:
        lines = p.read_text(encoding='utf-8').split('\n')
        i = _find(lines, params.get('line'), raw)
        if i is None:
            again = [k for k, l in enumerate(lines) if l == want]
            if len(again) == 1:                        # эта правка уже записана: ответ потерялся, повтор
                return {'file': rel, 'line': again[0], 'raw': want}
            raise Refuse('задача изменилась в файле, пока была открыта — обновите страницу и поправьте снова')
        try:
            lines[i] = tasklines.edit(lines[i], _today(), **kw)
        except ValueError as e:
            raise Refuse(str(e))
        _atomic(p, '\n'.join(lines))
    return {'file': rel, 'line': i, 'raw': lines[i]}


def _name(t):
    """Имя заметки задачи — её текст без ссылок, тегов и знаков, которых не бывает в имени файла."""
    s = re.sub(r'\[\[(?:[^\]|]*\|)?([^\]]*)\]\]', r'\1', t['text'])
    s = re.sub(r'(?:^|\s)#[\w/-]+', ' ', s)
    s = re.sub(r'[\\/:*?"<>|#^\[\]\x00-\x1f]+', ' ', s)
    return re.sub(r'\s+', ' ', s).strip(' .')[:80].strip(' .') or 'задача'


def make_note(params):
    """«Создать заметку»: строка из бэклога (или другой заметки) переезжает в новую `tasks/<текст>.md` с 🆔."""
    rel, p = _file(params.get('file'))
    with LOCK:
        text = p.read_text(encoding='utf-8')
        if _is_task_note(rel, text):
            raise Refuse('у задачи уже есть своя заметка')
        lines = text.split('\n')
        i = _find(lines, params.get('line'), params.get('raw'))
        if i is None:
            raise Refuse('задача изменилась в файле — обновите страницу')
        t = tasklines.parse(lines[i])
        if t['indent']:
            raise Refuse('вложенная задача переезжает вместе со своей — создайте заметку у верхней')
        j = _block(lines, i)
        taken = {x['id'] for l in lines if (x := tasklines.parse(l)) and x['id']}
        for f in (vault.ROOT / TASKS).rglob('*.md') if (vault.ROOT / TASKS).is_dir() else []:
            try:
                taken |= {x['id'] for l in f.read_text(encoding='utf-8').split('\n') if (x := tasklines.parse(l)) and x['id']}
            except (OSError, UnicodeDecodeError):
                pass
        moved = [tasklines.edit(lines[i], _today(), id=t['id'] or tasklines.new_id(taken))] + lines[i + 1:j]
        folder = vault.ROOT / TASKS
        folder.mkdir(parents=True, exist_ok=True)
        base, n = _name(t), 1
        props = {'type': 'task', 'kind': 'задача', 'who': '', 'about': '', 'text': t['text'], 'basis': 'со слов',
                 'source': f'пульт, из {rel[:-3]}', 'created': f'{datetime.datetime.now():%Y-%m-%d %H:%M}'}
        head = '---\n' + ''.join(f'{k}: {json.dumps(v, ensure_ascii=False)}\n' for k, v in props.items()) + '---\n\n'
        while True:
            q = folder / (base + (f' {n}' if n > 1 else '') + '.md')
            try:
                with open(q, 'x', encoding='utf-8', newline='\n') as f:          # чужую заметку с тем же именем не перезаписать
                    f.write(head + f'# {q.stem}\n\n' + '\n'.join(moved) + '\n')
                break
            except FileExistsError:
                n += 1
        del lines[i:j]
        if i < len(lines) and i > 0 and not lines[i].strip() and not lines[i - 1].strip():
            del lines[i]                               # не оставлять двойной пустой строки на месте задачи
        try:
            _atomic(p, '\n'.join(lines))
        except OSError:
            os.remove(q)
            raise
    new = q.relative_to(vault.ROOT).as_posix()
    return {'path': new, 'raw': moved[0], 'from': rel}
