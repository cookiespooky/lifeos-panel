"""Заметки с пульта: новая мысль во входящие и правка заметки. Единственная запись в хранилище, которую оболочка делает
по руке человека; «Хранилище» (`vault.py`) и порт страниц по-прежнему только читают.

- **Новая** — во входящие, как мысль, написанная боту (`botpull.py`): `<bot_inbox>/ГГГГ-ММ-ДД ЧЧ-ММ <первая строка>.md`,
  шапка `created`, `type: raw`, `source: workspace`, `daily`. Разбирает её дайджест, как всё во входящих. Имя не
  перезаписывает существующую заметку.
- **Правка** — только заметки `.md`, видные в «Хранилище» (`vault.safe`: не служебное, не исключённое, не приватное),
  и не в папках со своим писателем (`DENY`, в хранилище — ключ `workspace_edit_deny`): их пишет система, а у файла —
  один писатель, иначе синк потеряет одну из сторон.
- **Сохраняется, только если текст заметки не менялся с открытия** (`rev` — отпечаток sha1 её байтов): иначе отказ,
  правка остаётся в окне. Не время изменения: Templater в Obsidian на Маке перезаписывает каждый новый файл тем же
  текстом через 300 мс после появления, и по времени только что созданная заметка выглядела бы чужой правкой. Тот же
  текст, что уже записан (ответ на сохранение потерялся, жмут ещё раз), — не конфликт. Запись — через временный файл
  и замену, оборванная не обрежет заметку.
- **Заметка с телефона, пока Мак спал** (очередь в `shell.js`) приходит со своим номером `id` и временем `at`, когда её
  написали: имя и `created` — по этому времени; номер записан в `STATE/workspace-notes.json`, и повтор той же заметки
  (ответ потерялся по дороге) не создаёт вторую — возвращается первая.
- **Файл к заметке** (`attach`) — рядом с ней, в `<папка заметки>/files/` (в хранилище такие папки вне git), под своим
  именем; имя занято — с номером, чужой файл не перезаписывается. Только к заметке, которую можно править (те же правила),
  не `.md` и не больше `FILE_MAX`. Ссылку `![[…]]` в текст вставляет редактор, и она сохраняется обычной правкой — у
  текста заметки по-прежнему один писатель.
- **Удалить** (`remove`) — не стирает, а переносит заметку в корзину хранилища `.trash/` (как «В корзину Obsidian»),
  с её путём: `.trash/<путь заметки>`, занятое имя — с номером. Те же правила, что у правки, и та же проверка версии:
  заметка изменилась с открытия — отказ. Файлы из её `files/` остаются на месте: на них могут ссылаться другие.
- **Черновик в своей папке** (`draft`) — пустой пост контент-плана в папке постов (`socialpage.py`); правка времени и
  сетей поста идёт через `save` — с той же проверкой версии.
- Зовётся только с порта оболочки после входа (`/api/note*` в `workspace.py`); страница может лишь попросить
  оболочку открыть редактор (`postMessage`). Проверка — `workspace_check.py`, «Заметки с пульта».
"""
import datetime
import hashlib
import json
import os
import re
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core import STATE, cfg, lst  # noqa: E402
from workspace_app import vault  # noqa: E402

INBOX = str(cfg.get('bot_inbox') or 'inbox').strip('/')
DENY = lst('workspace_edit_deny', ['system', 'server', 'chat', 'tasks', 'events', 'digests', 'workspace',
                                   INBOX + '/forwarded'])
MAX = 1_000_000                                          # байт текста заметки
FILE_MAX = 25 * 1024 * 1024                              # байт файла к заметке
SENT = STATE / 'workspace-notes.json'                    # номер заметки с телефона → путь: повтор не создаёт вторую
SENT_KEEP = 2000
CID = re.compile(r'[A-Za-z0-9-]{8,64}')
LATE = 60 * 86400                                        # время написания старше — не верим, берём «сейчас»
LOCK = threading.Lock()


class Refuse(Exception):
    pass


def _rel(rel):
    return str(rel or '').strip().lstrip('/')


def why_not(rel):
    """Почему заметку нельзя править с пульта; пустая строка — можно."""
    rel = _rel(rel)
    if not rel.endswith('.md'):
        return 'с пульта правятся только заметки .md'
    if not vault.safe(rel):
        return 'такой заметки в хранилище нет'
    for d in DENY:
        d = str(d).strip('/')
        if d and (rel == d or rel.startswith(d + '/')):
            return f'папку {d}/ пишет система — правьте её в Obsidian'
    return ''


def _stamp(p):
    """Версия заметки для проверки «не менялась с открытия» — отпечаток текста, а не время изменения."""
    return hashlib.sha1(p.read_bytes()).hexdigest()


def _atomic(p, text):
    tmp = p.with_name('.' + p.name + '.tmp')
    tmp.write_text(text, encoding='utf-8', newline='\n')
    os.replace(tmp, p)


def _check(text):
    if not isinstance(text, str):
        raise Refuse('текст заметки — строкой')
    if len(text.encode()) > MAX:
        raise Refuse('заметка больше 1 МБ')


def load(rel):
    """Текст заметки целиком (со шапкой) и её версия — для редактора."""
    why = why_not(rel)
    if why:
        raise Refuse(why)
    p = vault.safe(_rel(rel))
    try:
        text = p.read_text(encoding='utf-8')
    except (OSError, UnicodeDecodeError):
        raise Refuse('заметка не читается как текст')
    return {'path': _rel(rel), 'name': p.stem, 'text': text, 'rev': _stamp(p), 'meta': vault.meta()}


def save(rel, text, rev):
    """Записать правку. Текст заметки изменился с открытия (Obsidian, телефон, модель) — отказ, ничего не пишется."""
    why = why_not(rel)
    if why:
        raise Refuse(why)
    _check(text)
    p = vault.safe(_rel(rel))
    with LOCK:
        now = _stamp(p)
        if now == hashlib.sha1(text.encode('utf-8')).hexdigest():   # уже записано — повтор, а не конфликт
            return {'path': _rel(rel), 'rev': now}
        if now != str(rev):
            raise Refuse('заметка изменилась, пока была открыта: скопируйте правку, откройте заметку заново и внесите её')
        _atomic(p, text)
    return {'path': _rel(rel), 'rev': _stamp(p)}


TRASH = '.trash'


def remove(rel, rev):
    """Убрать заметку в корзину хранилища (`.trash/<путь>`); изменилась с открытия — отказ, ничего не трогается."""
    why = why_not(rel)
    if why:
        raise Refuse(why)
    rel = _rel(rel)
    p = vault.safe(rel)
    with LOCK:
        if _stamp(p) != str(rev):
            raise Refuse('заметка изменилась, пока была открыта: откройте её заново и удалите ещё раз')
        dest = vault.ROOT / TRASH / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        for n in range(1, 1000):
            f = dest if n == 1 else dest.with_name(f'{dest.stem} ({n}){dest.suffix}')
            if not f.exists():
                break
        else:
            raise Refuse('в корзине слишком много заметок с таким именем')
        os.replace(p, f)
    return {'path': rel, 'trash': f.relative_to(vault.ROOT).as_posix()}


def attach(rel, name, body):
    """Положить файл рядом с заметкой — `<папка заметки>/files/<имя>`; путь, имя и ссылка для текста заметки."""
    why = why_not(rel)
    if why:
        raise Refuse(why)
    if len(body) > FILE_MAX:
        raise Refuse(f'файл больше {FILE_MAX // 1024 // 1024} МБ')
    if not body:
        raise Refuse('пустой файл')
    name = re.sub(r'[^\w.\- ()]+', '_', Path(str(name or 'файл')).name).strip(' .') or 'файл'
    if name.lower().endswith('.md'):
        raise Refuse('заметку файлом не прикрепить — ссылкой [[…]] в тексте')
    folder = vault.safe(_rel(rel)).parent / 'files'
    if folder.is_symlink() or (folder.exists() and not folder.is_dir()):
        raise Refuse('рядом с заметкой «files» — не папка')
    stem, ext = Path(name).stem, Path(name).suffix
    with LOCK:
        folder.mkdir(exist_ok=True)
        for n in range(1, 1000):
            f = folder / (name if n == 1 else f'{stem} ({n}){ext}')
            try:
                with open(f, 'xb') as out:                   # только новый файл: занятое имя — следующий номер
                    out.write(body)
                break
            except FileExistsError:
                continue
        else:
            raise Refuse('слишком много файлов с таким именем')
    if not vault.shown(f):                                   # папка исключена в Obsidian или приватна — файл не нужен
        f.unlink()
        raise Refuse('файлы этой заметки в «Хранилище» не видны — прикрепите в Obsidian')
    path = f.relative_to(vault.ROOT).as_posix()
    embed = '!' if f.suffix.lower() in vault.RAW else ''
    return {'path': path, 'name': f.name, 'size': len(body), 'link': f'{embed}[[{path}]]'}


def draft(folder, prefix, text, now=None):
    """Новая заметка в названной папке хранилища (черновик поста — `socialpage.new_post`): имя — «<prefix> ГГГГ-ММ-ДД ЧЧ-ММ»,
    занятое — с номером; чужую заметку не перезаписывает. Папка — видная в «Хранилище» и не со своим писателем."""
    folder = Path(folder)
    if not folder.is_relative_to(vault.ROOT):
        raise Refuse('папка вне хранилища — заметку с пульта не создать')
    rel = folder.relative_to(vault.ROOT).as_posix()
    why = why_not(rel + '/x.md')
    if why and why != 'такой заметки в хранилище нет':
        raise Refuse(why)
    _check(text)
    stamp = (now or datetime.datetime.now()).strftime('%Y-%m-%d %H-%M')
    with LOCK:
        folder.mkdir(parents=True, exist_ok=True)
        for i in range(1, 100):
            f = folder / (f'{prefix} {stamp}' + (f' ({i})' if i > 1 else '') + '.md')
            try:
                with open(f, 'x', encoding='utf-8', newline='\n') as out:
                    out.write(text)
                break
            except FileExistsError:
                continue
        else:
            raise Refuse('слишком много новых заметок в эту минуту')
    if not vault.shown(f):
        f.unlink()
        raise Refuse('папка в «Хранилище» не видна — заметку с пульта не создать')
    return {'path': f.relative_to(vault.ROOT).as_posix()}


def _title(text):
    for line in text.splitlines():
        line = re.sub(r'^\s*(#+|[-*+]\s+(\[.\]\s+)?|>\s*)', '', line).strip()
        if line:
            line = re.sub(r'[\\/:*?"<>|#^\[\]\x00-\x1f]+', ' ', line)
            return re.sub(r'\s+', ' ', line)[:50].strip(' .') or 'мысль'
    return 'мысль'


def _sent():
    try:
        d = json.loads(SENT.read_text(encoding='utf-8'))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _remember(cid, rel):
    d = _sent()
    d[cid] = rel
    d = dict(list(d.items())[-SENT_KEEP:])
    SENT.parent.mkdir(parents=True, exist_ok=True)
    _atomic(SENT, json.dumps(d, ensure_ascii=False))


def _when(at, now):
    """Время, когда заметку написали на телефоне (мс с 1970); будущее или слишком старое — «сейчас»."""
    try:
        t = datetime.datetime.fromtimestamp(float(at) / 1000)
    except (TypeError, ValueError, OverflowError, OSError):
        return now
    return t if now - datetime.timedelta(seconds=LATE) <= t <= now + datetime.timedelta(minutes=5) else now


def new(text, now=None, cid=None, at=None):
    """Новая заметка во входящих. Возвращает путь и версию — дальше её правят как любую. cid — номер заметки
    из очереди телефона: та же заметка второй раз не записывается; at — когда её написали."""
    _check(text)
    body = text.strip()
    if not body:
        raise Refuse('пустая заметка')
    if cid is not None and not (isinstance(cid, str) and CID.fullmatch(cid)):
        raise Refuse('номер заметки — 8–64 латинских букв, цифр и дефисов')
    now = now or datetime.datetime.now()
    now = _when(at, now) if at is not None else now
    head = {'created': f'{now:%Y-%m-%d %H:%M}', 'type': 'raw', 'source': 'workspace', 'daily': f'[[{now:%Y-%m-%d}]]'}
    full = '---\n' + ''.join(f'{k}: {json.dumps(v, ensure_ascii=False)}\n' for k, v in head.items()) + '---\n\n' + body + '\n'
    folder = vault.ROOT / INBOX
    if not folder.resolve().is_relative_to(vault.ROOT):
        raise Refuse('папка входящих — вне хранилища')
    base = f'{now:%Y-%m-%d %H-%M} {_title(body)}'
    with LOCK:                                            # проверка повтора и запись — под одним замком
        seen = _sent().get(cid) if cid else None
        if seen:                                          # ответ в прошлый раз потерялся — заметка уже есть
            q = vault.ROOT / seen
            return {'path': seen, 'rev': _stamp(q) if q.is_file() else '', 'again': True}
        folder.mkdir(parents=True, exist_ok=True)
        i = 1
        while True:
            p = folder / (base + (f' {i}' if i > 1 else '') + '.md')
            try:
                with open(p, 'x', encoding='utf-8', newline='\n') as f:          # 'x' — чужое не перезаписать даже в гонке
                    f.write(full)
                break
            except FileExistsError:
                i += 1
        if cid:
            _remember(cid, p.relative_to(vault.ROOT).as_posix())
    return {'path': p.relative_to(vault.ROOT).as_posix(), 'rev': _stamp(p)}
