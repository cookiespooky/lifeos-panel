"""Проверка телеметрии повторов: метки команд без данных, события Codex и Claude, токены, отчёт.
Только выдуманные ходы во временном файле. Запуск: python3 lifeos/shell/workspace_app/automation_check.py"""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from workspace_app import automation as a  # noqa: E402

fails = []


def eq(got, want, what):
    if got != want:
        fails.append(f'{what}: {got!r} ≠ {want!r}')


# команды: Codex оборачивает в bash -lc; сцепки размечаются по частям; cd/echo не действие
eq(a.command_label("/bin/bash -lc 'ls && wc -l a.md && cat a.md | head -1'"),
   'command:ls && command:wc && command:cat', 'Codex: bash -lc и сцепка (до трёх меток)')
eq(a.command_label("/bin/zsh -lc 'cd ~/life && lifeos note task add \"Купить\"'"), 'command:lifeos note task', 'zsh -lc, cd пропущен')
eq(a.command_label('git -C x commit -m "secret"'), 'command:git', 'у git глагол — первое слово, -C не глагол')
eq(a.command_label('git status --short'), 'command:git status', 'git status')
eq(a.command_label('/tmp/example/code/lifeos/bin/check model'), 'command:check', 'bin/check по абсолютному пути')
eq(a.command_label('env LIFEOS_CONF=~/.config/x lifeos path'), 'command:lifeos path', 'env и VAR=… перед программой')
eq(a.command_label('LIFEOS_VAULT=/v lifeos digest tg --compact'), 'command:lifeos digest tg', 'VAR=… без env')
eq(a.command_label('mysecrettool --token abc'), 'shell', 'незнакомая программа — shell')
eq(a.command_label(''), 'shell', 'пустая команда')
eq(a.command_label("bash -lc 'unterminated"), 'shell', 'сломанные кавычки не роняют разбор')

# запись командой оболочки: Codex дописывает файлы перенаправлением (живой прогон 24.11)
eq(a.command_label("/bin/bash -lc \"printf 'gamma\\n' >> b.md\""), 'shell && write', '>> в файл — запись')
eq(a.command_label("bash -lc 'git status > out.txt'"), 'command:git status && write', '> в файл — запись')
eq(a.command_label('lifeos digest tg | tee digest.md'), 'command:lifeos digest tg && shell && write', 'tee — запись')
for cmd in ('rg x 2>/dev/null', 'ls > /dev/null', 'git log 2>&1 | head', 'echo x >&2', 'test 1 -gt 0'):
    if a.writes(a.command_label(cmd)):
        fails.append(f'не запись принята за запись: {cmd}')
eq(a.writes('write'), True, 'write — запись')
eq(a.writes('command:git status'), False, 'чтение — не запись')

# приватность: у программ без подкоманд первое слово — данные, его нет в метке
for cmd, word in [('rg Sergey knowledge/', 'Sergey'), ('cat notes/diary.md', 'diary'), ('ls clients', 'clients'),
                  ('sed -n 1,40p tasks/secret.md', 'secret'), ('lifeos note idea find Vasily', 'Vasily')]:
    label = a.command_label(cmd)
    if word.lower() in label.lower():
        fails.append(f'аргумент «{word}» попал в метку: {label}')

# действия: Claude и Codex
eq(a.action('Bash', {'command': 'git log'}), 'command:git log', 'Claude Bash')
eq(a.action('Edit', {'file_path': '/x/secret.md'}), 'write', 'Claude Edit — без пути')
eq(a.action('file_change', {'changes': [{'path': '/x/secret.md'}]}), 'write', 'Codex file_change')
eq(a.action('command_execution', {'command': "/bin/bash -lc 'lifeos digest tg'"}), 'command:lifeos digest tg', 'Codex команда')
eq(a.action('reasoning', {'text': 'considering the next step'}), '', 'рассуждение Codex — не действие')
eq(a.action('agent_message', {'text': 'x'}), '', 'ответ Codex — не действие')
eq(a.action('mcp_tool_call', {'server': 's', 'tool': 'Search Docs'}), 'mcp:search-docs', 'Codex MCP')
eq(a.action('mcp__claude_ai__read', {}), 'tool:mcp__claude_ai__read', 'Claude MCP')

# токены в общих единицах
eq(a.tokens('codex', {'input_tokens': 42392, 'cached_input_tokens': 37120, 'output_tokens': 264}),
   {'in': 42392, 'cached': 37120, 'out': 264}, 'Codex: вход уже с кэшем')
eq(a.tokens('claude', {'input_tokens': 10, 'cache_read_input_tokens': 900, 'cache_creation_input_tokens': 90, 'output_tokens': 5}),
   {'in': 1000, 'cached': 900, 'out': 5}, 'Claude: вход = свежий + чтение кэша + запись кэша')

# журнал и отчёт
with tempfile.TemporaryDirectory() as d:
    a.STORE = Path(d) / 'sub' / 'automation-events.jsonl'
    eq(a.report()['total'], 0, 'пустой журнал')
    route = ['read', 'command:lifeos note task', 'write', 'command:check']
    for i in range(3):                                  # одна и та же цепочка внутри разных ходов
        a.record('codex', f's{i}', 0, ['read'] * (i + 1) + route + [f'tool:x{i}'], wrote=True,
                 usage={'input_tokens': 1000, 'cached_input_tokens': 800, 'output_tokens': 10})
    for _ in range(3):                                  # ход целиком одинаковый
        a.record('claude', 'c', 0, ['read', 'grep', 'read'], usage={'input_tokens': 1, 'cache_read_input_tokens': 99, 'output_tokens': 2})
    for _ in range(3):
        a.record('codex', 'stop', 0, [], error='остановлено')
    rows = [json.loads(x) for x in a.STORE.read_text(encoding='utf-8').splitlines()]
    eq(len(rows), 9, 'девять строк')
    eq(rows[0]['tokens'], {'in': 1000, 'cached': 800, 'out': 10}, 'токены в строке')
    eq(rows[-1]['outcome'], 'stopped', 'остановка — своя категория')
    r = a.report()
    eq([c['count'] for c in r['candidates']], [3], 'кандидат — только непустой повторённый ход')
    eq(r['candidates'][0]['actions'], ['read', 'grep', 'read'], 'кандидат — ход Claude')
    eq(r['patterns'][0]['actions'], route, 'длинная цепочка найдена, хоть ходы целиком разные')
    eq(r['patterns'][0]['turns'], 3, 'цепочка в трёх ходах')
    if any(p['actions'] == route[:2] for p in r['patterns']):
        fails.append('короткая цепочка внутри длинной с теми же ходами показана отдельно')
    if any(all(x in a.READS for x in p['actions']) for p in r['patterns']):
        fails.append('цепочка из одних чтений показана как кандидат')
    eq(r['providers']['codex']['turns'], 6, 'ходы Codex')
    eq(r['providers']['codex']['in_per_turn'], 1000, 'вход на ход Codex')
    eq(r['providers']['claude']['in_per_turn'], 100, 'вход на ход Claude')
    raw = a.STORE.read_text(encoding='utf-8')
    for word in ('secret', 'Sergey', 'думаю'):
        if word in raw:
            fails.append(f'«{word}» попало в журнал')
    a.STORE.write_text(raw + 'не json\n{"x":1}\n', encoding='utf-8', newline='\n')
    eq(a.report()['total'], 9, 'битые строки пропускаются')
    a.KEEP = 5
    a.record('codex', 'z', 0, ['write'])
    eq(len(a.STORE.read_text(encoding='utf-8').splitlines()), 5, 'журнал обрезается до KEEP')

if fails:
    print('\n'.join('✗ ' + f for f in fails))
    sys.exit(1)
print('automation: метки без данных, Codex и Claude, токены, цепочки — ок')
