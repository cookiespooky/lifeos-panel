"""Чат оболочки: постоянная сессия Claude Code — та же, что в VS Code рядом с хранилищем.

Сообщение человека уходит в `claude -p` из папки `cwd` оболочки (`workspace_cwd`: свои CLAUDE.md, правила, навыки и
память); первое — с `--session-id`, следующие — с `--resume`, так что модель помнит разговор. Права — режим Claude Code
(`mode`: `auto` или `manual` с мостом подтверждений), правка кода оболочки запрещена списком `deny`. Разговоры
отвечают параллельно, каждый своим процессом (`RUNS`, не больше `PARALLEL` разом); в одном разговоре — по одному ходу.

На диске — файл сессий (`STORE`, его задаёт оболочка): сессии с сообщениями и счётчиками, чтобы к сессии можно было
вернуться. Счётчики берутся из ответа самой модели: сколько токенов сейчас в контексте и каков предел окна, расход в
долларах счётчика Claude Code (он считает сессию целиком, с первого сообщения), срок кеша — пока он не истёк, контекст
«тёплый» и следующий ответ дешевле и быстрее.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core import CLI, OWNER, STATE, VAULT  # noqa: E402
from core import private  # noqa: E402
import walk as walker  # noqa: E402

STORE = STATE / 'workspace' / 'sessions.json'   # оболочка задаёт свой
LIMITS = STATE / 'workspace' / 'limits.json'    # последнее, что Claude Code сказал о лимитах подписки (rate_limit_event)
PROMPT = Path(__file__).resolve().parent / 'prompt.md'   # оболочка подставляет собранный
LOCK = threading.Lock()                       # файл сессий
STOPPED = set()                               # answers stopped by stop(): Windows has no signals, terminate() exits with 1
RUNS = {}                                     # идущие ответы: разговор → процесс Claude Code (None — ещё запускается)
PARALLEL = 4                                  # сколько разговоров отвечают разом: каждый тратит лимит подписки
KEEP = 40                                     # сессий в списке
WINDOW = 200_000                              # предел окна, пока модель не назвала свой


NOTE_TOOLS = ('Write', 'Edit', 'MultiEdit')
# Что записано, команды `lifeos` печатают сами: `model add|set|batch` — «записано: путь», «изменено: путь.md — ключи»,
# `note` — «путь § раздел: строка», «идея заведена: путь».
WROTE = re.compile(r'(?m)^(?:записано|изменено|идея заведена|заметка дня создана по шаблону|idea created|day note created from its template): (.+?\.md)\b|^(\S[^\n§]*?\.md) § ')


class Refuse(Exception):
    pass


class Trace:
    """Граф хода: что модель прочла и что записала. Чтение и поиск разбирает `Walk` из `lifeos/shell/walk.py`; записи — по пути у Write и Edit и по выводу команд `lifeos`. Ошибка команды — не запись."""

    def __init__(self):
        self.walk = walker.Walk()
        self.writes = {}         # tool_use_id → путь (Write, Edit) или None (Bash: путь — в выводе)
        self.wrote = []
        self.actions = []       # нормализованные названия инструментов; содержимое не сохраняется

    def asked(self, c):
        name, inp, tid = c.get('name'), c.get('input') or {}, c.get('id')
        from workspace_app import automation
        self.actions.append(automation.action(name, inp))
        if name in ('Read', 'Grep', 'Glob'):
            self.walk._decided({'name': name, 'id': tid, 'json': json.dumps(inp)})
        elif name in NOTE_TOOLS and inp.get('file_path'):
            self.writes[tid] = walker.rel(inp['file_path'])
        elif name == 'Bash':
            self.writes[tid] = None

    def result(self, c):
        """Результат команды → (граф изменился, записано новое)."""
        tid = c.get('tool_use_id')
        if tid in self.walk.tools:
            self.walk._done(c)
            return True, False
        if tid not in self.writes:
            return False, False
        path = self.writes.pop(tid)
        if c.get('is_error'):
            return False, False
        body = c.get('content')
        if isinstance(body, list):
            body = '\n'.join(x.get('text', '') for x in body if isinstance(x, dict))
        paths = [path] if path else [m.group(1) or m.group(2) for m in WROTE.finditer(str(body or ''))]
        new = [p for p in paths if p not in self.wrote]
        self.wrote += new
        return bool(new), bool(new)

    def state(self):
        """Граф для страницы: узлы — прочитанное, записанное, найденное, но не открытое (`seen`), и то, что модель
        сейчас открывает (`plan`); связи — ссылки между ними (у прочитанных — из `Walk`, у записанных — из файла)."""
        read, links_of = [], {}
        for p, ok, links in self.walk.reads:
            if ok and p not in read:
                read.append(p)
                links_of[p] = links
        for p in self.wrote:
            links_of.setdefault(p, walker.links_of(str(VAULT / p)))
        done = set(read) | set(self.wrote)
        plan = [x for x in dict.fromkeys(walker.rel(t['path']) for t in self.walk.tools.values() if t['tool'] == 'Read') if x not in done]
        seen = [f for f in self.walk.found if f not in done and f not in plan][:6]
        names = {Path(p).stem.lower(): p for p in read + self.wrote + seen + plan}
        pairs = sorted({tuple(sorted((p, names[n]))) for p, ls in links_of.items() for n in ls if n in names and names[n] != p})
        return {'read': read, 'wrote': list(self.wrote), 'found': len(self.walk.found), 'seen': seen, 'plan': plan,
                'links': [list(x) for x in pairs]}


def _load():
    try:
        return json.loads(STORE.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {'sessions': []}


def _save(data):
    STORE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STORE.with_suffix('.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf-8', newline='\n')
    tmp.replace(STORE)


def _find(data, sid):
    return next((s for s in data['sessions'] if s['id'] == sid), None)


def brief(s):
    """Сессия без сообщений — для списка и для счётчиков панели."""
    return {k: s.get(k) for k in ('id', 'title', 'created', 'at', 'turns', 'context', 'window', 'out', 'cost', 'warm_until', 'ttl', 'provider')}


def listing():
    with LOCK:
        return [brief(s) for s in sorted(_load()['sessions'], key=lambda s: s.get('at') or 0, reverse=True)]


def get(sid):
    with LOCK:
        s = _find(_load(), sid)
    return ({**brief(s), 'messages': s['messages'], 'busy': sid in RUNS} if s else None)


def new(provider='claude'):
    """Новая сессия: пустая, модель о прежних ничего не знает."""
    s = {'id': str(uuid.uuid4()), 'provider': provider, 'title': '', 'created': int(time.time()), 'at': int(time.time()), 'turns': 0,
         'context': 0, 'window': WINDOW, 'out': 0, 'cost': 0.0, 'warm_until': 0, 'ttl': 0, 'messages': []}
    with LOCK:
        data = _load()
        data['sessions'] = ([s] + [x for x in data['sessions'] if x['messages']])[:KEEP]     # пустые не копятся
        _save(data)
    return brief(s)


def busy():
    """Разговоры, в которых модель сейчас отвечает."""
    return list(RUNS)


def stop(sid=None):
    """Остановить ответ в разговоре sid; без sid — во всех."""
    hit = False
    for k, p in list(RUNS.items()):
        if (sid is None or k == sid) and p and p.poll() is None:
            STOPPED.add(k)
            p.terminate()
            hit = True
    return hit


def _system(lifeos):
    text = PROMPT.read_text(encoding='utf-8')
    for k, v in (('lifeos', lifeos), ('owner', f'Владельца зовут {OWNER}.' if OWNER else '')):
        text = text.replace('{{' + k + '}}', v)
    return text + (f'\nFor local images in your reply use ![description](<path.png>) with a path relative to {VAULT}. '
                   'Keep new images requested by the user in the vault files/ directory unless they specify another destination.')


def limits():
    """Лимиты подписки по видам (пять часов, неделя): статус, когда сбросится, доля — как их прислал Claude Code."""
    try:
        return json.loads(LIMITS.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def _limit(info):
    if not isinstance(info, dict):
        return
    kind = str(info.get('rateLimitType') or 'limit')
    with LOCK:
        data = limits()
        data[kind] = {**info, 'seen': int(time.time())}
        LIMITS.parent.mkdir(parents=True, exist_ok=True)
        LIMITS.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8', newline='\n')


def _doing(name, inp):
    """Что модель делает сейчас — строка статуса чата. Из потока Claude Code, без лишних запросов к модели."""
    inp = inp if isinstance(inp, dict) else {}
    base = lambda p: Path(str(p or '')).name or str(p or '')
    if name == 'Read':
        return 'читаю ' + base(inp.get('file_path'))
    if name == 'Grep':
        return 'ищу «' + str(inp.get('pattern') or '')[:40] + '»'
    if name == 'Glob':
        return 'ищу файлы ' + str(inp.get('pattern') or '')[:40]
    if name == 'Bash':
        return 'команда: ' + ' '.join(str(inp.get('description') or 'выполняю команду').split())[:70]
    if name == 'Write':
        return 'пишу ' + base(inp.get('file_path'))
    if name in ('Edit', 'MultiEdit', 'NotebookEdit'):
        return 'правлю ' + base(inp.get('file_path') or inp.get('notebook_path'))
    if name == 'WebFetch':
        return 'открываю ' + re.sub(r'^https?://([^/]+).*', r'\1', str(inp.get('url') or ''))
    if name == 'WebSearch':
        return 'ищу в сети «' + str(inp.get('query') or '')[:40] + '»'
    if name in ('Task', 'Agent'):
        return 'поручаю помощнику: ' + str(inp.get('description') or '')[:50]
    if name == 'TodoWrite':
        return 'составляю план'
    if name == 'Skill':
        return 'беру навык ' + str(inp.get('skill') or '')
    return 'работаю: ' + str(name or '')


SUMMARY_MODEL = re.compile(r'claude-(?:opus|sonnet|haiku)-4(?:[.\-]|$)')


class Activity:
    """Only public summaries and tool labels belong in chat, never raw event payloads."""

    def __init__(self, sid, emit):
        self.sid, self.emit = sid, emit
        self.rows, self.positions = [], {}
        self.model, self.streamed = '', {}

    def stream(self, event):
        kind = event.get('type')
        if kind == 'message_start':
            self.model = str((event.get('message') or {}).get('model') or '')
            self.streamed.clear()
        if not SUMMARY_MODEL.search(self.model):
            return
        index = event.get('index')
        if kind == 'content_block_start' and (event.get('content_block') or {}).get('type') == 'thinking':
            self.streamed[index] = (object(), '')
        delta = event.get('delta') or {}
        if kind == 'content_block_delta' and index in self.streamed and delta.get('type') == 'thinking_delta':
            key, text = self.streamed[index]
            text += delta.get('thinking') or ''
            self.streamed[index] = key, text
            self.put('summary', text, key)


    def put(self, kind, text, key=None):
        if not isinstance(text, str) or not text.strip():
            return
        row = {'kind': kind, 'text': text.strip()}
        index = self.positions.get(key, len(self.rows))
        if index == len(self.rows):
            if key:
                self.positions[key] = index
            self.rows.append(row)
        elif self.rows[index] == row:
            return
        else:
            self.rows[index] = row
        self.emit('chat', {'id': self.sid, 'kind': 'activity', 'index': index, 'row': row})

    def claude(self, block, model):
        kind = block.get('type')
        if kind == 'thinking':
            # Claude 4 returns a display summary. Older models may send private text instead.
            summary = block.get('summary')
            if not summary and SUMMARY_MODEL.search(model):
                summary = block.get('thinking')
            if isinstance(summary, str) and not any(text.strip() == summary.strip() for _, text in self.streamed.values()):
                self.put('summary', summary)
        elif kind == 'thinking_summary':
            self.put('summary', block.get('text'))
        elif kind == 'tool_use':
            self.put('tool', _doing(block.get('name'), block.get('input')), block.get('id'))

    def codex(self, item):
        from workspace_app import automation
        key, kind = item.get('id'), item.get('type')
        if kind == 'reasoning':
            # exec --json ReasoningItem.text is the provider's user-facing summary.
            summary = item.get('summary') or item.get('text')
            if isinstance(summary, list):
                summary = '\n\n'.join(x['text'] for x in summary if isinstance(x, dict)
                                      and x.get('type') == 'summary_text' and isinstance(x.get('text'), str))
            self.put('summary', summary, key)
            return
        if kind == 'command_execution':
            label = 'команда · ' + automation.command_label(item.get('command'))
        elif kind == 'file_change':
            label = 'изменения · ' + ', '.join(Path(x['path']).name for x in item.get('changes', []) if x.get('path'))
        elif kind == 'web_search':
            label = 'поиск в сети · ' + str(item.get('query') or '')
        elif kind == 'todo_list':
            label = '\n'.join(('✓ ' if t.get('completed') else '○ ') + str(t.get('text') or '') for t in item.get('items', []))
        elif kind in ('mcp_tool_call', 'tool_call', 'collab_tool_call'):
            tool = item.get('tool')
            label = 'инструмент · ' + str((tool.get('name') or tool.get('type')) if isinstance(tool, dict) else tool or kind)
        elif kind in ('image_generation', 'image_generation_call'):
            label = 'создание изображения'
        else:
            return
        if item.get('status') == 'failed' or item.get('exit_code'):
            label += ' · ошибка'
        self.put('tool', label, key)


def _summary_settings(folder):
    """Enable Claude's display summaries without changing the vault's read restrictions."""
    original = private.settings_args()
    settings = {}
    if original:
        try:
            settings = json.loads(Path(original[-1]).read_text(encoding='utf-8'))
        except (ValueError, OSError):
            return original
        if not isinstance(settings, dict):
            return original
    settings['showThinkingSummaries'] = True
    path = Path(folder) / 'settings.json'
    path.write_text(json.dumps(settings), encoding='utf-8')
    return ['--settings', str(path)]


def record(sid, text, reply, emit):
    """Ход без модели: сообщение человека и ответ, который дал код (например, «нового во входящих нет»)."""
    with LOCK:
        data = _load()
        s = _find(data, sid)
        if s:
            now = int(time.time())
            s['messages'] += [{'role': 'user', 'text': text, 'at': now, 'page': ''}, {'role': 'model', 'text': reply, 'steps': [], 'at': now}]
            s['title'] = s['title'] or text
            s['at'] = now
            _save(data)
    emit('chat', {'id': sid, 'kind': 'done', 'session': get(sid)})


def send(sid, text, page, binary, emit, budget=None, model='', tool=None, extra='', deny=(), mode='auto', cwd=None,
         ask_tool=None, dirs=(), observer=None, images=()):
    """Один ход: сообщение человека → ответ модели. Зовётся в своём потоке; `emit(вид, данные)` — на страницу. Граф хода
    (`Trace`) уходит на страницу по мере работы и хранится с ответом, если модель что-то открывала. Возвращает True,
    если модель что-то записала. `extra` — что модели нужно сверх слов человека (сводка сборщиков, сломанные страницы):
    уходит ей, но в сессии не показывается. `mode` — режим прав Claude Code; `cwd` — откуда идёт сессия; `budget`
    пустой — без потолка расхода. `ask_tool` — (mcp-конфиг, имя инструмента): кто отвечает на запросы прав в режиме
    «с подтверждением». `dirs` — папки вне хранилища, которые нужны ходу (сводка сборщиков)."""
    text = str(text or '').strip()[:8000]
    if not text:
        raise Refuse('пустое сообщение')
    with LOCK:
        data = _load()
        s = _find(data, sid)
        if not s:
            raise Refuse('такой сессии нет')
        if sid in RUNS:
            raise Refuse('модель ещё отвечает — дождитесь ответа или остановите его')
        if len(RUNS) >= PARALLEL:
            raise Refuse(f'уже отвечают {len(RUNS)} разговора — дождитесь одного из них')
        RUNS[sid] = None
        first = s['turns'] == 0
        s['messages'].append({'role': 'user', 'text': text, 'at': int(time.time()), 'page': (page or {}).get('title', ''), 'images': list(images)})
        s['title'] = s['title'] or ' '.join(text.split())[:70]
        s['at'] = int(time.time())
        _save(data)
    where = ' · '.join(x for x in ((page or {}).get('title'), (page or {}).get('path'),
                                    'заметка: ' + page['note'] if (page or {}).get('note') else '') if x)
    ask = text + (f'\n\n[экран пульта: {where}]' if where else '') + (f'\n\n{extra}' if extra else '')
    perms = ['--permission-mode', mode]
    if ask_tool:
        perms += ['--mcp-config', ask_tool[0], '--permission-prompt-tool', ask_tool[1]]
    cmd = [*binary, '-p', ask, *perms,
           *(['--disallowedTools', *deny] if deny else []),
           *(['--max-budget-usd', str(budget)] if budget else []), '--output-format', 'stream-json', '--verbose', '--include-partial-messages',
           '--append-system-prompt', _system(CLI.as_posix())] + (['--session-id', sid] if first else ['--resume', sid])
    if model:
        cmd += ['--model', model]
    for d in dirs or ():                                # папки вне хранилища, которые нужны ходу (сводка сборщиков)
        cmd += ['--add-dir', str(d)]
    parts, steps, wrote, error, usage, final, started = [], [], False, '', {}, {}, time.time()
    asked, trace = {}, Trace()
    activity = Activity(sid, emit)
    settings_dir = None
    live = {'status': '', 'done': 0, 'cur': 0}         # строка статуса и счёт написанных токенов — для страницы

    def status(text):
        if text and text != live['status']:
            live['status'] = text
            emit('chat', {'id': sid, 'kind': 'status', 'text': text})
    try:
        settings_dir = tempfile.TemporaryDirectory(prefix='panel-chat-', ignore_cleanup_errors=True)
        cmd.extend(_summary_settings(settings_dir.name))
        p = RUNS[sid] = subprocess.Popen(cmd, cwd=cwd or VAULT, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                           text=True, env=dict(os.environ, LIFEOS_VAULT=str(VAULT)), encoding='utf-8')
        for line in p.stdout:
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            kind = ev.get('type')
            if kind == 'stream_event':              # ответ по мере написания
                e = ev.get('event') or {}
                activity.stream(e)
                d = e.get('delta') or {}
                if d.get('type') == 'text_delta' and d.get('text'):
                    emit('chat', {'id': sid, 'kind': 'delta', 'text': d['text']})
                t = e.get('type')
                if t == 'content_block_start':
                    b = e.get('content_block') or {}
                    status({'thinking': 'думаю', 'redacted_thinking': 'думаю', 'text': 'пишу ответ'}.get(b.get('type'))
                           or (_doing(b.get('name'), {}) if b.get('type') == 'tool_use' else ''))
                elif t == 'message_start':
                    live['done'] += live['cur']
                    live['cur'] = 0
                elif t == 'message_delta' and (e.get('usage') or {}).get('output_tokens'):
                    live['cur'] = int(e['usage']['output_tokens'])
                    emit('chat', {'id': sid, 'kind': 'tokens', 'out': live['done'] + live['cur']})
            elif kind == 'assistant':
                msg = ev.get('message') or {}
                usage = msg.get('usage') or usage    # последний запрос хода — столько сейчас в контексте
                for c in msg.get('content') or []:
                    activity.claude(c, str(msg.get('model') or ''))
                    if c.get('type') == 'text' and c.get('text', '').strip():
                        parts.append(c['text'].strip())
                        emit('chat', {'id': sid, 'kind': 'text', 'text': '\n\n'.join(parts)})
                    elif c.get('type') == 'tool_use':
                        trace.asked(c)
                        status(_doing(c.get('name'), c.get('input')))
                        if c.get('name') == 'Read':                     # узел встаёт бледным, пока заметка читается
                            emit('chat', {'id': sid, 'kind': 'graph', 'graph': trace.state()})
                        row = tool(c) if tool else None
                        if row:
                            asked[c.get('id')] = row
            elif kind == 'user':                    # результат команды: в ход идёт только то, что записалось
                status('думаю')
                for c in (ev.get('message') or {}).get('content') or []:
                    if isinstance(c, dict) and c.get('type') == 'tool_result':
                        drawn, new = trace.result(c)
                        row = asked.pop(c.get('tool_use_id'), None)
                        tid = c.get('tool_use_id')
                        if tid in activity.positions and (row or c.get('is_error')):
                            label = activity.rows[activity.positions[tid]]['text']
                            if c.get('is_error'):
                                label += ' · ошибка'
                            else:
                                label = '\n'.join(row) if isinstance(row, list) else row
                            activity.put('tool', label, tid)
                        if row and not c.get('is_error'):
                            for r in (row if isinstance(row, list) else [row]):
                                new = new or not r.startswith('читаю')
                                steps.append(r)
                                emit('chat', {'id': sid, 'kind': 'step', 'text': r})
                        if drawn:
                            emit('chat', {'id': sid, 'kind': 'graph', 'graph': trace.state()})
                        if new:
                            wrote = True
            elif kind == 'rate_limit_event':
                _limit(ev.get('rate_limit_info'))
            elif kind == 'result':
                final = ev
                if ev.get('is_error') or ev.get('subtype') not in (None, 'success'):
                    error = {'error_max_budget_usd': 'ответ остановлен: достигнут потолок расхода на одно сообщение (workspace_budget)'}.get(
                        ev.get('subtype'), f"модель остановилась: {ev.get('subtype') or ev.get('result') or 'ошибка'}"[:300])
                elif not parts and ev.get('result'):
                    parts.append(str(ev['result']).strip())
        code = p.wait()
        if code and not error and not final:
            err = p.stderr.read().strip()[-300:]
            # without the exit code an empty stderr left "…with an error:" and nothing to go on (Windows, 29.11)
            error = 'остановлено' if code < 0 or sid in STOPPED else (
                f'модель завершилась с ошибкой (код {code})' + (f': {err}' if err else ', без сообщения'))
    except OSError as e:
        error = f'модель не запустилась: {e}'
    finally:
        now = int(time.time())
        if settings_dir:
            settings_dir.cleanup()
        cache = usage.get('cache_creation') or {}
        ttl = 3600 if cache.get('ephemeral_1h_input_tokens') else 300
        window = max([v.get('contextWindow') or 0 for v in (final.get('modelUsage') or {}).values()] or [0])
        with LOCK:
            data = _load()
            s = _find(data, sid)
            if s:
                graph = trace.state()
                s['messages'].append({'role': 'model', 'text': '\n\n'.join(parts), 'steps': steps, 'activity': activity.rows, 'at': now, **({'error': error} if error else {}),
                                      **({'graph': graph} if graph['read'] or graph['wrote'] else {})})
                s['turns'] += 1
                s['at'] = now
                if usage:
                    s['context'] = sum(int(usage.get(k) or 0) for k in ('input_tokens', 'cache_read_input_tokens', 'cache_creation_input_tokens', 'output_tokens'))
                    s['out'] += int(usage.get('output_tokens') or 0)
                    s['warm_until'], s['ttl'] = now + ttl, ttl
                s['window'] = window or s.get('window') or WINDOW
                total = float(final.get('total_cost_usd') or 0)     # Claude отдаёт расход сессии целиком, а не хода
                s['cost'] = round(total if total >= s['cost'] else s['cost'] + total, 4)
                _save(data)
        RUNS.pop(sid, None)
        STOPPED.discard(sid)
        if observer:
            observer({'started': started, 'actions': trace.actions, 'error': error, 'wrote': wrote,
                      'usage': final.get('usage') or {}})            # итог хода, а не последний запрос
        emit('chat', {'id': sid, 'kind': 'done', 'session': get(sid)})
    return wrote


def send_codex(sid, text, page, binary, emit, cwd=None, extra='', model='', confirm=False, observer=None, images=()):
    """Один ход локального Codex CLI. Его thread id сохраняется рядом с разговором пульта и передаётся `exec resume`.

    Codex CLI пока не даёт этому простому мосту тот же протокол подтверждений, что Claude MCP, поэтому режим
    подтверждений честно отказывается до перехода на app-server (у него есть запросы approval).
    """
    text = str(text or '').strip()[:8000]
    if not text:
        raise Refuse('пустое сообщение')
    if confirm:
        raise Refuse('у Codex подтверждения появятся с app-server; пока выберите «Авто» или Claude Code')
    with LOCK:
        data = _load()
        s = _find(data, sid)
        if not s:
            raise Refuse('такого разговора нет')
        if sid in RUNS:
            raise Refuse('модель ещё отвечает — дождитесь ответа или остановите его')
        if len(RUNS) >= PARALLEL:
            raise Refuse(f'уже отвечают {len(RUNS)} разговора — дождитесь одного из них')
        RUNS[sid] = None
        s['messages'].append({'role': 'user', 'text': text, 'at': int(time.time()), 'page': (page or {}).get('title', ''), 'images': list(images)})
        s['title'] = s['title'] or ' '.join(text.split())[:70]
        s['at'] = int(time.time())
        _save(data)
    where = ' · '.join(x for x in ((page or {}).get('title'), (page or {}).get('path'),
                                    'заметка: ' + page['note'] if (page or {}).get('note') else '') if x)
    ask = text + (f'\n\n[экран пульта: {where}]' if where else '') + (f'\n\n{extra}' if extra else '')
    ask += '\n\n[Инструкции оболочки]\n' + _system('lifeos')
    activity = Activity(sid, emit)
    thread, parts, error, usage, actions, started, wrote = '', [], '', {}, [], time.time(), False
    try:
        with LOCK:                                   # get() отдаёт brief() без треда: каждый ход начинал новый (до 24.11)
            existing = (_find(_load(), sid) or {}).get('codex_thread')
        # у `resume` нет -s: песочница закрепляется настройкой, а не берётся из ~/.codex/config.toml
        cmd = ([*binary, 'exec', 'resume', existing, '-c', 'sandbox_mode="workspace-write"', '--json', '--skip-git-repo-check'] if existing else
               [*binary, '-s', 'workspace-write', 'exec', '--json', '--skip-git-repo-check'])
        if model:
            cmd += ['--model', model]
        cmd += ['-c', 'model_reasoning_summary="detailed"']
        for image in images:
            cmd += ['--image', image]
        cmd += ['--', ask]
        # stdin закрыт: без терминала Codex дочитывает stdin в задание и ждёт его конца
        p = RUNS[sid] = subprocess.Popen(cmd, cwd=cwd or VAULT, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                         stderr=subprocess.PIPE, text=True, env=dict(os.environ, LIFEOS_VAULT=str(VAULT)), encoding='utf-8')
        for line in p.stdout:
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            if ev.get('type') == 'thread.started':
                thread = str(ev.get('thread_id') or '')
            elif ev.get('type') in ('item.started', 'item.updated', 'item.completed'):
                item = ev.get('item') or {}
                activity.codex(item)
                if ev['type'] != 'item.completed':
                    continue
                from workspace_app import automation
                actions.append(automation.action(item.get('type'), item))
                if automation.writes(actions[-1]) and item.get('status') != 'failed':
                    wrote = True                           # file_change или команда с `>`/`>>`/`tee` в файл
                if item.get('type') == 'agent_message' and str(item.get('text') or '').strip():
                    parts.append(str(item['text']).strip())
                    emit('chat', {'id': sid, 'kind': 'text', 'text': '\n\n'.join(parts)})
            elif ev.get('type') == 'turn.completed':
                usage = ev.get('usage') or {}
                emit('chat', {'id': sid, 'kind': 'tokens', 'out': int(usage.get('output_tokens') or 0)})
        code = p.wait()
        if code:
            error = 'остановлено' if code < 0 or sid in STOPPED else 'Codex завершился с ошибкой: ' + p.stderr.read().strip()[-300:]
    except OSError as e:
        error = f'Codex не запустился: {e}'
    finally:
        now = int(time.time())
        with LOCK:
            data = _load()
            s = _find(data, sid)
            if s:
                s['messages'].append({'role': 'model', 'text': '\n\n'.join(parts), 'steps': [], 'activity': activity.rows, 'at': now, **({'error': error} if error else {})})
                s['turns'] += 1
                s['at'] = now
                s['codex_thread'] = thread or s.get('codex_thread', '')
                if usage:                                  # input_tokens Codex уже включают cached_input_tokens
                    s['context'] = int(usage.get('input_tokens') or 0) + int(usage.get('output_tokens') or 0)
                    s['out'] += int(usage.get('output_tokens') or 0)
                _save(data)
        RUNS.pop(sid, None)
        STOPPED.discard(sid)
        if observer:
            observer({'started': started, 'actions': actions, 'error': error, 'wrote': wrote, 'usage': usage})
        emit('chat', {'id': sid, 'kind': 'done', 'session': get(sid)})
    return wrote
