#!/usr/bin/env python3
"""Разбор хода Claude по хранилищу: что модель решила прочитать, что прочла, что нашла поиском, куда ведут ссылки.

Им пользуется чат оболочки (граф «прочитано · записано»).
Страница `lifeos walk` — испытательный стенд 14.10 — в архиве с 04.11 (тег pre-panel-archive); граф хода переезжает
в чат оболочки. Модель здесь только читает: Read, Grep, Glob, без Bash и без записи.
"""

import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

from core import STATE, VAULT, agentbin  # noqa: E402

SETTINGS = STATE / 'chat-settings.json'
TIMEOUT = 15 * 60
# Пустая папка вне хранилища: оттуда Claude Code не подхватывает ни CLAUDE.md, ни память — подписи вопроса они не нужны,
# а это ~29 тыс. токенов на входе против ~7,5 тыс. (замер 14.10)
BARE = Path.home() / '.cache' / 'lifeos' / 'empty'
TOOLS = ['Read', 'Grep', 'Glob']
# Только задача. Просьба пояснять шаги («что ищешь и зачем») задевала фильтр reasoning_extraction: Sonnet и Opus 5.5
# останавливали примерно один запуск из шести, а повтор Claude Code шёл мимо кеша (замер 14.10). Текст справа —
# блоки размышлений модели и то, что она пишет сама.
PROMPT = 'Отвечай на вопрос по заметкам хранилища. Заметки не изменяй.'
LINK = re.compile(r'\[\[([^\]|#^]+)')
GIST = ('Назови предмет вопроса: одно-три слова — главную сущность, о которой спрашивают, без действия и подробностей. '
        'Только сам предмет, без кавычек и точки.\n\n'
        'Пример: «Когда последний раз писал Пример контакта?» → Пример контакта\n\nВопрос: ')


def claude_bin():
    """Claude Code as a command prefix, or None: $CLAUDE_BIN, PATH, the usual folders, the VS Code extension (agentbin)."""
    return agentbin.claude()


def gist(question):
    """Подпись узла вопроса — предмет вопроса маленькой моделью, без инструментов. Не вышло — пусто: страница
    подпишет узел словом «вопрос»."""
    binary = claude_bin()
    if not binary:
        return ''
    try:
        BARE.mkdir(parents=True, exist_ok=True)
        r = subprocess.run([*binary, '-p', '--model', 'haiku', '--tools', '', '--strict-mcp-config',
                            '--no-session-persistence'], input=GIST + question[:2000], cwd=BARE,
                           capture_output=True, text=True, encoding='utf-8', timeout=60)
        return (r.stdout.strip().splitlines() or [''])[0].strip(' .«»"*')[:40]
    except (OSError, subprocess.SubprocessError):
        return ''


def note_name(p):
    """Короткое имя узла: имя файла без .md."""
    return Path(p).stem if p.endswith('.md') else Path(p).name


def links_of(p):
    """Имена заметок, на которые ссылается прочитанная, — в нижнем регистре, без папок."""
    try:
        f = Path(p)
        if f.suffix != '.md' or f.stat().st_size > 400_000:
            return []
        text = f.read_text(encoding='utf-8', errors='replace')
    except OSError:
        return []
    return sorted({note_name(m.strip()).lower() for m in LINK.findall(text) if m.strip()})


def rel(p):
    try:
        return Path(p).resolve().relative_to(VAULT.resolve()).as_posix()     # /tmp и /private/tmp — одна папка
    except (ValueError, OSError):
        return p


class Walk:
    """Поток stream-json от Claude → события страницы. Без процесса и сети: walk_check.py кормит его записью."""

    def __init__(self, links=links_of):
        self.links = links
        self.msg = 0             # номер сообщения модели: index блока считается заново в каждом
        self.blocks = {}         # (msg, index) → {'b': номер на странице, 'kind', 'json'}
        self.count = 0
        self.tools = {}          # tool_use_id → {'tool', 'path'?}
        self.text = []           # текст ответа по блокам — для итога
        self.reads = []          # (путь от корня хранилища, прочитан ли, ссылки) — по порядку
        self.found = []          # пути, которые поиск нашёл (прочитаны они или нет)

    def feed(self, ev):
        out = []
        kind = ev.get('type')
        if kind == 'stream_event':
            e = ev.get('event') or {}
            t = e.get('type')
            if t == 'message_start':
                self.msg += 1
            elif t == 'content_block_start':
                cb = e.get('content_block') or {}
                blk = {'b': self.count, 'kind': cb.get('type'), 'json': '', 'id': cb.get('id'), 'name': cb.get('name')}
                self.count += 1
                self.blocks[(self.msg, e.get('index'))] = blk
                if blk['kind'] in ('text', 'thinking'):
                    out.append({'k': blk['kind'] + '_start', 'b': blk['b']})
                    if blk['kind'] == 'text':
                        self.text.append('')
            elif t == 'content_block_delta':
                blk = self.blocks.get((self.msg, e.get('index')))
                d = e.get('delta') or {}
                if not blk:
                    pass
                elif d.get('type') == 'text_delta' and d.get('text'):
                    self.text[-1] += d['text']
                    out.append({'k': 'text', 'b': blk['b'], 's': d['text']})
                elif d.get('type') == 'thinking_delta' and d.get('thinking'):
                    out.append({'k': 'thinking', 'b': blk['b'], 's': d['thinking']})
                elif d.get('type') == 'input_json_delta':
                    blk['json'] += d.get('partial_json') or ''
            elif t == 'content_block_stop':
                blk = self.blocks.get((self.msg, e.get('index')))
                if blk and blk['kind'] in ('text', 'thinking'):
                    out.append({'k': 'end', 'b': blk['b']})
                elif blk and blk['kind'] == 'tool_use':
                    out += self._decided(blk)
        elif kind == 'user':
            for c in (ev.get('message') or {}).get('content') or []:
                if isinstance(c, dict) and c.get('type') == 'tool_result':
                    out += self._done(c)
        elif kind == 'result':
            err = ''
            if ev.get('is_error') or ev.get('subtype') not in (None, 'success'):
                err = {'error_max_budget_usd': 'остановлено: достигнут потолок расхода (--budget)'}.get(
                    ev.get('subtype'), str(ev.get('result') or ev.get('subtype') or 'ошибка')[:300])
            u = ev.get('usage') or {}
            out.append({'k': 'done', 'cost': round(float(ev.get('total_cost_usd') or 0), 4),
                        'ms': ev.get('duration_ms'), 'turns': ev.get('num_turns'), 'error': err,
                        'cache_read': u.get('cache_read_input_tokens') or 0, 'cache_write': u.get('cache_creation_input_tokens') or 0,
                        'fresh': u.get('input_tokens') or 0,
                        'report': '\n\n'.join(x.strip() for x in self.text if x.strip())})
        return out

    def _decided(self, blk):
        """Модель решила вызвать инструмент — вход уже известен, результата ещё нет."""
        try:
            inp = json.loads(blk['json'] or '{}')
        except ValueError:
            inp = {}
        if blk['name'] == 'Read' and inp.get('file_path'):
            p = inp['file_path']
            self.tools[blk['id']] = {'tool': 'Read', 'path': p}
            return [{'k': 'plan', 'id': blk['id'], 'path': rel(p), 'name': note_name(p)}]
        if blk['name'] in ('Grep', 'Glob'):
            self.tools[blk['id']] = {'tool': blk['name']}
            what = inp.get('pattern') or ''
            return [{'k': 'search', 'id': blk['id'], 'tool': blk['name'], 'what': what[:120]}]
        return []

    def _done(self, c):
        t = self.tools.pop(c.get('tool_use_id'), None)
        if not t:
            return []
        ok = not c.get('is_error')
        if t['tool'] == 'Read':
            links = self.links(t['path']) if ok else []
            self.reads.append((rel(t['path']), ok, links))
            return [{'k': 'read', 'id': c['tool_use_id'], 'ok': ok, 'links': links}]
        body = c.get('content')
        if isinstance(body, list):
            body = '\n'.join(x.get('text', '') for x in body if isinstance(x, dict))
        lines = [x for x in str(body or '').splitlines() if x.strip()]
        files = []
        for x in lines if ok else []:   # Grep отдаёт пути или «путь:строка:текст», Glob — пути
            m = re.match(r'^(.+?\.(?:md|canvas|ya?ml|json|txt|csv))(?::|$)', x.strip())
            if m and m.group(1) not in files:
                files.append(rel(m.group(1)) if os.path.isabs(m.group(1)) else m.group(1))
        self.found += [f for f in files if f not in self.found]
        return [{'k': 'found', 'id': c['tool_use_id'], 'ok': ok, 'n': len(lines) if ok else 0, 'files': files[:50]}]


def vault_rules():
    """Правила хранилища для запуска из пустой папки: там Claude Code сам их не подхватит."""
    try:
        rules = (VAULT / 'CLAUDE.md').read_text(encoding='utf-8')
    except OSError:
        rules = ''
    return f'Хранилище — {VAULT}; пути в его правилах ниже — от этой папки.\n\n{rules}'


def memory():
    """Оглавление памяти Claude Code для этого хранилища — то, что он сам подложил бы, запущенный из его папки."""
    f = Path.home() / '.claude' / 'projects' / str(VAULT).replace('/', '-') / 'memory' / 'MEMORY.md'
    try:
        return f.read_text(encoding='utf-8')
    except OSError:
        return ''


def context():
    """Контекст сильной модели системным промптом: правила хранилища и оглавление памяти. Из пустой папки он
    кешируется отдельно от вопроса — новый вопрос не пишет его заново (опыт 14.10)."""
    mem = memory()
    return vault_rules() + (f'\n\n# Память о владельце (оглавление)\n\n{mem}' if mem else '')


def command(model, budget, append, bare=False, session=None, resume=False, fork=False, settings=None):
    """Команда claude только на чтение. bare — из пустой папки: без CLAUDE.md корня и памяти, хранилище через --add-dir.
    session — продолжать одну сессию: первый вызов с resume=False, следующие с resume=True. fork — начать новую
    сессию с копии session (вступление один раз, каждый вопрос — ответвление от него, история не копится)."""
    binary = claude_bin()
    if not binary:
        raise OSError('не найден claude: задайте CLAUDE_BIN')
    cmd = [*binary, '-p', '--output-format', 'stream-json', '--verbose', '--include-partial-messages',
           '--strict-mcp-config', '--permission-mode', 'dontAsk',
           '--tools', ','.join(TOOLS), '--allowedTools', *TOOLS,
           '--max-budget-usd', str(budget), '--append-system-prompt', append]
    if session and fork:
        cmd += ['--resume', session, '--fork-session']
    elif session:
        cmd += ['--resume', session] if resume else ['--session-id', session]
    else:
        cmd += ['--no-session-persistence']
    if bare:
        cmd += ['--add-dir', str(VAULT)]
    if settings or SETTINGS.exists():   # settings — свой файл запретов вместо чатового (опыт закрывает свои папки)
        cmd += ['--settings', str(settings or SETTINGS)]
    if model:
        cmd += ['--model', model]
    return cmd


def stream(cmd, prompt, put, bare=False, procs=None):
    """Запускает модель, события страницы отдаёт в put; возвращает разбор (Walk) и итог."""
    if bare:
        BARE.mkdir(parents=True, exist_ok=True)
    proc = subprocess.Popen(cmd, cwd=BARE if bare else VAULT, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, encoding='utf-8')
    if procs is not None:
        procs.append(proc)
    timer = threading.Timer(TIMEOUT, proc.kill)
    timer.start()
    proc.stdin.write(prompt)
    proc.stdin.close()
    walk, done = Walk(), None
    try:
        for line in proc.stdout:
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            for e in walk.feed(ev):
                if e['k'] == 'done':
                    done = e
                else:
                    put(e)
        code = proc.wait()
    finally:
        timer.cancel()
    if not done:
        err = 'остановлено' if code < 0 else (proc.stderr.read().strip()[-300:] or f'код {code}')
        done = {'k': 'done', 'error': err, 'report': '\n\n'.join(walk.text)}
    return walk, done


# Сбор и оценка (опыт 14.10, life/projects/life-os/walk-experiment/): простая модель собирает выписки, сильная
# оценивает их и при нужде сама открывает несобранное — край графа.
COLLECT = ('Собери из заметок хранилища всё, что нужно для ответа на вопрос; сам на вопрос не отвечай. Итог — выписки: '
           'для каждой полезной заметки строка «### путь от корня хранилища», под ней дословно нужные места с номерами '
           'строк. Заметки не изменяй.')
REVIEW = ('Вопрос: {q}\n\nПомощник уже прошёл по хранилищу и собрал выписки — они ниже. Оцени, хватает ли их для ответа. '
          'Если не хватает — открой недостающее сам: ниже есть список того, что помощник видел, но не открыл (заметки, '
          'на которые ссылаются прочитанные, и находки поиска); искать можно и дальше. Собранные заметки перечитывай, '
          'только если выписки мало. Затем ответь на вопрос. В ответе не упоминай помощника, выписки и то, что ты '
          'открывал или нет, — только сам ответ.\n\nПрочитано помощником:\n{read}\n\nВыписки помощника:\n\n'
          '{notes}\n\nВидел, но не открыл:\n{edge}\n')


# Вступление (опыт 3, 14.10): модель один раз знакомится с хранилищем, вопросы ответвляются от этой сессии.
INIT = ('Познакомься с хранилищем, чтобы потом отвечать на вопросы по нему: прочитай правила и описания проектов, '
        'оглавления, посмотри, какие есть папки. Заметки не изменяй. В конце напиши короткую сводку: где что лежит '
        'и где искать ответы на разные вопросы.')


def note_index():
    """Имя заметки в нижнем регистре → путь от корня хранилища: по нему ссылка становится файлом."""
    out = {}
    for p in sorted(VAULT.rglob('*.md')):
        r = p.relative_to(VAULT)
        if any(x.startswith('.') for x in r.parts) or r.parts[0] in ('archive',):
            continue
        out.setdefault(p.stem.lower(), str(r))
    return out


def edge(walk, index=None):
    """Край графа: заметки, на которые ссылаются прочитанные, и находки поиска — из тех, что никто не открыл."""
    index = note_index() if index is None else index
    read = {p for p, ok, _ in walk.reads if ok}
    out = []
    for _, ok, links in walk.reads:
        for name in links if ok else []:
            p = index.get(name)
            if p and p not in read and p not in out:
                out.append(p)
    out += [f for f in walk.found if f not in read and f not in out]
    return out
