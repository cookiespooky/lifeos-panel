"""Локальная телеметрия повторяемых ходов модели — без текста переписки и путей заметок.

Одна строка JSONL на завершившийся ход. Это не журнал аудита: он нужен только, чтобы
увидеть безопасные кандидаты на автоматизацию и сравнить расход провайдеров. Содержимое
сообщений, ответов, команд, имена файлов и аргументы команд сюда намеренно не попадают:
у команды остаётся только имя известной программы и, у программ с подкомандами, глагол.

Отчёт (`report`) ищет два вида повторов:
- `candidates` — ходы целиком с одинаковой последовательностью действий;
- `patterns` — цепочки из 2–4 действий, которые встречаются в разных ходах. Ход целиком
  повторяется редко, а «прочитать → lifeos note → проверить» внутри разных ходов — часто.
"""
import hashlib
import json
import re
import shlex
import time
from collections import Counter, defaultdict
from pathlib import Path

STORE = Path('automation-events.jsonl')       # оболочка назначает каталог состояния
KEEP = 5000
# Программы, чьё имя безопасно писать. Всё прочее — `shell`.
SAFE_COMMANDS = {'git', 'lifeos', 'check', 'node', 'npm', 'pytest', 'python', 'python3', 'rg', 'grep', 'find', 'ls',
                 'cat', 'sed', 'head', 'tail', 'wc', 'jq', 'curl', 'codex', 'claude', 'mkdir', 'mv', 'cp', 'rm', 'touch'}
# У этих программ первое слово — подкоманда, а не данные (у `rg x`, `cat x` первое слово — шаблон или файл).
VERBS = {'git': 1, 'lifeos': 2, 'npm': 1, 'codex': 1, 'claude': 1}
WRAPPERS = {'env', 'command', 'time', 'sudo', 'nohup', 'caffeinate'}
SKIP = {'cd', 'echo', 'true', 'set', 'export', 'printf', 'pwd', 'sleep'}
SHELLS = {'sh', 'bash', 'zsh'}
WORD = re.compile(r'[a-z][a-z0-9-]{0,24}$')
READS = {'read', 'grep', 'glob', 'command:rg', 'command:grep', 'command:find', 'command:ls', 'command:cat',
         'command:sed', 'command:head', 'command:tail', 'command:wc', 'shell'}
# События Codex `exec --json`, которые не действие: рассуждение, план, ответ.
CODEX_QUIET = {'reasoning', 'todo_list', 'agent_message'}


def _unwrap(command):
    """`/bin/bash -lc 'ls && wc a.md'` → `ls && wc a.md`: так Codex присылает каждую команду."""
    try:
        bits = shlex.split(command)
    except ValueError:
        return command
    if len(bits) >= 3 and Path(bits[0]).name in SHELLS and bits[1].startswith('-') and 'c' in bits[1]:
        return bits[2]
    return command


def _segment(seg):
    try:
        bits = shlex.split(seg)
    except ValueError:
        bits = seg.split()
    while bits and (bits[0] in WRAPPERS or re.match(r'^[A-Z_][A-Z0-9_]*=', bits[0])):   # env, VAR=… перед программой
        bits.pop(0)
    if not bits:
        return ''
    name = Path(bits[0]).name
    if name in SKIP:
        return ''
    if name not in SAFE_COMMANDS:
        return 'shell'
    verbs = []
    for x in bits[1:]:
        if len(verbs) >= VERBS.get(name, 0) or x.startswith('-') or not WORD.match(x):
            break
        verbs.append(x)
    return ' '.join([f'command:{name}', *verbs])


# `> файл`, `>> файл`, `tee файл`: запись командой оболочки. Не запись: `2>`, `>&2`, `> /dev/null`.
REDIRECT = re.compile(r'(?:^|[^0-9&>])>>?\s*(?!&|/dev/null)[^\s&|;]|\btee\s+(?:-a\s+)?[^\s-]')


def command_label(command):
    """Безопасная форма команды: известные программы сцепки и их подкомандные глаголы, без аргументов.
    Если команда пишет в файл перенаправлением, в конце — `write`: Codex часто дописывает файлы так, а не правкой."""
    text = _unwrap(str(command or ''))
    labels = []
    for seg in re.split(r'&&|\|\||[;|\n]', text):
        label = _segment(seg.strip())
        if label and (not labels or labels[-1] != label):
            labels.append(label)
    out = ' && '.join(labels[:3]) or 'shell'
    return out + ' && write' if REDIRECT.search(text) else out


def writes(label):
    """Действие что-то записало: правка файла или команда с перенаправлением в файл."""
    return label == 'write' or str(label).endswith(' && write')


def action(name, payload=None):
    """Нормализованное действие: достаточно для повторов, недостаточно для восстановления данных.
    Пустая строка — не действие (рассуждение Codex, его план, текст ответа)."""
    name = str(name or '').lower()
    payload = payload if isinstance(payload, dict) else {}
    if name in CODEX_QUIET:
        return ''
    if name in {'bash', 'command_execution', 'command'}:
        return command_label(payload.get('command') or payload.get('input') or '')
    if name in {'write', 'edit', 'multiedit', 'notebookedit', 'file_change'}:
        return 'write'
    if name in {'read', 'grep', 'glob', 'webfetch', 'websearch', 'task', 'agent', 'todowrite', 'skill'}:
        return name
    if name == 'web_search':
        return 'websearch'
    if name == 'mcp_tool_call':
        return 'mcp:' + re.sub(r'[^a-z0-9_-]+', '-', str(payload.get('tool') or '').lower())[:40]
    return 'tool:' + re.sub(r'[^a-z0-9_-]+', '-', name)[:40] if name else 'tool'


def tokens(provider, usage):
    """Расход хода в общих единицах: весь вход (с кэшем), из него кэш, выход. У Codex вход уже включает кэш."""
    u = usage if isinstance(usage, dict) else {}
    n = lambda k: int(u.get(k) or 0)
    if provider == 'codex':
        return {'in': n('input_tokens'), 'cached': n('cached_input_tokens'), 'out': n('output_tokens')}
    return {'in': n('input_tokens') + n('cache_read_input_tokens') + n('cache_creation_input_tokens'),
            'cached': n('cache_read_input_tokens'), 'out': n('output_tokens')}


def record(provider, sid, started, actions, error='', wrote=False, usage=None):
    """Добавить один завершённый ход. Ошибка — только категория, без вывода программы."""
    now = time.time()
    actions = [str(x)[:80] for x in actions if x][:120]
    outcome = 'ok' if not error else ('stopped' if 'останов' in str(error).lower() else 'error')
    basis = {'provider': provider, 'actions': actions, 'wrote': bool(wrote)}
    row = {
        'at': int(now), 'provider': str(provider or ''), 'sid': str(sid or '')[:64],
        'duration_s': min(86400, max(0, round(now - float(started or now), 1))),
        'outcome': outcome, 'wrote': bool(wrote), 'actions': actions,
        'signature': hashlib.sha256(json.dumps(basis, sort_keys=True).encode()).hexdigest()[:16],
    }
    if usage:
        row['tokens'] = tokens(provider, usage)
    try:
        STORE.parent.mkdir(parents=True, exist_ok=True)
        with STORE.open('a', encoding='utf-8') as f:
            f.write(json.dumps(row, ensure_ascii=False, separators=(',', ':')) + '\n')
        _trim()
    except OSError:
        pass                                           # наблюдение не мешает работе чата


def _trim():
    try:
        rows = STORE.read_text(encoding='utf-8').splitlines()
        if len(rows) > KEEP:
            STORE.write_text('\n'.join(rows[-KEEP:]) + '\n', encoding='utf-8', newline='\n')
    except OSError:
        pass


def _rows():
    try:
        raw = STORE.read_text(encoding='utf-8').splitlines()
    except OSError:
        return []
    out = []
    for line in raw[-KEEP:]:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict) and row.get('signature'):
            out.append(row)
    return out


def _collapse(actions):
    """Подряд идущие одинаковые действия — одно: три чтения подряд и пять подряд — один шаг."""
    out = []
    for a in actions:
        if not out or out[-1] != a:
            out.append(a)
    return out


def patterns(rows, min_turns=3, sizes=(2, 3, 4), limit=20):
    """Цепочки действий, повторённые в разных ходах. Одни чтения — не кандидат: их нечего писать кодом.
    Короткая цепочка, которая всегда встречается внутри более длинной с тем же числом ходов, — не показывается."""
    seen = defaultdict(set)
    for i, row in enumerate(rows):
        seq = _collapse(row.get('actions') or [])
        for n in sizes:
            for j in range(len(seq) - n + 1):
                gram = tuple(seq[j:j + n])
                if not all(a in READS for a in gram):
                    seen[gram].add(i)
    found = {g: t for g, t in seen.items() if len(t) >= min_turns}

    def inside(short, long):
        return len(long) > len(short) and any(long[k:k + len(short)] == short for k in range(len(long) - len(short) + 1))
    keep = [g for g, t in found.items() if not any(inside(g, h) and found[h] == t for h in found)]
    result = []
    for g in keep:
        turns = [rows[i] for i in found[g]]
        result.append({'actions': list(g), 'turns': len(turns),
                       'providers': dict(Counter(r.get('provider') or '' for r in turns)),
                       'ok': sum(r.get('outcome') == 'ok' for r in turns),
                       'last': max(int(r.get('at') or 0) for r in turns)})
    result.sort(key=lambda x: (-x['turns'], -len(x['actions']), -x['last']))
    return result[:limit]


def providers(rows):
    """Сводка по провайдерам: ходы, ошибки, действия и токены на ход — для сравнения расхода."""
    by = defaultdict(list)
    for r in rows:
        by[r.get('provider') or ''].append(r)
    out = {}
    for name, rs in by.items():
        counted = [r['tokens'] for r in rs if isinstance(r.get('tokens'), dict)]
        avg = lambda k: round(sum(int(t.get(k) or 0) for t in counted) / len(counted)) if counted else None
        out[name] = {'turns': len(rs), 'ok': sum(r.get('outcome') == 'ok' for r in rs),
                     'actions_per_turn': round(sum(len(r.get('actions') or []) for r in rs) / len(rs), 1),
                     'with_tokens': len(counted), 'in_per_turn': avg('in'), 'cached_per_turn': avg('cached'),
                     'out_per_turn': avg('out')}
    return out


def report(min_count=3):
    """Группы одинаковых действий; кандидат лишь подсказка, ничего не запускает и не меняет."""
    rows = _rows()
    groups = defaultdict(list)
    for row in rows:
        groups[row['signature']].append(row)
    candidates = []
    for signature, rs in groups.items():
        if len(rs) < min_count or not (rs[-1].get('actions') or []):
            continue                                     # пустой ход (остановлен до первого действия) — не повтор
        ok = sum(r.get('outcome') == 'ok' for r in rs)
        sample = rs[-1]
        candidates.append({'signature': signature, 'count': len(rs), 'ok': ok, 'errors': len(rs) - ok,
                           'last': max(int(r.get('at') or 0) for r in rs), 'provider': sample.get('provider'),
                           'actions': sample.get('actions') or [], 'wrote': bool(sample.get('wrote'))})
    candidates.sort(key=lambda x: (-x['count'], -x['ok'], -x['last']))
    return {'total': len(rows), 'min_count': min_count, 'candidates': candidates,
            'patterns': patterns(rows, min_count), 'providers': providers(rows)}
