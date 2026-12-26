#!/usr/bin/env python3
"""Проверка `lifeos workspace` на выдуманном хранилище, Claude подменён сценарием: python3 lifeos/shell/workspace_check.py"""
import datetime
import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import textwrap
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent


def mode600(p):
    """The file is closed to other users: mode 600 on POSIX; Windows has no modes — the user profile's ACL."""
    return os.name == 'nt' or oct(Path(p).stat().st_mode)[-3:] == '600'


from core import fakebin  # noqa: E402 — Cross-platform stand-in programs.
TMP = Path(tempfile.mkdtemp(prefix='lifeos-workspace-check-')).resolve()
V, W, LOG = TMP / 'vault', TMP / 'ws', TMP / 'claude-args.jsonl'
FAILS, COUNT = [], [0]
TODAY = datetime.date.today().isoformat()


def props_roundtrip():
    """Свойства в редакторе (shell.js, fmBlocks/fmWrite): нетронутая шапка — байт в байт, правленая — тот же YAML."""
    import yaml
    head = ('type: "raw"\nsource: workspace\nwho: "[[personalities/Пример]]"\namount: 15600\nsubject: ""\nempty:\n'
            'tags:\n  - "[[a]]"\n  - b\nflow: [x, y]\nnested:\n  k: v\ntext: |\n  две\n  строки\n# комментарий\nlast: 1')
    cases = [{'name': 'who', 'value': 'Контакт: карго #2'}, {'name': 'amount', 'value': '17000'},
             {'name': 'tags', 'value': ['[[c]]', 'd: e', '']}, {'name': 'flow', 'value': ['z']},
             {'name': 'source', 'value': '- дефис'}, {'name': 'subject', 'value': ''}, {'name': 'new', 'value': 'да'}]
    js = HERE / 'workspace_app' / 'static' / 'shell.js'
    prog = textwrap.dedent('''
        const src = require('fs').readFileSync(process.argv[1], 'utf8');
        eval(src.slice(src.indexOf('const META = ['), src.indexOf('function propsUI(ed)')).replace(/^const (META|FM_KEY)/gm, 'var $1'));
        const [head, cases] = JSON.parse(require('fs').readFileSync(0, 'utf8'));
        const same = fmBlocks(head).map(fmWrite).join('\\n');
        const out = cases.map(c => {
          const bl = fmBlocks(head);
          let b = bl.find(x => x.key === c.name);
          if (!b) bl.push(b = { key: c.name, kind: 'text', value: '', q: '', raw: [], rest: [] });
          b.value = c.value; b.dirty = true;
          return bl.map(fmWrite).join('\\n');
        });
        console.log(JSON.stringify({ same, out, kinds: fmBlocks(head).filter(b => b.key).map(b => b.key + ':' + b.kind) }));
    ''')
    r = subprocess.run(['node', '-e', prog, str(js)], input=json.dumps([head, cases]), capture_output=True, text=True, encoding='utf-8')
    if r.returncode:
        return ok(False, 'свойства в редакторе: ' + r.stderr.strip()[-200:])
    d = json.loads(r.stdout)
    ok(d['same'] == head, 'свойства в редакторе: нетронутая шапка — байт в байт (с комментарием и вложенным)')
    ok(d['kinds'] == ['type:text', 'source:text', 'who:text', 'amount:text', 'subject:text', 'empty:text', 'tags:list',
                      'flow:list', 'nested:raw', 'text:raw', 'last:text'], 'свойства в редакторе: строка, список, вложенное — текстом')
    want = yaml.safe_load(head)
    got = [yaml.safe_load(x) for x in d['out']]
    exp = [('who', 'Контакт: карго #2'), ('amount', 17000), ('tags', ['[[c]]', 'd: e']), ('flow', ['z']),
           ('source', '- дефис'), ('subject', ''), ('new', 'да')]
    ok(all(g == {**want, k: v} for g, (k, v) in zip(got, exp)), 'свойства в редакторе: правка одного — тот же YAML, остальное как было')
    ok('type: "raw"' in d['out'][0] and '  - "[[c]]"' in d['out'][2], 'свойства в редакторе: кавычки и отступ — как у самого свойства')


def ok(cond, what):
    COUNT[0] += 1
    print(('  ✓ ' if cond else '  ✗ ') + what)
    if not cond:
        FAILS.append(what)


def w(p, text):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding='utf-8', newline='\n')


def g(*a):
    return subprocess.run(['git', '-C', str(V), *a], capture_output=True, text=True, encoding='utf-8').stdout


w(V / 'lifeos.yaml', 'owner: Проверка\nworkspace_social: yes\nworkspace_domain: [os.test, old.test:8443]\nworkspace_pages_domain: [os-pages.test, old-pages.test:8443]\n'
                     'collectors: [alpha = Альфа, beta, gamma]\n')
for _name in ('alpha', 'beta', 'gamma'):   # свои источники хранилища для `lifeos collect` — дайджест пульта идёт через них
    w(V / '.lifeos' / 'tools' / f'{_name}.py', f'import json\nprint(json.dumps({{"lines": ["{_name} fact"]}}))\n')
w(V / 'tasks' / 'backlog.md', '# Бэклог\n\n- [ ] Просроченное дело #tails 📅 2020-01-01\n- [ ] Позвонить [[нет-такой]]\n'
                              '- [ ] Кривой срок 📅 2026-13-40\n- [ ] Оплатить сервер до пятницы\n')
w(V / 'journal' / f'{TODAY}.md', '- [ ] Оплатить сервер до пятницы\n')
w(V / 'projects' / 'x' / 'files' / 'audit.md', '- [ ] Пункт чужого аудита\n')
w(V / 'tasks' / 'backlog (конфликт, телефон 03.11).md', '- [ ] Оплатить сервер до пятницы\n- [ ] Позвонить [[нет-такой]]\n')
w(V / 'knowledge' / 'ideas' / 'bot.md', '---\ntype: idea\nupdated: 2026-10-01\n---\n\n# Бот в группе\n\n## За\n\n- 2026-10-02 · Автор · довод\n')
w(V / 'knowledge' / 'ideas' / 'kriv.md', '---\ntype: [\n---\n# Кривая шапка\n')
w(V / 'knowledge' / 'ideas' / '_template.md', '# шаблон\n')
w(V / 'knowledge' / 'ideas' / 'secret.md', '---\ntype: idea\n---\n# Закрытая идея\n\nпро [[bot]]\n')
w(V / 'knowledge' / 'links' / 'svyaz.md', '---\ntype: idea\nabout: "[[bot]]"\ntags:\n  - a\n  - b\nopened: 2026-10-01\n---\n# Связь\n')
w(V / '.lifeos' / 'state' / 'chat-settings.json', json.dumps({'permissions': {'deny': ['Read(knowledge/ideas/secret.md)']}}))
w(V / 'other.md', 'чужая правка\n')
for a in (['init', '-q'], ['config', 'user.name', 't'], ['config', 'user.email', 't@t'],
          ['add', 'lifeos.yaml', 'tasks', 'journal', 'knowledge'], ['commit', '-qm', 'init']):
    subprocess.run(['git', '-C', str(V), *a], capture_output=True)

# Claude по сценарию: пишет заметки в хранилище и отвечает потоком, как `claude -p --output-format stream-json`
FAKE = TMP / 'claude'
w(FAKE, textwrap.dedent(f'''\
    #!{sys.executable}
    import json, os, sys, time
    from pathlib import Path
    a = sys.argv[1:]
    with open({str(LOG)!r}, 'a') as f:
        f.write(json.dumps({{'argv': a, 'cwd': os.getcwd()}}, ensure_ascii=False) + '\\n')
    ask = a[a.index('-p') + 1]
    pages = Path(os.environ['LIFEOS_VAULT']) / 'workspace'
    n = [0]
    def out(ev):
        print(json.dumps(ev, ensure_ascii=False), flush=True)
    def write(rel, text):
        p = pages / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        n[0] += 1
        out({{'type': 'assistant', 'message': {{'content': [{{'type': 'tool_use', 'id': f'w{{n[0]}}', 'name': 'Write', 'input': {{'file_path': str(p)}}}}]}}}})
        out({{'type': 'user', 'message': {{'content': [{{'type': 'tool_result', 'tool_use_id': f'w{{n[0]}}', 'content': 'ok'}}]}}}})
    settings = json.loads(Path(a[a.index('--settings') + 1]).read_text(encoding='utf-8'))
    assert settings['showThinkingSummaries'] and settings['permissions']['deny'] == ['Read(knowledge/ideas/secret.md)']
    out({{'type': 'stream_event', 'event': {{'type': 'message_start', 'message': {{'model': 'claude-sonnet-4-6'}}}}}})
    out({{'type': 'stream_event', 'event': {{'type': 'content_block_start', 'index': 0, 'content_block': {{'type': 'thinking'}}}}}})
    for part in ('Public ', 'summary'):
        out({{'type': 'stream_event', 'event': {{'type': 'content_block_delta', 'index': 0, 'delta': {{'type': 'thinking_delta', 'thinking': part}}}}}})
    out({{'type': 'assistant', 'message': {{'model': 'claude-sonnet-4-6', 'content': [
        {{'type': 'thinking', 'thinking': 'Public summary', 'signature': 'hidden-token'}},
        {{'type': 'redacted_thinking', 'data': 'hidden-token'}}]}}}})
    out({{'type': 'assistant', 'message': {{'content': [{{'type': 'thinking', 'thinking': 'hidden-token'}}]}}}})
    if 'долго' in ask:
        time.sleep(60)
    if 'уже отработали' in ask and os.path.exists({str(TMP / 'slow-digest')!r}):
        time.sleep(30)
    if 'спроси' in ask:
        exec(open({str(TMP / 'ask.py')!r}).read())
    out({{'type': 'rate_limit_event', 'rate_limit_info': {{'status': 'allowed', 'rateLimitType': 'five_hour', 'resetsAt': 2000000000}}}})
    if 'идеи' in ask:
        write('ideas.md', '---\\ntype: page\\ntitle: Идеи\\norder: 10\\n---\\n%%\\nсвежие сверху\\n%%\\n\\n```lifeos-view\\nideas\\n```\\n')
        write('views/ideas.py', 'import json, sys\\nparams = json.load(sys.stdin)\\nprint(json.dumps({{"items": [1, 2], "params": params, "problems": [{{"where": "x.md:1", "what": "проба"}}]}}))\\n')
        write('views/ideas.js', 'lifeosViews.ideas = (el, d) => {{ el.textContent = d.items.length; }};\\n')
    if 'черновик' in ask:
        write('plan.md', '---\\ntype: page\\ntitle: План\\norder: 20\\n---\\nчерновик плана\\n')
    if 'сломай' in ask:
        write('views/bad.py', 'def (:\\n')
    if 'почини' in ask:
        (pages / 'views' / 'bad.py').unlink()
    out({{'type': 'stream_event', 'event': {{'delta': {{'type': 'text_delta', 'text': 'Готово'}}}}}})
    out({{'type': 'assistant', 'message': {{'content': [{{'type': 'text', 'text': 'Готово. [[workspace/ideas]]'}}], 'usage': {{'input_tokens': 10, 'cache_read_input_tokens': 30000, 'cache_creation_input_tokens': 2000, 'output_tokens': 40, 'cache_creation': {{'ephemeral_1h_input_tokens': 2000}}}}}}}})
    out({{'type': 'result', 'subtype': 'success', 'total_cost_usd': 0.01, 'result': 'Готово.', 'modelUsage': {{'m': {{'contextWindow': 1000000}}}}}})
'''))
FAKE.chmod(0o755)
# поддельный Codex: события `exec --json` как у настоящего (проба 24.11) — команда в bash -lc, правка — file_change
CODEX_LOG = TMP / 'codex-args.jsonl'
FAKE_CODEX = TMP / 'codex'
w(FAKE_CODEX, textwrap.dedent(f'''\
    #!{sys.executable}
    import json, os, sys
    from pathlib import Path
    a = sys.argv[1:]
    with open({str(CODEX_LOG)!r}, 'a') as f:
        f.write(json.dumps({{'argv': a, 'cwd': os.getcwd(), 'stdin_tty': sys.stdin.isatty(), 'stdin': sys.stdin.read()}}, ensure_ascii=False) + '\\n')
    out = lambda ev: print(json.dumps(ev, ensure_ascii=False), flush=True)
    page = Path(os.environ['LIFEOS_VAULT']) / 'workspace' / 'codex.md'
    out({{'type': 'thread.started', 'thread_id': 'thr-1'}})
    out({{'type': 'item.completed', 'item': {{'type': 'reasoning', 'text': 'думаю'}}}})
    out({{'type': 'item.started', 'item': {{'type': 'command_execution', 'id': 'cmd', 'command': 'lifeos note task find hidden-token'}}}})
    out({{'type': 'item.completed', 'item': {{'type': 'command_execution', 'id': 'cmd', 'aggregated_output': 'hidden-token', 'command': "/bin/bash -lc 'lifeos note task find x'", 'exit_code': 0}}}})
    page.write_text('---\\ntype: page\\ntitle: Codex\\norder: 30\\n---\\nстраница от Codex\\n' + ('ещё\\n' if 'resume' in a else ''))
    out({{'type': 'item.completed', 'item': {{'type': 'file_change', 'changes': [{{'path': str(page), 'kind': 'add'}}], 'status': 'completed'}}}})
    out({{'type': 'item.completed', 'item': {{'type': 'agent_message', 'text': 'Готово от Codex'}}}})
    out({{'type': 'turn.completed', 'usage': {{'input_tokens': 40000, 'cached_input_tokens': 35000, 'output_tokens': 200}}}})
'''))
FAKE_CODEX.chmod(0o755)
# «спроси»: как Claude Code в режиме с подтверждением — запускает мост из --mcp-config и зовёт approve
w(TMP / 'ask.py', textwrap.dedent('''\
    import subprocess
    conf = json.loads(a[a.index('--mcp-config') + 1])['mcpServers']['lifeos']
    mcp = subprocess.Popen([conf['command'], *conf['args']], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env={**os.environ, **conf['env']})
    def rpc(i, method, params):
        mcp.stdin.write(json.dumps({'jsonrpc': '2.0', 'id': i, 'method': method, 'params': params}) + '\\n')
        mcp.stdin.flush()
        return json.loads(mcp.stdout.readline())
    rpc(1, 'initialize', {})
    tools = rpc(2, 'tools/list', {})['result']['tools']
    r = rpc(3, 'tools/call', {'name': 'approve', 'arguments': {'tool_name': 'Bash', 'input': {'command': 'rm x', 'description': 'удалить x'}}})
    mcp.kill()
    decision = json.loads(r['result']['content'][0]['text'])['behavior']
    out({'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': 'решение: ' + decision + ' · инструмент ' + tools[0]['name']}]}})
'''))


def free_pair():
    for _ in range(50):
        s = socket.socket()
        s.bind(('127.0.0.1', 0))
        port = s.getsockname()[1]
        s.close()
        try:
            for k in (1, 2, 3):                      # оболочка, страницы и два порта туннеля
                t = socket.socket()
                t.bind(('127.0.0.1', port + k))
                t.close()
            return port
        except OSError:
            continue
    sys.exit('нет свободной пары портов')


P = free_pair()
SHELL, PAGES = f'http://127.0.0.1:{P}', f'http://127.0.0.1:{P + 1}'
env = dict(os.environ, LIFEOS_VAULT=str(V), LIFEOS_WORKSPACE=str(W), LIFEOS_WORKSPACE_CLAUDE=fakebin.launcher(FAKE))
for k in ('LIFEOS_WORKSPACE_CWD', 'LIFEOS_WORKSPACE_PAGES', 'LIFEOS_CONF'):
    env.pop(k, None)
env['LIFEOS_CONF'] = str(TMP / 'conf')                 # ключи интеграций — во временную папку, не в настоящие
env['LIFEOS_BOT_LOCAL'] = str(TMP / 'bot' / 'inbox')
# Exercise the core's bot bridge without a managed install, a sibling checkout or a real account.
env['LIFEOS_MANAGED_BIN'] = str(TMP / 'empty-bin')
env['TG_TOOL_BIN'] = fakebin.write(TMP / 'tg-tool', '''
    import os, sys, uuid
    from pathlib import Path
    assert sys.argv[1:3] == ['bot', 'say'] and len(sys.argv) == 4
    outbox = Path(os.environ['TG_TOOL_BOT_LOCAL']).parent / 'outbox'
    outbox.mkdir(parents=True, exist_ok=True)
    (outbox / (uuid.uuid4().hex + '.txt')).write_text(sys.argv[3], encoding='utf-8')
''')
# по умолчанию провайдер — Codex (23.11); ходы здесь проверяются на поддельном Claude, а настоящий Codex не
# запускается никогда: найденный в PATH или в расширении VS Code он ушёл бы в сеть на чужом задании
env['LIFEOS_WORKSPACE_CODEX'] = fakebin.launcher(FAKE_CODEX)
w(W / 'chat-prefs.json', json.dumps({'provider': 'claude'}))
srv =subprocess.Popen([sys.executable, str(HERE / 'workspace.py'), 'run', '--port', str(P)], env=env,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8')


def req(url, body=None, headers=None, method=None):
    h = dict(headers or {})
    data = None
    if body is not None:
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        h.setdefault('Content-Type', 'application/json')
    r = urllib.request.Request(url, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(r, timeout=60) as resp:
            return resp.status, resp.read().decode(errors='replace'), dict(resp.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors='replace'), dict(e.headers)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **kw):
        return None


def raw(url, headers=None):
    """GET без перехода по 302 — чтобы видеть Location и Set-Cookie."""
    try:
        with urllib.request.build_opener(_NoRedirect).open(urllib.request.Request(url, headers=headers or {}), timeout=30) as r:
            return r.status, r.read().decode(errors='replace'), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors='replace'), dict(e.headers)


def post(path, body, **kw):
    return req(SHELL + path, body, {'X-Workspace': '1', 'Origin': SHELL, **kw})


def jget(url):
    code, body, _ = req(url)
    return code, (json.loads(body) if body.startswith(('{', '[')) else {})


def data(view, **params):
    return jget(f'{PAGES}/api/data?view={view}&params=' + urllib.parse.quote(json.dumps(params)))


def state(sid=''):
    return jget(SHELL + '/api/state' + (f'?sid={sid}' if sid else ''))[1]


def wait_idle(limit=30):
    end = time.time() + limit
    time.sleep(0.3)
    while time.time() < end:
        if not state()['busy']:
            time.sleep(0.3)
            return True
        time.sleep(0.2)
    return False


def calls():
    return [json.loads(x) for x in LOG.read_text(encoding='utf-8').splitlines()] if LOG.exists() else []


def last_ask():
    a = calls()[-1]['argv']
    return a[a.index('-p') + 1]


try:
    for _ in range(300):
        try:
            if req(SHELL + '/api/state')[0] == 200:
                break
        except OSError:
            time.sleep(0.1)

    print('Первый запуск')
    s = state()
    ok((V / 'workspace' / 'today.md').exists() and [p['id'] for p in s['pages']] == ['today'] and s['pages'][0]['icon'] == 'home'
       and not s['pages'][0]['error'], 'в хранилище — страница «Сегодня»: заметка с блоками, иконка дома')
    ok(len(s['versions']) == 1 and g('show', '--stat', '--format=', 'HEAD').strip().startswith('workspace/today.md'),
       'первая версия — коммит в git хранилища, только папка страниц')
    ok(req(SHELL + '/')[0] == 200 and req(SHELL + '/app/tokens.css')[0] == 200 and req(SHELL + '/app/shell.js')[0] == 200
       and req(SHELL + '/app/theme.js')[0] == 200, 'оболочка отдаётся')
    import re as _re
    page_html = req(SHELL + '/')[1]
    js_ref = _re.search(r'src="(/app/shell\.js\?v=[0-9a-f]+)"', page_html)
    ok(bool(js_ref) and req(SHELL + js_ref.group(1))[2].get('Cache-Control', '').endswith('immutable')
       and req(SHELL + '/app/shell.js')[2].get('Cache-Control') == 'no-store'
       and req(SHELL + '/app/shell.js?v=0000000000')[2].get('Cache-Control') == 'no-store'
       and req(SHELL + '/')[2].get('Cache-Control') == 'no-store' and req(SHELL + '/sw.js?v=x')[2].get('Cache-Control') == 'no-store',
       'вид — с номером версии и кешем насовсем; без номера, с чужим номером, HTML и сервис-воркер — без кеша')
    ok(all(req(f'{PAGES}/lib/{n}')[0] == 200 for n in ('tokens.css', 'theme.js', 'lod.css', 'main.js', 'styles.css', 'shim.js', 'page.js', 'page.css'))
       and req(f'{PAGES}/lib/fonts/onest-latin.woff2')[0] == 404
       and '@font-face' not in req(f'{PAGES}/lib/tokens.css')[1] and 'page.js' in req(f'{PAGES}/')[1], 'page assets: rendering, system-font fallback and excluded font binary')
    code, p = jget(f'{PAGES}/api/page?id=today')
    blocks = [x['block']['view'] for x in p.get('segments', []) if 'block' in x]
    ok(code == 200 and blocks == ['logins', 'tasks', 'calendar', 'money', 'server', 'site', 'apps', 'deepseek'], 'страница — сегменты: блоки представлений по порядку; «Новый вход» — первым')

    print('Представления — данные по запросу, с проверкой по дороге')
    code, d = data('tasks')
    ok(code == 200 and d.get('today') == TODAY and len(d.get('tasks', [])) == 5, 'карточки пульта: данные тем же collect(), что в VS Code (без копии после конфликта)')
    what = ' | '.join(x['what'] for x in d.get('problems', []))
    ok('не дата' in what and '[[нет-такой]]' in what and 'та же открытая задача' in what, 'ошибки в задачах найдены: срок, битая ссылка, дубль')
    w(V / 'projects' / 'x' / 'files' / 'смета.pdf', '%PDF-1.4\n')
    p = subprocess.run([sys.executable, '-c', 'import json, workspace\n'
                        'raw = "- [ ] пример `[[в-коде]]`, файл [[смета.pdf]], заметка [[bot.md]], нет [[пропала]]"\n'
                        'print(json.dumps([x["what"] for x in workspace.task_problems([{"raw": raw, "file": "t.md", "line": 0}])], ensure_ascii=False))'],
                       cwd=HERE, env=env, capture_output=True, text=True, encoding='utf-8')
    ok(p.stdout.strip() == '["ссылка на заметку, которой нет: [[пропала]]"]',
       'ссылки в задачах: [[…]] в `коде` не ссылка, pdf и [[заметка.md]] находятся, пропавшая — ошибка: ' + (p.stdout + p.stderr).strip()[-200:])
    conf = [x for x in d.get('problems', []) if 'конфликт' in x['where']]
    ok(len(conf) == 1 and '2 задач' in conf[0]['what'], 'копия после конфликта синка — одним замечанием, без повторов')
    files = {t['file'] for t in d.get('tasks', [])}
    ok(not any('конфликт' in f or '/files/' in f for f in files) and 'tasks/backlog.md' in files,
       'в задачах — ни копии после конфликта, ни пунктов из чужих материалов (files/)')
    w(V / 'tasks' / 'backlog.md', '# Бэклог\n\n- [ ] Новое дело\n')
    ok('- [ ] Новое дело' in [x['raw'] for x in data('tasks')[1]['tasks']], 'правка заметки видна сразу, без пересборки')
    code, d = data('notes', **{'in': 'knowledge/ideas'})
    ok(code == 200 and sorted(n['title'] for n in d['notes']) == ['Бот в группе', 'Кривая шапка'],
       'notes: заметки папки; служебные (_) и «приватное» — мимо')
    ok(any('шапка не читается' in x['what'] for x in d.get('problems', [])), 'notes: кривая шапка — в ошибках')
    ok(data('notes', **{'in': '../'})[0] == 409, 'notes за пределами хранилища — отказ')
    code, d = data('note', path='knowledge/ideas/bot.md')
    ok(code == 200 and '# Бот в группе' in d.get('text', ''), 'note: текст заметки')
    ok(data('note', path='knowledge/ideas/secret.md')[0] == 409, 'note: закрытую не отдаёт')
    code, t = jget(f'{PAGES}/api/vault/tree')
    flat = json.dumps(t, ensure_ascii=False)
    ok(code == 200 and 'bot.md' in flat and 'secret.md' not in flat and '.lifeos' not in flat, '«Хранилище»: дерево без закрытого и служебного')
    ok(req(f'{PAGES}/api/vault/file?f=../ws/sessions.json')[0] == 404, '«Хранилище»: за пределы — нет')
    ok(jget(f'{PAGES}/api/resolve?name=bot')[1].get('path') == 'knowledge/ideas/bot.md' and jget(SHELL + '/api/resolve?name=secret')[1].get('path') is None,
       '[[имя]] → путь; закрытое не находится')
    w(V / 'projects' / 'x' / 'files' / 'договор.docx', 'PK')
    w(V / 'projects' / 'x' / 'files' / 'знак.svg', '<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>')
    ok(jget(f'{PAGES}/api/resolve?name=' + urllib.parse.quote('projects/x/files/смета.pdf'))[1].get('path') == 'projects/x/files/смета.pdf'
       and jget(f'{PAGES}/api/resolve?name=' + urllib.parse.quote('договор.docx'))[1].get('path') == 'projects/x/files/договор.docx',
       '[[файл.pdf]] путём и [[файл.docx]] по имени — находятся (картинка по ссылке, Пример 27.11)')
    f = jget(f'{PAGES}/api/vault/file?f=' + urllib.parse.quote('projects/x/files/договор.docx'))[1]
    code, _, h = req(f'{PAGES}/api/vault/raw?f=' + urllib.parse.quote('projects/x/files/договор.docx'))
    ok(f.get('download') is True and code == 200 and h.get('Content-Type') == 'application/octet-stream'
       and (h.get('Content-Disposition') or '').startswith('attachment'), 'docx — только скачконтактием, как octet-stream')
    code, _, h = req(f'{PAGES}/api/vault/raw?f=' + urllib.parse.quote('projects/x/files/знак.svg'))
    ok(code == 200 and 'svg' not in (h.get('Content-Type') or '') and (h.get('Content-Disposition') or '').startswith('attachment'),
       'svg показом не отдаётся — только скачконтактием (скрипт в нём не исполнится)')
    code, _, h = req(f'{PAGES}/api/vault/raw?dl=1&f=' + urllib.parse.quote('projects/x/files/смета.pdf'))
    ok(code == 200 and h.get('Content-Type') == 'application/pdf' and 'attachment' in (h.get('Content-Disposition') or ''), 'pdf: «Скачать» — вложением')
    code, f = jget(f'{PAGES}/api/vault/file?f=knowledge/ideas/bot.md')
    ok(code == 200 and f.get('backlinks') == ['knowledge/links/svyaz.md'] and 'updated' in f.get('meta', []),
       'заметка: кто ссылается на неё — без закрытого; служебные свойства названы')
    fm = dict(jget(f'{PAGES}/api/vault/file?f=knowledge/links/svyaz.md')[1].get('fm', []))
    ok(fm.get('tags') == ['a', 'b'] and fm.get('opened') == '2026-10-01' and fm.get('about') == '[[bot]]',
       'свойства — разобранный YAML: список списком, дата строкой')
    kriv = jget(f'{PAGES}/api/vault/file?f=knowledge/ideas/kriv.md')[1]
    ok(kriv.get('fm_bad') is True and kriv.get('fm') == [['type', '[']], 'кривая шапка — строками как есть и пометкой')
    props_roundtrip()

    print('Заметки с пульта')
    ok(state().get('start') == 'today', 'при входе по умолчанию — «Сегодня»')
    ok(post('/api/settings', {'start': 'chat'})[0] == 200 and state().get('start') == 'chat', 'при входе — чат: настройка сохраняется')
    ok(post('/api/settings', {'start': 'evil'})[0] == 409 and state().get('start') == 'chat', 'неизвестный старт — отказ, прежний остаётся')
    ok(state().get('theme') == 'auto', 'тема по умолчанию — как в системе')
    ok(post('/api/settings', {'theme': 'dark'})[0] == 200 and state().get('theme') == 'dark' and state().get('start') == 'chat',
       'тёмная тема сохраняется, старт не сбрасывается')
    ok(post('/api/settings', {'theme': 'sepia'})[0] == 409 and state().get('theme') == 'dark', 'неизвестная тема — отказ, прежняя остаётся')
    code, body, _ = post('/api/note/new', {'text': '# Мысль про сон: 3/4\n\nтекст мысли'})
    n1 = json.loads(body) if code == 200 else {}
    f1 = V / n1.get('path', '-')
    ok(code == 200 and n1['path'].startswith('inbox/') and 'Мысль про сон 3 4' in n1['path'] and f1.is_file(),
       'новая заметка — во входящих, имя по первой строке без запретных знаков')
    t1 = f1.read_text(encoding='utf-8') if f1.is_file() else ''
    ok(t1.startswith('---\n') and 'type: "raw"' in t1 and 'source: "workspace"' in t1 and t1.endswith('текст мысли\n'),
       'шапка как у мысли боту: type raw, source workspace; текст как есть')
    code, body, _ = post('/api/note/new', {'text': '# Мысль про сон: 3/4\n\nдругая'})
    ok(code == 200 and json.loads(body)['path'] != n1.get('path') and 'текст мысли' in f1.read_text(encoding='utf-8'),
       'та же минута и первая строка — новое имя, прежняя заметка цела')
    ok(post('/api/note/new', {'text': '  \n '})[0] == 409, 'пустая заметка — отказ')
    code, d = jget(SHELL + '/api/note?path=' + urllib.parse.quote(n1.get('path', '')))
    ok(code == 200 and d.get('text') == t1 and d.get('rev'), 'редактор получает текст целиком и версию')
    if f1.is_file():                                     # Templater на Маке перезаписывает новый файл тем же текстом
        f1.write_text(t1, encoding='utf-8', newline='\n'); st = f1.stat(); os.utime(f1, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))
    code, body, _ = post('/api/note/save', {'path': n1.get('path'), 'text': t1 + 'дописал\n', 'rev': d.get('rev')})
    ok(code == 200 and f1.read_text(encoding='utf-8').endswith('дописал\n'), 'правка сохраняется, хотя файл перезаписан тем же текстом (Templater)')
    code, body, _ = post('/api/note/save', {'path': n1.get('path'), 'text': t1 + 'дописал\n', 'rev': d.get('rev')})
    ok(code == 200, 'то же сохранение ещё раз (ответ потерялся) — не конфликт')
    code, body, _ = post('/api/note/save', {'path': n1.get('path'), 'text': 'чужое поверх', 'rev': d.get('rev')})
    ok(code == 409 and 'изменилась' in body and f1.read_text(encoding='utf-8').endswith('дописал\n'), 'заметка изменилась с открытия — отказ, ничего не записано')
    w(V / 'system' / 'Система.md', 'пишет только система\n')
    for path, what in (('system/Система.md', 'папка со своим писателем'), ('knowledge/ideas/secret.md', 'закрытая'),
                       ('../ws/settings.json', 'за пределами хранилища'), ('lifeos.yaml', 'не заметка'),
                       ('inbox/нет такой.md', 'несуществующая')):
        mt = hashlib.sha1((V / path).read_bytes()).hexdigest() if (V / path).is_file() else '0'
        ok(jget(SHELL + '/api/note?path=' + urllib.parse.quote(path))[0] == 409
           and post('/api/note/save', {'path': path, 'text': 'x', 'rev': mt})[0] == 409, f'правка: {what} — отказ')
    ok((V / 'system' / 'Система.md').read_text(encoding='utf-8') == 'пишет только система\n', 'системная заметка не тронута')

    # удалить — в корзину хранилища .trash/ с путём заметки, не стирание; изменилась с открытия — отказ
    junk = V / 'knowledge' / 'ideas' / 'лишнее.md'
    w(junk, 'черновик\n')
    ok(post('/api/note/delete', {'path': 'knowledge/ideas/лишнее.md', 'rev': '0'})[0] == 409 and junk.is_file(),
       'удалить: заметка изменилась с открытия — отказ, она на месте')
    code, body, _ = post('/api/note/delete', {'path': 'knowledge/ideas/лишнее.md', 'rev': hashlib.sha1(junk.read_bytes()).hexdigest()})
    ok(code == 200 and json.loads(body).get('trash') == '.trash/knowledge/ideas/лишнее.md'
       and not junk.exists() and (V / '.trash' / 'knowledge' / 'ideas' / 'лишнее.md').read_text(encoding='utf-8') == 'черновик\n',
       'удалить: заметка — в .trash/ со своим путём, текст цел')
    w(junk, 'второй\n')
    code, body, _ = post('/api/note/delete', {'path': 'knowledge/ideas/лишнее.md', 'rev': hashlib.sha1(junk.read_bytes()).hexdigest()})
    ok(code == 200 and json.loads(body).get('trash') == '.trash/knowledge/ideas/лишнее (2).md'
       and (V / '.trash' / 'knowledge' / 'ideas' / 'лишнее.md').read_text(encoding='utf-8') == 'черновик\n', 'удалить: в корзине имя занято — с номером, прежняя цела')
    mt = hashlib.sha1((V / 'system' / 'Система.md').read_bytes()).hexdigest()
    ok(post('/api/note/delete', {'path': 'system/Система.md', 'rev': mt})[0] == 409 and (V / 'system' / 'Система.md').is_file()
       and post('/api/note/delete', {'path': '../ws/settings.json', 'rev': '0'})[0] == 409, 'удалить: папка системы и за пределами — отказ')
    ok(req(SHELL + '/api/note/delete', {'path': 'knowledge/ideas/bot.md', 'rev': '0'})[0] == 403, 'удалить — только с оболочки')

    # файл к заметке — рядом с ней, в её files/; ссылку вставляет редактор, текст заметки сервер не трогает
    def attach(path, name, body=b'\x89PNG\r\n\x1a\n', **h):
        q = urllib.parse.urlencode({'path': path, 'name': name})
        code, text, _ = req(f'{SHELL}/api/note/attach?{q}', body, {'X-Workspace': '1', 'Origin': SHELL, 'Content-Type': 'application/octet-stream', **h})
        return code, (json.loads(text) if text.startswith('{') else {})
    before = (V / 'knowledge' / 'ideas' / 'bot.md').read_text(encoding='utf-8')
    code, a1 = attach('knowledge/ideas/bot.md', 'фото склада.png')
    ok(code == 200 and a1.get('path') == 'knowledge/ideas/files/фото склада.png' and a1.get('link') == '![[knowledge/ideas/files/фото склада.png]]'
       and (V / a1['path']).read_bytes().startswith(b'\x89PNG') and (V / 'knowledge' / 'ideas' / 'bot.md').read_text(encoding='utf-8') == before,
       'файл к заметке — в её files/, ссылка для текста; сама заметка не тронута')
    code, a2 = attach('knowledge/ideas/bot.md', 'фото склада.png', b'other')
    ok(code == 200 and a2.get('path') == 'knowledge/ideas/files/фото склада (2).png' and (V / a1['path']).read_bytes().startswith(b'\x89PNG'),
       'имя занято — с номером, прежний файл цел')
    code, a3 = attach('knowledge/ideas/bot.md', '../../evil.docx', b'x')
    ok(code == 200 and a3.get('path') == 'knowledge/ideas/files/evil.docx' and a3.get('link') == '[[knowledge/ideas/files/evil.docx]]',
       'имя с ../ — только имя, в files/ заметки; не картинка — ссылкой без !')
    ok(req(f'{PAGES}/api/vault/raw?f=' + urllib.parse.quote(a1.get('path', '-')))[0] == 200, 'прикреплённая картинка видна в «Хранилище»')
    refused = [attach('system/Система.md', 'a.png')[0], attach('knowledge/ideas/secret.md', 'a.png')[0],
               attach('knowledge/ideas/bot.md', 'заметка.md')[0], attach('knowledge/ideas/bot.md', 'пусто.png', b'')[0],
               attach('../ws/x.md', 'a.png')[0]]
    ok(refused == [409] * 5 and not (V / 'system' / 'files').exists(),
       'файл к заметке: папка системы, закрытая, .md, пустой, за пределами — отказ')
    ok(req(f'{SHELL}/api/note/attach?path=knowledge/ideas/bot.md&name=a.png', b'x', {'Content-Type': 'application/octet-stream'})[0] == 403,
       'файл к заметке — только с оболочки')
    ok(req(SHELL + '/api/note/new', {'text': 'x'})[0] == 403 and post('/api/note/new', {'text': 'x'}, Origin=PAGES)[0] == 403
       and req(f'{PAGES}/api/note/new', {'text': 'x'}, {'X-Workspace': '1', 'Origin': PAGES})[0] in (404, 501),
       'запись — только с оболочки: без заголовка, со страницы и на порту страниц — отказ')
    ok(post('/api/settings', {'every': 0})[0] == 200 and state().get('start') == 'chat' and state().get('theme') == 'dark',
       'расписание сохраняется, старт и тема не сбрасываются')
    at = int(datetime.datetime(2026, 11, 2, 7, 5).timestamp() * 1000)   # написана на телефоне, пока Мак спал
    body = {'text': 'Мысль с телефона', 'id': 'phone-0001-abcd', 'at': at}
    c1, b1, _ = post('/api/note/new', body)
    c2, b2, _ = post('/api/note/new', body)
    q1, q2 = (json.loads(b1) if c1 == 200 else {}), (json.loads(b2) if c2 == 200 else {})
    ok(c1 == 200 and q1['path'].startswith('inbox/2026-11-02 07-05 ') and 'created: "2026-11-02 07:05"' in (V / q1['path']).read_text(encoding='utf-8'),
       'заметка с телефона — со временем, когда её написали')
    ok(c2 == 200 and q2.get('again') and q2['path'] == q1.get('path') and len(list((V / 'inbox').glob('*Мысль с телефона*'))) == 1,
       'повтор той же заметки (ответ потерялся) — вторая не создаётся')
    c3, b3, _ = post('/api/note/new', {'text': 'Из будущего', 'id': 'phone-0002-abcd', 'at': 4102444800000})
    ok(c3 == 200 and json.loads(b3)['path'].startswith('inbox/' + datetime.date.today().isoformat()), 'время из будущего — «сейчас»')
    ok(post('/api/note/new', {'text': 'x', 'id': '../evil'})[0] == 409, 'кривой номер заметки — отказ')
    code, body, h = req(SHELL + '/sw.js')
    ok(code == 200 and 'javascript' in h.get('Content-Type', '') and "'/api/'" not in body.split('OURS')[0], 'сервис-воркер отдаётся с корня')

    print('Задачи с пульта')
    w(V / 'tasks' / 'backlog.md', '# Задачи\n\n## Входящие\n\n- [ ] Позвонить Контакту #клиенты 📅 2026-11-12\n    - номер в карточке\n- [ ] Второе дело\n')
    w(V / 'tasks' / 'Счёт Паруса.md', '---\ntype: "task"\nkind: "вопрос"\nwho: "[[people/Контакт]]"\nabout: "[[documents/Счёт]]"\nbasis: "со слов"\n---\n\n'
      '# Счёт Паруса\n\n- [ ] Счёт Паруса 🆔 abc123 📅 2026-11-05\n\n%%вычислено: пишет lifeos model%%\n**Связано**\n%%/вычислено%%\n\nПодробности: письмо 1400.\n')
    b_raw = '- [ ] Позвонить Контакту #клиенты 📅 2026-11-12'
    code, c = data('task', file='tasks/backlog.md', line=4, raw=b_raw)
    ok(code == 200 and c['task']['due'] == '2026-11-12' and c['can_note'] and c['note'] is None, 'карточка строки бэклога: разбор, можно создать заметку')
    code, c = data('task', file='tasks/Счёт Паруса.md', line=None, raw='- [ ] Счёт Паруса 🆔 abc123 📅 2026-11-05')
    ok(code == 200 and not c['can_note'] and c['note']['props'].get('who') == '[[people/Контакт]]' and c['note']['text'] == 'Подробности: письмо 1400.',
       'карточка задачи-заметки: свойства и текст без строки, шапки и блока «вычислено»')
    code, body, _ = post('/api/task/set', {'file': 'tasks/backlog.md', 'line': 4, 'raw': b_raw, 'change': {'day': datetime.date.today().isoformat(), 'time': '10:30'}})
    r1 = json.loads(body) if code == 200 else {}
    ok(code == 200 and r1['raw'] == f'- [ ] 10:30 Позвонить Контакту #клиенты ⏳ {datetime.date.today().isoformat()} 📅 2026-11-12'
       and r1['raw'] in (V / 'tasks' / 'backlog.md').read_text(encoding='utf-8'), 'день и время с пульта — в строку: время в начале, ⏳ перед сроком')
    code, body, _ = post('/api/task/set', {'file': 'tasks/backlog.md', 'line': 4, 'raw': b_raw, 'change': {'day': datetime.date.today().isoformat(), 'time': '10:30'}})
    ok(code == 200 and json.loads(body)['raw'] == r1.get('raw'), 'та же правка второй раз (ответ потерялся) — не ошибка')
    code, body, _ = post('/api/task/set', {'file': 'tasks/backlog.md', 'line': 4, 'raw': b_raw, 'change': {'priority': 'high'}})
    ok(code == 409 and 'изменилась' in body and '⏫' not in (V / 'tasks' / 'backlog.md').read_text(encoding='utf-8'), 'строка изменилась в файле — отказ, чужая правка цела')
    w(V / 'tasks' / 'Счёт Паруса.md', (V / 'tasks' / 'Счёт Паруса.md').read_text(encoding='utf-8').replace('# Счёт Паруса\n', '# Счёт Паруса\n\nвставка выше\n'))
    code, body, _ = post('/api/task/set', {'file': 'tasks/Счёт Паруса.md', 'line': 7, 'raw': '- [ ] Счёт Паруса 🆔 abc123 📅 2026-11-05', 'change': {'done': True}})
    ok(code == 200 and f'- [x] Счёт Паруса 🆔 abc123 📅 2026-11-05 ✅ {datetime.date.today().isoformat()}' in (V / 'tasks' / 'Счёт Паруса.md').read_text(encoding='utf-8'),
       'галочка: строка съехала, найдена по 🆔 — [x] и ✅ сегодня')
    ok(post('/api/task/set', {'file': 'tasks/backlog.md', 'line': 4, 'raw': r1.get('raw', ''), 'change': {'time': '10:30', 'day': ''}})[0] == 409,
       'убрать день при времени — отказ')
    ok(post('/api/task/set', {'file': 'system/Система.md', 'line': 0, 'raw': '- [ ] x', 'change': {'done': True}})[0] == 409
       and post('/api/task/set', {'file': 'tasks/backlog.md', 'line': 4, 'raw': r1.get('raw', ''), 'change': {'text': 'x'}})[0] == 409,
       'чужая папка и поле, которого пульт не меняет, — отказ')
    code, body, _ = post('/api/task/note', {'file': 'tasks/backlog.md', 'line': 4, 'raw': r1.get('raw', '')})
    n = json.loads(body) if code == 200 else {}
    nt = (V / n['path']).read_text(encoding='utf-8') if n.get('path') else ''
    bl = (V / 'tasks' / 'backlog.md').read_text(encoding='utf-8')
    ok(code == 200 and n['path'] == 'tasks/Позвонить Контакту.md' and 'type: "task"' in nt and 'who: ""' in nt and '🆔 ' in n['raw']
       and nt.endswith(n['raw'] + '\n    - номер в карточке\n') and 'Позвонить Контакту' not in bl and 'номер в карточке' not in bl and 'Второе дело' in bl,
       '«создать заметку»: строка с вложенной переехала в tasks/<текст>.md с 🆔, в бэклоге её нет')
    ok(post('/api/task/note', {'file': n.get('path', ''), 'line': None, 'raw': n.get('raw', '')})[0] == 409, 'у задачи уже есть заметка — второй не создать')
    ok(req(SHELL + '/api/task/set', {'file': 'tasks/backlog.md'})[0] == 403 and req(f'{PAGES}/api/task/set', {'x': 1}, {'X-Workspace': '1', 'Origin': PAGES})[0] in (404, 501),
       'задачи пишет только оболочка: без заголовка и на порту страниц — отказ')
    w(V / 'tasks' / 'Связи.md', '- [ ] 09:00 Без дня\n- [ ] Ждёт ⛔ nope00\n- [ ] Повтор 🆔 abc123\n')
    probs = [p['what'] for p in data('tasks')[1].get('problems', [])]
    ok(any('without a day' in x for x in probs) and any('nope00' in x for x in probs) and any('🆔 abc123 уже есть' in x for x in probs),
       'проверка задач: время без дня, ⛔ в никуда, повтор 🆔')
    (V / 'tasks' / 'Связи.md').unlink()

    print('Защита')
    ok(req(SHELL + '/api/chat', {'text': 'x'})[0] == 403, 'POST без X-Workspace — отказ')
    ok(post('/api/chat', {'text': 'x'}, Origin='http://evil.example')[0] == 403, 'POST с чужим Origin — отказ')
    ok(post('/api/chat', {'text': 'x'}, Origin=PAGES)[0] == 403, 'POST со страницы (порт страниц) — отказ')
    ok(req(SHELL + '/api/state', headers={'Host': 'evil.example'})[0] == 403 and req(f'{PAGES}/api/data?view=tasks', headers={'Host': 'evil.example'})[0] == 403,
       'чужой Host — отказ на обоих портах')
    ok(req(f'{PAGES}/api/data?view=tasks', b'x', method='POST')[0] in (404, 501), 'порт страниц — только чтение')
    ok('Access-Control-Allow-Origin' not in req(f'{PAGES}/api/data?view=tasks')[2], 'данные без CORS — чужой сайт их не прочтёт')
    ok(post('/api/action', {'name': 'rm -rf'})[0] == 409, 'действие не из списка — отказ')
    ok(not calls(), 'ни один отказ не дошёл до модели')

    print('Ход модели: новая страница и своё представление')
    sid = json.loads(post('/api/new', {})[1])['session']['id']
    subprocess.run(['git', '-C', str(V), 'add', 'other.md'])
    code, _, _ = post('/api/chat', {'sid': sid, 'text': 'сделай страницу идеи', 'page': {'title': 'Сегодня', 'path': 'workspace/today.md'}})
    ok(code == 200 and wait_idle(), 'сообщение принято, ход закончился')
    c = calls()[-1]
    a = c['argv']
    ok(a[a.index('--permission-mode') + 1] == 'auto' and '--allowedTools' not in a and '--session-id' in a and Path(c['cwd']).resolve() == V.resolve(),
       'полная сессия: режим auto без списка, своя сессия, папка — workspace_cwd')
    deny = ' '.join(a[a.index('--disallowedTools') + 1:])
    ok('workspace.py' in deny and 'workspace_app/**' in deny, 'правка оболочки и чата запрещена модели')
    ok('[экран пульта: Сегодня · workspace/today.md]' in last_ask(), 'модель знает, что открыто у человека')
    s = state(sid)
    ok([p['id'] for p in s['pages']] == ['today', 'ideas'], 'новая страница в меню, по order')
    code, d = data('ideas', limit=3)
    ok(code == 200 and d['items'] == [1, 2] and d['params']['limit'] == 3, 'своё представление: процесс, параметры блока в stdin, JSON')
    ok(req(f'{PAGES}/views/ideas.js')[0] == 200 and req(f'{PAGES}/views/ideas.py')[0] == 404, 'отрисовка своего представления отдаётся, его код — нет')
    ok(s['versions'][0]['title'] == 'сделай страницу идеи' and 'other.md' not in g('show', '--stat', '--format=', 'HEAD')
       and 'A\tother.md' in g('diff', '--cached', '--name-status'), 'версия — коммит только папки страниц; чужое подготовленное ждёт')
    m = s['session']['messages'][-1]
    ok(m['activity'][0] == {'kind': 'summary', 'text': 'Public summary'} and 'hidden-token' not in str(m)
       and len(m['activity']) == 4, 'Claude saves display summaries and one row per tool, excluding private fields')
    ok('записано — workspace/ideas.md' in m['steps'] and 'workspace/views/ideas.py' in m['graph']['wrote'] and m.get('rev'),
       f'под ответом — что записано (граф хода) и номер версии ({m.get("graph", {}).get("wrote")}, {m.get("steps", "")[-120:]!r})')
    ok(s['session']['context'] == 32050 and s['session']['window'] == 1000000 and s['session']['ttl'] == 3600, 'тёплый контекст — из ответа модели')

    print('Опоздавшее сообщение и повтор (9.11)')
    n = len(calls())
    code, body, _ = post('/api/chat', {'sid': sid, 'text': 'застряло в сети', 'mid': 'm-late', 'at': (time.time() - 60) * 1000})
    ok(code == 409 and json.loads(body).get('late') and 'опоздало' in json.loads(body)['error'] and len(calls()) == n and not state()['busy'],
       'опоздавшее больше чем на 30 с — отказ с объяснением, хода нет')
    code, _, _ = post('/api/chat', {'sid': sid, 'text': 'вовремя', 'mid': 'm-1', 'at': time.time() * 1000})
    ok(code == 200 and wait_idle() and len(calls()) == n + 1, 'своевременное с меткой — ход')
    code, body, _ = post('/api/chat', {'sid': sid, 'text': 'вовремя', 'mid': 'm-1', 'at': time.time() * 1000})
    ok(code == 409 and json.loads(body).get('repeat') and len(calls()) == n + 1, 'повтор принятой метки — отказ, второго хода нет')
    rows = [json.loads(x) for x in (W / 'chat-log.jsonl').read_text(encoding='utf-8').splitlines()]
    ok([(r['mid'], r['verdict']) for r in rows[-3:]] == [('m-late', 'отказ'), ('m-1', 'принято'), ('m-1', 'отказ')]
       and all(r['sent'] and r['came'] for r in rows[-3:]) and 'вовремя' not in (W / 'chat-log.jsonl').read_text(encoding='utf-8'),
       'журнал: метка, время отправки и прихода, решение — без текста сообщения')

    print('Сломанное и откат')
    post('/api/chat', {'sid': sid, 'text': 'сломай'})
    wait_idle()
    s = state(sid)
    ok(any('bad.py, строка 1' in x for x in s['problems']) and 'не сохранены' in s['session']['messages'][-1].get('note', ''),
       'сломанное своё представление видно и версией не сохранено')
    ok('--resume' in calls()[-1]['argv'], 'второй ход — продолжение той же сессии')
    post('/api/chat', {'sid': sid, 'text': 'почини'})
    wait_idle()
    ok('не прошли проверку' in last_ask() and 'bad.py' in last_ask(), 'модель узнаёт о поломке в начале следующего хода')
    w(V / 'workspace' / 'views' / 'boom.py', 'raise SystemExit("упал")\n')
    w(V / 'workspace' / 'views' / 'boom.js', '')
    code, d = data('boom')
    ok(code == 409 and 'упало' in d.get('error', ''), 'упавшее представление — ошибка блока, сервер жив')
    (V / 'workspace' / 'views' / 'boom.py').unlink()
    (V / 'workspace' / 'views' / 'boom.js').unlink()
    s = state(sid)
    code, _, _ = post('/api/rollback', {'rev': s['versions'][-1]['rev']})
    s = state(sid)
    ok(code == 200 and [p['id'] for p in s['pages']] == ['today'] and not (V / 'workspace' / 'ideas.md').exists(), 'откат к «началу»: страница ушла, новая версия')
    ok(post('/api/rollback', {'rev': 'deadbee'})[0] == 409, 'откат к несуществующей версии — отказ')
    code, body, _ = post('/api/action', {'name': 'refresh-server'})
    ok(code == 409 and 'stats_url' in json.loads(body)['error'], '«обновить» без адреса статистики — понятный отказ')

    print('«Обновить» — без модели и без перезагрузки страниц')

    class Stats(BaseHTTPRequestHandler):                # подставной сервис статистики
        def do_GET(self):
            b = b'{}'
            self.send_response(200)
            self.send_header('Content-Length', str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def log_message(self, *a):
            pass
    st = HTTPServer(('127.0.0.1', 0), Stats)
    threading.Thread(target=st.serve_forever, daemon=True).start()
    w(V / 'lifeos.yaml', f'owner: Проверка\ncollectors: [alpha = Альфа, beta, gamma]\nstats_url: http://127.0.0.1:{st.server_port}\n')
    w(V / '.obsidian' / 'plugins' / 'lifeos-chat' / 'data.json', '{"statsToken": "t"}')
    seen = []

    def listen():
        try:
            with urllib.request.urlopen(SHELL + '/api/events', timeout=8) as r:
                for line in r:
                    seen.append(line.decode().strip())
        except OSError:
            pass
    threading.Thread(target=listen, daemon=True).start()
    time.sleep(0.5)
    n = len(calls())
    code, body, _ = post('/api/action', {'name': 'refresh-server'})
    time.sleep(0.5)
    ok(code == 200 and (V / 'server' / 'snapshot.json').exists() and len(calls()) == n, '«обновить»: снимок сервера записан, модель не звали')
    ok('event: data' in seen and 'event: pages' not in seen, 'после «обновить» — событие данных, а не перезагрузка страниц')
    p = subprocess.run([sys.executable, '-c', 'import workspace; h = workspace.Hub(); q = h.add(); live = h.alive(q)\n'
                        'for _ in range(2001): h.send("chat", {})\nprint(live, h.alive(q))'],
                       cwd=HERE, env=env, capture_output=True, text=True, encoding='utf-8')
    ok(p.stdout.split() == ['True', 'False'], 'поток событий: переполненная очередь мертва — оболочка закроет поток, браузер переподключится (иначе «думает» вечно)')
    p = subprocess.run([sys.executable, '-c', 'import json, workspace as w; got = []; say = lambda k, d: got.append(d) if k == "pages" else None\n'
                        'w.dirty, w.problems_now, w.commit = (lambda: True), (lambda: []), (lambda m: "r")\nw.after_turn("нет", "x", say)\n'
                        'w.dirty = lambda: False\nw.after_turn("нет", "x", say)\nprint(json.dumps(got))'],
                       cwd=HERE, env=env, capture_output=True, text=True, encoding='utf-8')
    ok(p.stdout.strip() == '[{"reload": true}, {}]', 'ход поменял страницы — вкладки перезагружаются (новый JS представления); без правок — на месте')
    p = subprocess.run([sys.executable, str(HERE / 'workspace.py'), 'refresh', 'server'], env=env, capture_output=True, text=True, encoding='utf-8')
    ok(p.returncode == 0 and 'обновлены' in p.stdout, 'lifeos workspace refresh server — то же из командной строки (для модели по просьбе)')
    p = subprocess.run([sys.executable, str(HERE / 'workspace.py'), 'refresh'], env=env, capture_output=True, text=True, encoding='utf-8')
    ok(p.returncode == 2, 'refresh без «что обновить» — отказ')
    st.shutdown()
    w(V / 'lifeos.yaml', 'owner: Проверка\ncollectors: [alpha = Альфа, beta, gamma]\n')

    print('Настройки: интеграции')
    code, d = jget(SHELL + '/api/integrations')
    ids = [x['id'] for x in d.get('items', [])]
    ok(code == 200 and {'mail', 'stats', 'calendar', 'mp', 'wordstat', 'metrics'} <= set(ids), 'интеграции — список пульта и недостающие: сервер, календари, маркетплейсы, Вордстат, Метрика')
    code, body, _ = post('/api/integrations', {'item': 'stats', 'values': {'stats-token': 'SEKRET-123', 'stats_url': 'https://s.example.ru'}})
    tok = TMP / 'conf' / 'stats-token'
    f = next((x for x in json.loads(body)['items'] if x['id'] == 'stats'), {}) if code == 200 else {}
    ok(code == 200 and tok.read_text(encoding='utf-8').strip() == 'SEKRET-123' and mode600(tok) and 'SEKRET' not in body
       and any(x.get('kind') == 'secret' and x['set'] for x in f.get('fields', [])) and 'stats_url: https://s.example.ru' in (V / 'lifeos.yaml').read_text(encoding='utf-8'),
       'секрет — файлом 600 в папке ключей, в ответе только «задан»; адрес — в lifeos.yaml')
    ok('SEKRET' not in jget(SHELL + '/api/integrations')[1].__repr__() and 'SEKRET' not in json.dumps(state()), 'значение секрета сервер не отдаёт')
    ok(post('/api/integrations', {'item': 'stats', 'values': {'dash_intake': 'yes'}})[0] == 409, 'ключ не из списка подключения — отказ')
    ok(req(SHELL + '/api/integrations', {'item': 'stats', 'values': {}})[0] == 403, 'запись настроек — только со страницы оболочки')
    tabs = {x['id']: x.get('tab') for x in jget(SHELL + '/api/integrations')[1].get('items', [])}
    ok(tabs.get('site') == tabs.get('metrics') == tabs.get('stats') == 'site' and tabs.get('model') == 'models' and tabs.get('mail') == 'integrations',
       'подключения — по вкладкам: сайт (адрес, метрики, снимок сервера), модели (по ключу), остальное — интеграции')
    code, body, _ = post('/api/integrations', {'item': 'site', 'values': {'site_host': 'shop.example.ru', 'metrika_counter': '12345678',
                                                                          'site_links': 'Вебмастер = https://webmaster.yandex.ru\n\nМетрика = https://metrika.yandex.ru/x?id=1\n'}})
    y = (V / 'lifeos.yaml').read_text(encoding='utf-8')
    f = {x['key']: x for x in next((i for i in json.loads(body)['items'] if i['id'] == 'site'), {}).get('fields', [])} if code == 200 else {}
    ok(code == 200 and 'site_host: shop.example.ru' in y and 'metrika_counter: 12345678' in y
       and 'site_links: [Вебмастер = https://webmaster.yandex.ru, Метрика = https://metrika.yandex.ru/x?id=1]' in y
       and f.get('site_links', {}).get('value') == 'Вебмастер = https://webmaster.yandex.ru\nМетрика = https://metrika.yandex.ru/x?id=1',
       'сайт: адрес и счётчик — строкой, ссылки — списком lifeos.yaml, на странице — по строке')
    ok(post('/api/integrations', {'item': 'site', 'values': {'site_links': 'просто текст'}})[0] == 409
       and post('/api/integrations', {'item': 'site', 'values': {'site_links': 'a = https://x.ru, b = https://y.ru'}})[0] == 409
       and post('/api/integrations', {'item': 'site', 'values': {'metrika_counter': 'abc'}})[0] == 409
       and 'site_links: [Вебмастер' in (V / 'lifeos.yaml').read_text(encoding='utf-8'), 'сайт: ссылка не «подпись = адрес», запятая, счётчик не числом — отказ, прежнее цело')
    ok(post('/api/integrations', {'item': 'site', 'values': {'site_links': ''}})[0] == 200 and 'site_links' not in (V / 'lifeos.yaml').read_text(encoding='utf-8'),
       'сайт: пустые ссылки — строка уходит из lifeos.yaml')
    w(V / 'lifeos.yaml', 'owner: Проверка\ncollectors: [alpha = Альфа, beta, gamma]\n')

    print('Соцсети: сети и контент-план')
    soon = (datetime.datetime.now() + datetime.timedelta(days=2)).strftime('%Y-%m-%d %H:%M')
    w(V / '.lifeos' / 'state' / 'social' / 'vk.json', json.dumps({'fetched': '2026-11-10 09:00', 'net': 'vk', 'account': 'Клуб', 'errors': {}, 'posts': [
        {'id': '1', 'timestamp': '2026-11-01T10:00:00', 'text': 'первый', 'permalink': 'https://vk.com/wall-1_1', 'stats': {'views': 100, 'likes': 3}},
        {'id': '2', 'timestamp': '2026-11-09T10:00:00', 'text': 'второй пост', 'permalink': 'https://vk.com/wall-1_2', 'stats': {'views': 300}}]}))
    w(V / '.lifeos' / 'state' / 'threads.json', json.dumps({'fetched': '2026-11-10 09:00', 'username': 'me', 'posts': []}))
    w(V / 'posts' / 'Анонс.md', f'---\npublish: {soon}\nnetworks: [vk]\nimage: \n# своё\ntags:\n  - анонс\n---\nТекст анонса.\n')
    w(V / 'posts' / 'Идея.md', '---\nnetworks: []\n---\nПредложенный пост.\n')
    w(V / 'posts' / 'Ушёл.md', f'---\npublish: {soon}\nnetworks: [vk]\npublished_vk: https://vk.com/wall-1_9\n---\nУже вышел.\n')
    w(V / 'posts' / 'published' / 'Старый.md', '---\npublish: 2026-10-01 10:00\nnetworks: [vk]\npublished_vk: https://vk.com/wall-1_5\n---\nСтарый пост.\n')
    m = state().get('social') or {}
    ok(m.get('on') and [n['id'] for n in m.get('nets', [])] == ['threads', 'vk'], 'меню: раздел «Соцсети» и сети с выгрузкой')
    code, d = jget(f'{PAGES}/api/social')
    vk = next((n for n in d.get('nets', []) if n['id'] == 'vk'), {})
    pl = d.get('posts', {})
    ok(code == 200 and vk.get('count') == 2 and vk.get('median') == 200 and vk['last']['text'] == 'второй пост' and vk['top'][0]['stats']['views'] == 300
       and vk.get('followers') is None and not vk.get('ready'), 'сеть: постов, медиана, последний и лучшие — из выгрузки; подписчиков нет — пусто')
    ok([c['name'] for c in pl.get('approved', [])] == ['Анонс', 'Ушёл'] and [c['name'] for c in pl.get('proposed', [])] == ['Идея']
       and [c['name'] for c in pl.get('published', [])] == ['Старый'] and pl['approved'][1]['out'].get('vk', '').startswith('https://'),
       'контент-план: одобренные — со временем, предложенные — черновики, вышедшие — из published/')
    ok(req(f'{PAGES}/api/post/set', {'path': 'posts/Идея.md'}, {'X-Workspace': '1', 'Origin': PAGES})[0] in (404, 501)
       and req(SHELL + '/api/post/set', {'path': 'posts/Идея.md'})[0] == 403, 'правка поста — только с оболочки')
    idea = next(c for c in pl['proposed'] if c['name'] == 'Идея')
    code, body, _ = post('/api/post/set', {'path': idea['path'], 'rev': idea['rev'], 'change': {'publish': soon.replace(' ', 'T'), 'networks': ['vk', 'threads']}})
    t = (V / 'posts' / 'Идея.md').read_text(encoding='utf-8')
    ok(code == 200 and t == f'---\nnetworks: [threads, vk]\npublish: {soon}\n---\nПредложенный пост.\n', 'одобрить: время и сети — в шапку, текст как был')
    an = next(c for c in pl['approved'] if c['name'] == 'Анонс')
    code, body, _ = post('/api/post/set', {'path': an['path'], 'rev': an['rev'], 'change': {'publish': ''}})
    t = (V / 'posts' / 'Анонс.md').read_text(encoding='utf-8')
    ok(code == 200 and t == '---\nnetworks: [vk]\nimage: \n# своё\ntags:\n  - анонс\n---\nТекст анонса.\n', 'снять с плана: строка publish уходит, остальное байт в байт')
    rev = json.loads(body).get('rev', '')
    past = (datetime.datetime.now() - datetime.timedelta(days=3)).strftime('%Y-%m-%d %H:%M')
    bad = [post('/api/post/set', {'path': an['path'], 'rev': rev, 'change': ch})[0] for ch in (
        {'publish': 'завтра'}, {'publish': past}, {'networks': ['vk', 'facebook']}, {'networks': ['vk', 'vk']}, {'text': 'x'}, {})]
    ok(bad == [409] * 6 and (V / 'posts' / 'Анонс.md').read_text(encoding='utf-8') == t, 'время не датой, прошедшее, чужая сеть, повтор, другой ключ — отказ')
    gone = next(c for c in pl['approved'] if c['name'] == 'Ушёл')
    ok(post('/api/post/set', {'path': an['path'], 'rev': an['rev'], 'change': {'publish': soon}})[0] == 409, 'пост менялся с открытия — отказ')
    ok(post('/api/post/set', {'path': gone['path'], 'rev': gone['rev'], 'change': {'publish': soon}})[0] == 409
       and post('/api/post/set', {'path': 'posts/published/Старый.md', 'rev': '0', 'change': {'publish': soon}})[0] == 409
       and post('/api/post/set', {'path': 'knowledge/ideas/bot.md', 'rev': '0', 'change': {'publish': soon}})[0] == 409,
       'вышедший пост и заметка не из папки постов — отказ')
    code, body, _ = post('/api/post/new', {})
    np = json.loads(body).get('path', '') if code == 200 else ''
    code2, body2, _ = post('/api/post/new', {})
    ok(code == 200 and np.startswith('posts/Пост ') and (V / np).read_text(encoding='utf-8') == '---\nnetworks: []\n---\n\n'
       and json.loads(body2).get('path') != np, 'новый пост — пустой черновик в папке постов, второй — под другим именем')
    shutil.rmtree(V / 'posts')                          # дальше — без соцсетей: дайджест не должен видеть их раздел
    for f in ('social/vk.json', 'threads.json'):
        (V / '.lifeos' / 'state' / f).unlink()

    print('Модель, вложения, режим с подтверждением')
    ok(post('/api/prefs', {'model': 'gpt'})[0] == 409, 'модель не из списка — отказ')
    code, body, _ = post('/api/prefs', {'model': 'sonnet', 'confirm': True})
    ok(code == 200 and state()['prefs'] == {'provider': 'claude', 'model': 'sonnet', 'confirm': True}, 'модель и режим сохраняются')
    code, body, _ = req(SHELL + '/api/upload?name=' + urllib.parse.quote('../../чек.txt'), b'hello', {'X-Workspace': '1', 'Origin': SHELL})
    up = json.loads(body).get('path', '')
    ok(code == 200 and Path(up).parent.parent == (W / 'uploads').resolve() and Path(up).name == 'чек.txt' and Path(up).read_bytes() == b'hello',
       'вложение — в папку вложений оболочки, имя без пути')
    png = (HERE / 'workspace_app/static/icons/icon-192.png').read_bytes()
    code, body, _ = post('/api/upload?name=picture.png', png)
    photo = json.loads(body)['path']
    ok(code == 200 and json.loads(body)['image'], 'Raster attachment supports a preview')
    code, _, hdr = post('/api/chat-image', {'path': photo})
    ok(code == 200 and hdr['Content-Type'] == 'image/png' and hdr['Cache-Control'] == 'no-store', 'Private attachment preview')
    (V / 'sample image.png').write_bytes(png)
    (V / '.hidden.png').write_bytes(png)
    (TMP / 'outside.png').write_bytes(png)
    (V / 'fake.png').write_bytes(b'<svg/>')
    ok(post('/api/chat-image', {'path': 'sample image.png'})[0] == 200, 'Visible vault image')
    ok(req(SHELL + '/api/chat-image', {'path': photo})[0] == 403
       and post('/api/chat-image', {'path': photo}, Origin=PAGES)[0] == 403, 'Preview requires the shell guard')
    for path in ('../outside.png', str(TMP / 'outside.png'), '.hidden.png', 'fake.png', 'fake.svg', 'file.txt', 'x\0.png'):
        ok(post('/api/chat-image', {'path': path})[0] == 404, 'Reject unsafe image path ' + repr(path))
    if os.name != 'nt':
        (V / 'alias.png').symlink_to(V / '.hidden.png')
        ok(post('/api/chat-image', {'path': 'alias.png'})[0] == 404, 'Reject links to hidden files')
    ok(post('/api/chat', {'sid': sid, 'text': 'x', 'files': [str(V / 'other.md')]})[0] == 409, 'вложение не из папки вложений — отказ')
    ok(req(SHELL + '/api/permission/ask', {'tool': 'Bash', 'input': {}}, {'X-Workspace-Key': 'wrong'})[0] == 403, 'мост подтверждений без своего ключа — отказ')
    for answer in (True, False):
        n = len(calls())
        post('/api/chat', {'sid': sid, 'text': 'спроси', 'files': [up]})
        asks = []
        for _ in range(100):
            asks = state(sid).get('asks') or []
            if asks:
                break
            time.sleep(0.1)
        ok(asks and 'удалить x' in asks[0]['what'] and asks[0]['sid'] == sid, 'модель спрашивает — вопрос виден в оболочке, ход ждёт')
        if asks:
            post('/api/permission/answer', {'id': asks[0]['id'], 'allow': answer})
        wait_idle(20)
        last = state(sid)['session']['messages'][-1]['text']
        ok(('решение: allow' if answer else 'решение: deny') in last and 'инструмент approve' in last,
           'ответ человека доходит до модели: ' + ('разрешил' if answer else 'отклонил'))
    a = calls()[-1]['argv']
    ok(a[a.index('--permission-mode') + 1] == 'manual' and '--permission-prompt-tool' in a and a[a.index('--model') + 1] == 'sonnet'
       and up in last_ask(), 'запуск: режим manual, инструмент подтверждения, выбранная модель, путь вложения — модели')
    ok(state()['limits'].get('five_hour', {}).get('status') == 'allowed', 'лимит подписки из хода — в состоянии оболочки')
    post('/api/prefs', {'model': '', 'confirm': False})
    post('/api/chat', {'sid': sid, 'text': 'привет'})
    wait_idle(10)
    a = calls()[-1]['argv']
    ok(a[a.index('--permission-mode') + 1] == 'auto' and '--permission-prompt-tool' not in a and '--model' not in a, 'режим «авто» — как раньше')
    st0 = state()
    ok([m[0] for m in st0['models']] == ['', 'fable', 'opus', 'sonnet', 'haiku'] and st0['model_menu']['default'] == '',
       'меню моделей не задано — все модели, «по умолчанию» — как решит Claude Code')
    post('/api/prefs', {'model': 'haiku'})
    code, body, _ = post('/api/settings', {'models': {'menu': ['sonnet', 'opus'], 'default': 'opus'}})
    st1 = state()
    ok(code == 200 and [m[0] for m in st1['models']] == ['', 'sonnet', 'opus'] and st1['models'][0][1] == 'по умолчанию · Opus'
       and st1['prefs']['model'] == '' and st1['schedule']['every'] == st0['schedule']['every'],
       'меню моделей: порядок и видимость из настроек; убранная выбранная — «по умолчанию»; расписание не тронуто')
    ok(post('/api/prefs', {'model': 'haiku'})[0] == 409 and post('/api/prefs', {'model': 'sonnet'})[0] == 200, 'модель не из меню — отказ, из меню — да')
    post('/api/prefs', {'model': ''})
    post('/api/chat', {'sid': sid, 'text': 'привет'})
    wait_idle(10)
    a = calls()[-1]['argv']
    ok('--model' in a and a[a.index('--model') + 1] == 'opus', '«по умолчанию» с выбранной моделью — запуск с ней')
    ok(post('/api/settings', {'models': {'menu': ['opus', 'opus']}})[0] == 409 and post('/api/settings', {'models': {'menu': ['gpt']}})[0] == 409
       and post('/api/settings', {'models': {'menu': ['opus'], 'default': 'gpt'}})[0] == 409, 'меню моделей: повтор, чужая модель — отказ')
    post('/api/settings', {'models': {'menu': ['fable', 'opus', 'sonnet', 'haiku'], 'default': ''}})

    print('Ход Codex: проверка страниц, версия, песочница, телеметрия (24.11)')
    ok(post('/api/prefs', {'provider': 'codex'})[0] == 200, 'провайдер — Codex')
    csid = json.loads(post('/api/new', {})[1])['session']['id']
    code, _, _ = post('/api/chat', {'sid': csid, 'text': 'страница от codex'})
    ok(code == 200 and wait_idle(), 'ход Codex принят и закончился')
    st = state(csid)
    m = st['session']['messages'][-1]
    ok(m['activity'][0] == {'kind': 'summary', 'text': 'думаю'} and 'codex.md' in m['activity'][-1]['text']
       and len(m['activity']) == 3 and 'hidden-token' not in str(m), 'Codex summary and tools survive reload without duplicates')
    ok(m['text'] == 'Готово от Codex' and m.get('rev') and st['versions'][0]['title'] == 'страница от codex',
       'после хода Codex — проверка страниц и версия, как у Claude')
    ok('codex' in [p['id'] for p in st['pages']], 'страница Codex — в меню')
    c1 = [json.loads(x) for x in CODEX_LOG.read_text(encoding='utf-8').splitlines()]
    a = c1[-1]['argv']
    ok('model_reasoning_summary="detailed"' in a, 'Request detailed Codex display summaries')
    ok(a[:3] == ['-s', 'workspace-write', 'exec'] and Path(c1[-1]['cwd']).resolve() == V.resolve(), 'новый ход — песочница workspace-write, папка — workspace_cwd')
    # Windows reports the NUL device as a tty; what matters is that nothing is read from it
    ok((os.name == 'nt' or not c1[-1]['stdin_tty']) and c1[-1]['stdin'] == '', f'stdin закрыт: Codex не ждёт ввода ({c1[-1]["stdin_tty"]}, {c1[-1]["stdin"]!r})')
    post('/api/chat', {'sid': csid, 'text': 'допиши codex', 'files': [photo, up]})
    wait_idle()
    a = [json.loads(x) for x in CODEX_LOG.read_text(encoding='utf-8').splitlines()][-1]['argv']
    ok('model_reasoning_summary="detailed"' in a, 'Keep summaries on resume')
    ok(a.count('--image') == 1 and a[a.index('--image') + 1] == photo, 'Only attach the image to Codex')
    ok(state(csid)['session']['messages'][-2]['images'] == [photo], 'Only raster uploads have previews in history')
    ok(a[:3] == ['exec', 'resume', 'thr-1'] and 'sandbox_mode="workspace-write"' in a, 'продолжение — тот же тред и закреплённая песочница')
    ok(state(csid)['session']['messages'][-1].get('rev'), 'правка продолжения — новой версией')
    ok(state(csid)['session']['context'] == 40200, 'контекст Codex: вход уже с кэшем, без двойного счёта')
    rep = json.loads(req(SHELL + '/api/automations', headers={'X-Workspace': '1'})[1])
    cx = rep['providers'].get('codex') or {}
    ok(cx.get('turns') == 2 and cx.get('in_per_turn') == 40000, 'телеметрия: два хода Codex с расходом')
    ev = [json.loads(x) for x in (W / 'automation-events.jsonl').read_text(encoding='utf-8').splitlines() if '"codex"' in x]
    ok(ev and ev[-1]['actions'] == ['command:lifeos note task', 'write'] and ev[-1]['wrote'], 'телеметрия: команда без аргумента, запись видна')
    post('/api/prefs', {'provider': 'claude'})

    print('Стоп и разговоры')
    post('/api/chat', {'sid': sid, 'text': 'долго'})
    time.sleep(0.6)
    ok(post('/api/chat', {'sid': sid, 'text': 'ещё'})[0] == 409, 'пока модель отвечает, второе сообщение — отказ')
    ok(json.loads(post('/api/stop', {})[1])['stopped'] and wait_idle(10), 'стоп останавливает ход')
    ok(state(sid)['session']['messages'][-1].get('error') == 'остановлено', f'в разговоре — «остановлено» ({state(sid)["session"]["messages"][-1].get("error")!r})')
    ok(post('/api/chat', {'sid': 'нет-такого', 'text': 'x'})[0] == 409, 'чужой разговор — отказ')

    print('Разговоры параллельно')
    side = json.loads(post('/api/new', {})[1])['session']['id']
    vers = len(state()['versions'])
    post('/api/chat', {'sid': sid, 'text': 'долго'})
    time.sleep(0.6)
    code, _, _ = post('/api/chat', {'sid': side, 'text': 'черновик'})
    end = time.time() + 15
    while time.time() < end and side in state()['busy']:
        time.sleep(0.2)
    st = state(side)
    ok(code == 200 and st['busy'] == [sid] and st['session']['messages'][-1]['text'].startswith('Готово'),
       'второй разговор отвечает, пока первый ещё думает')
    ok(len(st['versions']) == vers and (V / 'workspace' / 'plan.md').exists(),
       'страницы второго записаны, но версии нет: первый ход ещё идёт')
    ok(json.loads(post('/api/stop', {'sid': side})[1])['stopped'] is False and state()['busy'] == [sid], '«Стоп» чужого разговора идущий не трогает')
    ok(json.loads(post('/api/stop', {'sid': sid})[1])['stopped'] and wait_idle(10), '«Стоп» своего разговора — останавливает')
    st = state()
    ok(len(st['versions']) == vers + 1 and 'workspace/plan.md' in g('show', '--stat', '--format=', 'HEAD'),
       'версию сделал ход, закончившийся последним, — с правками обоих')
    ok(state()['chat_view'] == 'tabs', 'вид чата по умолчанию — вкладки')

    print('Дайджест — с подтверждением')
    n = len(calls())
    code, body, _ = post('/api/chat', {'sid': sid, 'text': 'дайджест'})
    d = json.loads(body)
    ok(code == 200 and d.get('confirm') == 'digest' and len(calls()) == n
       and [(x['name'], x['title']) for x in d['sections']] == [('alpha', 'Альфа'), ('beta', 'beta'), ('gamma', 'gamma')],
       'просьба о дайджесте не уходит модели, а возвращает галочки подключённых источников `lifeos collect` с подписями')
    ok(post('/api/digest', {'sid': sid, 'sections': []})[0] == 409, 'без разделов — отказ')
    post('/api/digest', {'sid': sid, 'sections': ['alpha', 'beta', 'нет-такого']})
    wait_idle()
    ok('collect alpha beta --json --progress' in last_ask() and 'нет-такого' not in last_ask(), 'подтверждённый дайджест: модели — только отмеченные')
    ok(state(sid)['session']['messages'][-2]['text'] == 'Дайджест: Альфа, beta', 'в разговоре — какие разделы выбраны')
    a = calls()[-1]['argv']
    runs = sorted((W / 'digests').glob('*.json'))
    ok('уже отработали' in last_ask() and runs and str(runs[-1]) in last_ask() and a[a.index('--add-dir') + 1] == str(W / 'digests'),
       'сборщики — до модели: модели путь к их JSON и доступ к его папке, сама она `lifeos collect` не запускает')
    got = json.loads(runs[-1].read_text(encoding='utf-8')) if runs else {}
    ok([(r['name'], r['ok'], (r['data'] or {}).get('lines')) for r in got.get('sources', [])]
       == [('alpha', True, ['alpha fact']), ('beta', True, ['beta fact'])] and mode600(runs[-1]) and V not in runs[-1].parents,
       'JSON сборщиков — вне хранилища, файл 600 (в нём переписка)')

    print('Дайджест в фоне: идущий подхватывается, второй не запускается')
    ok(state()['digest'] is None, 'дайджеста нет — в состоянии пусто')
    (TMP / 'slow-digest').write_text('1', encoding='utf-8', newline='\n')
    other = json.loads(post('/api/new', {})[1])['session']['id']
    post('/api/digest', {'sid': sid, 'sections': ['alpha']})
    end = time.time() + 20
    while time.time() < end and (state().get('digest') or {}).get('status') != 'модель разбирает сводку':
        time.sleep(0.2)
    dg = state()['digest']
    ok(dg and dg['sid'] == sid and dg['status'] == 'модель разбирает сводку', 'идущий дайджест виден в состоянии: разговор и что сейчас')
    n = len(calls())
    code, body, _ = post('/api/digest', {'sid': other, 'sections': ['alpha']})
    ok(code == 200 and json.loads(body).get('attach') == sid and len(calls()) == n, '«Дайджест» ещё раз — открыть идущий, второй не запущен')
    code, body, _ = post('/api/chat', {'sid': other, 'text': 'дайджест', 'mid': 'm-dg', 'at': time.time() * 1000})
    ok(code == 200 and json.loads(body).get('attach') == sid, 'просьба о дайджесте в чате, пока он идёт, — тоже его разговор')
    (TMP / 'slow-digest').unlink()
    post('/api/stop', {})
    wait_idle(10)
    ok(state()['digest'] is None, 'ход кончился — дайджеста в состоянии нет')

    print('Дайджест по расписанию')
    ok(post('/api/settings', {'every': 5})[0] == 409 and post('/api/settings', {'every': 2, 'from': 20, 'to': 8})[0] == 409, 'неверный период или часы — отказ')
    code, _, _ = post('/api/settings', {'every': 2, 'from': 8, 'to': 22, 'sections': ['alpha']})
    ok(code == 200 and state()['schedule']['sections'] == ['alpha'], 'расписание сохраняется')
    post('/api/schedule/run', {})
    wait_idle()
    s = state(sid)
    ok(any(x['title'].startswith('Дайджест по расписанию') for x in s['sessions']) and 'collect alpha --json' in last_ask()
       and 'человек сейчас не смотрит' in last_ask() and s['schedule']['last'] > time.time() - 60, 'прогон по расписанию — отдельным разговором, разделы расписания')
    post('/api/settings', {'every': 0})
    p = subprocess.run([sys.executable, '-c', textwrap.dedent('''
        import datetime, time, workspace as ws
        at = lambda h: datetime.datetime(2026, 11, 3, h, 30)
        base = {'every': 2, 'from': 9, 'to': 21, 'sections': None}
        print(ws.due({**base, 'last': 0}, at(10)), ws.due({**base, 'last': 0}, at(8)), ws.due({**base, 'last': 0}, at(21)),
              ws.due({**base, 'last': time.time() - 3600}, at(10)), ws.due({**base, 'last': time.time() - 7200}, at(10)),
              ws.due({**base, 'every': 0, 'last': 0}, at(10)))
    ''')], cwd=HERE, env=env, capture_output=True, text=True, encoding='utf-8')
    ok(p.stdout.split() == ['True', 'False', 'False', 'False', 'True', 'False'], 'срок прогона: в заданные часы, не раньше периода, выключенное не идёт'
       + (f' ({p.stderr[-200:]})' if p.returncode else ''))

    print('Вход извне')
    import workspace_auth as wa
    R = {'Host': 'os.test', 'X-Forwarded-For': '203.0.113.7', 'X-Real-IP': '203.0.113.7', 'X-Lifeos-Remote': '1'}
    RP = {**R, 'Host': 'os-pages.test'}
    RO = {**R, 'X-Workspace': '1', 'Origin': 'https://os.test'}
    code, body, _ = req(SHELL + '/', headers=R)
    ok(code == 403 and 'не настроен' in body, 'вход не настроен — извне не пускает вовсе')
    store = wa.Store(TMP / 'conf', W)
    secret = 'JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP'
    store.set_login('правильный пароль 2026', secret)
    ok(mode600((TMP / 'conf' / 'workspace' / 'login.json')) and 'правильный' not in (TMP / 'conf' / 'workspace' / 'login.json').read_text(encoding='utf-8'),
       'пароль — только хеш, файл 600')
    ok(req(SHELL + '/', headers={**R, 'Host': 'evil.test'})[0] == 403, 'чужое имя извне — отказ')
    code, _, h = raw(SHELL + '/', headers=R)
    ok(code == 302 and h.get('Location') == '/login', 'без входа — на страницу входа')
    ok(req(SHELL + '/login', headers=R)[0] == 200 and req(SHELL + '/app/shell.css', headers=R)[0] == 200, 'страница входа и вид — без входа')
    for path in ('/api/state', '/api/integrations', '/api/auth', '/api/events'):
        ok(req(SHELL + path, headers=R)[0] == 401, f'{path} без входа — 401')
    ok(req(SHELL + '/api/chat', {'sid': sid, 'text': 'x'}, RO)[0] == 401, 'сообщение в чат без входа — 401')
    ok(req(SHELL + '/sw.js', headers=R)[0] == 200, 'сервис-воркер — без входа, как вид оболочки: данных в нём нет')
    ok(req(SHELL + '/api/note/new', {'text': 'x'}, RO)[0] == 401 and req(SHELL + '/api/note?path=inbox', headers=R)[0] == 401,
       'заметки с пульта без входа — 401')
    ok(req(SHELL + '/api/permission/ask', {'tool': 'Bash', 'input': {}}, {**R, 'X-Workspace-Key': 'wrong'})[0] == 403, 'мост подтверждений извне — отказ')
    now_code = wa.totp_at(secret, int(time.time() // 30))
    ok(req(SHELL + '/api/login', {'password': 'правильный пароль 2026', 'code': now_code}, {**R, 'X-Workspace': '1'})[0] == 403,
       'вход без Origin своей страницы — отказ')
    ok(req(SHELL + '/api/login', {'password': 'неправильный пароль', 'code': now_code}, RO)[0] == 403, 'неверный пароль — отказ')
    code, body, h = req(SHELL + '/api/login', {'password': 'правильный пароль 2026', 'code': now_code}, RO)
    ck = (h.get('Set-Cookie') or '')
    ok(code == 200 and all(x in ck for x in ('HttpOnly', 'Secure', 'SameSite=Lax')), 'вход: cookie HttpOnly, Secure, SameSite=Lax (ссылка из Telegram)')
    tok = ck.split(';')[0]
    code, _, h = raw(SHELL + '/login', headers={**R, 'Cookie': tok})
    ok(code == 302 and h.get('Location') == '/', 'страница входа при живой сессии — сразу в пульт')
    code, _, h = raw(SHELL + '/', headers={**R, 'Cookie': tok, 'Sec-Fetch-Site': 'cross-site'})
    ok(code == 200, 'переход по ссылке с чужого сайта с cookie — пульт, не вход')
    ok(req(SHELL + '/api/login', {'password': 'правильный пароль 2026', 'code': now_code}, RO)[0] == 403, 'тот же код второй раз не годится')
    C = {**R, 'Cookie': tok}
    code, d = 0, {}
    code, body, h = req(SHELL + '/api/state?sid=' + sid, headers=C)
    d = json.loads(body) if code == 200 else {}
    ok(code == 200 and d.get('remote') and d.get('pages_origin') == 'https://os-pages.test', 'со входом — состояние; страницы — со своего поддомена')
    csp = h.get('Content-Security-Policy') or ''
    ok("frame-ancestors 'none'" in csp and 'frame-src https://os-pages.test' in csp and "script-src 'self'" in csp and h.get('X-Frame-Options') == 'DENY'
       and h.get('Referrer-Policy') == 'no-referrer', 'оболочка: CSP, в чужую рамку не встраивается, без Referer')
    ok(raw(SHELL + '/', headers={**C, 'Cookie': 'ws_session=fake'})[0] == 302, 'поддельная cookie — снова вход')
    code, body, _ = req(PAGES + '/api/page?id=today', headers=RP)
    ok(code == 401, 'страницы извне без своей cookie — 401')
    vh = req(PAGES + '/?page=today', headers=RP)
    ok(vh[0] == 200 and 'main.js?v=' in vh[1] and req(PAGES + '/lib/main.js', headers=RP)[0] == 200
       and req(PAGES + '/sw.js', headers=RP)[0] == 200 and req(PAGES + '/?forget', headers=RP)[0] == 200,
       'вид страницы извне — без входа (данных в нём нет): рамка открывается, не дожидаясь билета')
    ok(req(PAGES + '/api/data?view=tasks', headers=RP)[0] == 401 and req(PAGES + '/views/x.js', headers=RP)[0] == 401,
       'данные и свои представления извне — только со входом')
    t = json.loads(req(SHELL + '/api/pages-ticket', {}, {**RO, 'Cookie': tok})[1]).get('ticket', '')
    code, _, h = raw(PAGES + '/auth?t=' + t + '&next=' + urllib.parse.quote('/?page=today'), headers=RP)
    pc = (h.get('Set-Cookie') or '').split(';')[0]
    ok(code == 302 and h.get('Location') == '/?page=today' and pc.startswith('ws_pages='), 'билет оболочки → cookie страниц и переход')
    ok(req(PAGES + '/auth?t=' + t + '&next=/', headers=RP)[0] == 401, 'билет одноразовый')
    frame = req(PAGES + '/frame?page=today', headers=RP)
    ok(frame[0] == 200 and '/frame/lib/page.js?v=' in frame[1] and '/frame/lib/main.js?v=' in frame[1]
       and req(PAGES + '/frame/lib/page.js', headers=RP)[0] == 200
       and req(PAGES + '/frame/lib/../../workspace.py', headers=RP)[0] == 404
       and req(PAGES + '/frame/api/page?id=today', headers=RP)[0] == 401,
       'direct frames only expose the static library allowlist before sign-in')
    direct = json.loads(req(SHELL + '/api/pages-ticket', {}, {**RO, 'Cookie': tok})[1])['ticket'].encode()
    origin = {**RP, 'X-Workspace': '1', 'Origin': 'https://os-pages.test'}
    ok(req(PAGES + '/auth', direct, {**origin, 'Origin': 'https://else.test'})[0] == 403,
       'foreign origins cannot redeem a pages ticket')
    code, _, hs = req(PAGES + '/auth', direct, origin)
    fresh_cookie = hs.get('Set-Cookie', '')
    ok(code == 200 and 'Location' not in hs and 'HttpOnly; Secure; SameSite=Strict' in fresh_cookie and
       req(PAGES + '/api/page?id=today', headers={**RP, 'Cookie': fresh_cookie.split(';')[0]})[0] == 200,
       'an embedded page can obtain its session without navigating')
    ok(req(PAGES + '/auth', direct, origin)[0] == 401, 'page session tickets remain single-use')
    t2 = json.loads(req(SHELL + '/api/pages-ticket', {}, {**RO, 'Cookie': tok})[1]).get('ticket', '')
    ok(req(PAGES + '/auth?t=' + t2 + '&next=' + urllib.parse.quote('//evil.test/'), headers=RP)[0] == 401, 'переход на чужой адрес после билета — отказ')
    code, body, h = req(PAGES + '/api/page?id=today', headers={**RP, 'Cookie': pc})
    pcsp = h.get('Content-Security-Policy') or ''
    ok(code == 200 and 'frame-ancestors https://os.test' in pcsp and "connect-src 'self'" in pcsp, 'страницы с cookie; CSP: только в рамке оболочки, наружу не шлют')
    RN = {**R, 'Host': 'old.test:8443'}
    RNO = {**RN, 'X-Workspace': '1', 'Origin': 'https://old.test:8443', 'Cookie': tok}
    code, body, h = req(SHELL + '/api/state?sid=' + sid, headers={**RN, 'Cookie': tok})
    d = json.loads(body) if code == 200 else {}
    ok(code == 200 and d.get('pages_origin') == 'https://old-pages.test:8443'
       and 'frame-src https://old-pages.test:8443' in (h.get('Content-Security-Policy') or ''),
       'второе имя извне (с портом): пускает, страницы — своей пары')
    ok(req(SHELL + '/api/pages-ticket', {}, RNO)[0] == 200, 'второе имя: действие со своей страницы проходит')
    ok(req(SHELL + '/api/pages-ticket', {}, {**RNO, 'Origin': 'https://os.test'})[0] == 403
       and req(SHELL + '/api/pages-ticket', {}, {**RO, 'Origin': 'https://old.test:8443', 'Cookie': tok})[0] == 403,
       'действие со страницы одного имени на другом — отказ')
    code, _, h = req(PAGES + '/api/page?id=today', headers={**R, 'Host': 'old-pages.test:8443', 'Cookie': pc})
    ok(code == 200 and 'frame-ancestors https://old.test:8443' in (h.get('Content-Security-Policy') or ''),
       'страницы второго имени — только в рамке своей оболочки')
    ok(req(SHELL + '/', headers={**R, 'Host': 'old-pages.test:8443'})[0] == 403 and req(PAGES + '/?page=today', headers=RN)[0] == 403,
       'имя страниц на порту оболочки и имя оболочки на порту страниц — отказ')
    code, body, _ = req(SHELL + '/api/auth', headers=C)
    a = json.loads(body)
    ok(code == 200 and len(a['sessions']) == 1 and a['sessions'][0]['current'] and a['sessions'][0]['ip'] == '203.0.113.7', 'список входов: это устройство, адрес')
    req(SHELL + '/api/auth/revoke', {'all': True}, {**RO, 'Cookie': tok})
    ok(req(SHELL + '/api/state', headers=C)[0] == 401 and req(PAGES + '/api/page?id=today', headers={**RP, 'Cookie': pc})[0] == 401,
       '«выйти везде» закрывает и оболочку, и страницы')
    ok(req(SHELL + '/api/state')[0] == 200, 'с самого Мака — без входа, как раньше')

    # несколько входов: технический — со своими паролем и кодом, права те же; человек находится по паре
    secret2 = 'KRSXG5CTMVRXEZLUKRSXG5CTMVRXEZLU'
    try:
        store.set_login('пароль примера 2026', secret2, 'Автор')
        cyr = 'записан'
    except wa.Refuse as e:
        cyr = str(e)
    ok('латиницей' in cyr and store.users() == ['владелец'], f'новый вход кириллицей — отказ: логин набирают на телефоне ({cyr})')
    store.set_login('пароль примера 2026', secret2, 'example')
    ok(store.users() == sorted(['владелец', 'example']), 'второй вход добавлен, первый остался')
    step = int(time.time() // 30)
    ok(req(SHELL + '/api/login', {'password': 'пароль примера 2026', 'code': wa.totp_at(secret, step + 1)}, RO)[0] == 403,
       'пароль одного и код другого — отказ')
    ca = req(SHELL + '/api/login', {'password': 'пароль примера 2026', 'code': wa.totp_at(secret2, step)}, RO)
    co = req(SHELL + '/api/login', {'password': 'правильный пароль 2026', 'code': wa.totp_at(secret, step + 1)}, RO)
    ok(ca[0] == 200 and co[0] == 200, 'оба входят каждый своими паролем и кодом')
    tokA, tokO = (ca[2].get('Set-Cookie') or '').split(';')[0], (co[2].get('Set-Cookie') or '').split(';')[0]
    a = json.loads(req(SHELL + '/api/auth', headers={**R, 'Cookie': tokA})[1])
    ok(sorted(s.get('user', '') for s in a['sessions']) == sorted(['example', 'владелец']), 'список входов: видно, чей вход')
    ok(req(SHELL + '/api/state?sid=' + sid, headers={**R, 'Cookie': tokA})[0] == 200, 'у технического входа те же права')
    wrong = req(SHELL + '/api/login', {'user': 'владелец', 'password': 'пароль примера 2026', 'code': wa.totp_at(secret2, step + 1)}, RO)
    ok(wrong[0] == 403 and 'логин, пароль или код' in wrong[1], 'логин чужого входа с верными паролем и кодом — отказ, без подсказки, что не так')
    ld = req(SHELL + '/api/login', {'user': ' Example ', 'password': 'пароль примера 2026', 'code': wa.totp_at(secret2, step + 1)},
             {**RO, 'X-Lifeos-Device': 'CN=example-iphone'})
    ok(ld[0] == 200, 'логин со страницы входа (для связки ключей телефона): свой вход, регистр и пробелы не важны')
    tokD = (ld[2].get('Set-Cookie') or '').split(';')[0]
    mine = lambda extra={}: next((x for x in json.loads(req(SHELL + '/api/auth', headers={**R, 'Cookie': tokD, **extra})[1])['sessions'] if x['current']), {})
    ok(mine().get('device') == 'example-iphone', 'имя устройства из сертификата (заголовок Caddy) — в списке входов')
    bad = [v for v in ('CN=Bad Name', 'CN=x;rm', 'O=evil', 'CN=' + 'a' * 41) if mine({'X-Lifeos-Device': v}).get('device') != 'example-iphone']
    ok(not bad, 'неверное имя устройства не пишется и прежнее не затирает' + (f' ({bad})' if bad else ''))
    # новый вход: запись, карточка «Новый вход», пуш на другие устройства, бот; «это я» / «это не я» с проверкой
    import webpush as wp
    sD, sA = mine(), next((x for x in json.loads(req(SHELL + '/api/auth', headers={**R, 'Cookie': tokA})[1])['sessions'] if x['current']), {})
    RA = {**RO, 'Cookie': tokA}
    recs = json.loads((W / 'auth' / 'logins.json').read_text(encoding='utf-8'))
    ok(any(x['id'] == sD.get('id') and x['mark'] == 'new' and x['device'] == 'example-iphone' for x in recs)
       and mode600((W / 'auth' / 'logins.json')), 'новый вход записан: неотмеченный, с устройством (600)')
    cards = data('logins')[1]
    ok(any(x['id'] == sD.get('id') and 'example-iphone' in x['what'] for x in cards.get('logins', [])), 'карточка «Новый вход»: вход в списке, строкой для человека')
    ta = json.loads(req(SHELL + '/api/pages-ticket', {}, RA)[1]).get('ticket', '')
    pa = (raw(PAGES + '/auth?t=' + ta + '&next=/', headers=RP)[2].get('Set-Cookie') or '').split(';')[0]
    mineview = json.loads(req(PAGES + '/api/data?view=logins&params={}', headers={**RP, 'Cookie': pa})[1]).get('logins', [])
    ok(sD['id'] in [x['id'] for x in mineview] and sA['id'] not in [x['id'] for x in mineview],
       'вошедший свою карточку не видит — только чужие входы')
    last = json.loads(req(SHELL + '/api/push/last', headers={**R, 'Cookie': tokA})[1])
    ok(last.get('title') == 'Новый вход в пульт' and last.get('url', '').startswith('/?login='), 'пуш приходит пустым: текст — у оболочки, по cookie')
    ok(req(SHELL + '/api/push/last', headers=R)[0] == 401, 'текст пуша без входа — 401')
    box = TMP / 'bot' / 'outbox'

    def said(word):
        for _ in range(100):
            texts = [f.read_text(encoding='utf-8') for f in sorted(box.glob('*.txt'))] if box.is_dir() else []
            if any(word in t for t in texts):
                return texts
            time.sleep(0.1)
        return []
    ok(any('Новый вход в пульт' in t and 'example-iphone' in t for t in said('example-iphone')), 'новый вход — сообщение владельцу через бота')
    kp = wp.Keys(TMP / 'conf')
    pub = wp.unb64u(json.loads(req(SHELL + '/api/state', headers={**R, 'Cookie': tokA})[1]).get('push_key') or 'AA')
    jwt = wp.vapid_header(kp.private(), 'https://web.push.apple.com/x/y', 'https://os.test').split('t=')[1].split(',')[0]
    h_, b_, s_ = jwt.split('.')
    ok(pub == wp.public_bytes(kp.private()) and wp.verify(pub, f'{h_}.{b_}'.encode(), wp.unb64u(s_))
       and json.loads(wp.unb64u(b_))['aud'] == 'https://web.push.apple.com' and mode600(kp.file),
       'VAPID: ключ в состоянии оболочки, подпись ES256 сходится, aud — служба пушей, ключ 600')
    ok(wp.send(kp, 'https://evil.test/x', 'x') == 'не служба пушей', 'пуш на чужой адрес не уходит')
    ok(req(SHELL + '/api/push/subscribe', {'endpoint': 'https://evil.test/fcm.googleapis.com'}, RA)[0] == 400,
       'подписка на чужой адрес — отказ: Мак ходит только к службам пушей')
    ok(req(SHELL + '/api/push/subscribe', {'endpoint': 'https://fcm.googleapis.com/fcm/send/t1'}, RA)[0] == 200
       and mode600((W / 'auth' / 'push.json')), 'подписка этого устройства записана (600)')
    ok(store.push_targets(skip=sA['id']) == [] and store.push_targets() == ['https://fcm.googleapis.com/fcm/send/t1'],
       'пуш — на другие устройства, не тому входу, о котором он')
    one = json.loads(req(SHELL + '/api/login/one?id=' + sD['id'], headers={**R, 'Cookie': tokA})[1])
    ok(one.get('alive') and one.get('mark') == 'new' and one.get('browser') and not one.get('here'), 'вкладка входа: данные, сессия открыта')
    ok(req(SHELL + '/api/login/mark', {'id': sD['id'], 'mine': False}, {**R, 'X-Workspace': '1', 'Cookie': tokA})[0] == 403,
       'отметка — только со страницы оболочки (Origin)')
    code, body, _ = req(SHELL + '/api/login/mark', {'id': sD['id'], 'mine': False}, RA)
    r = json.loads(body) if code == 200 else {}
    c = r.get('check') or {}
    ok(code == 200 and r.get('mark') == 'not-mine' and r.get('closed') and not r.get('alive')
       and 'lifeos workspace password --user example' in (c.get('advice') or [''])[0], '«это не я»: вход закрыт, проверка с советом сменить пароль')
    ok(req(SHELL + '/api/state', headers={**R, 'Cookie': tokD})[0] == 401, '«это не я» — сессия того входа больше не пускает')
    ok(c.get('fails', 0) >= 2 and sA['id'] in [o['id'] for o in c.get('others', [])],
       'проверка: неудачные попытки из журнала, другие открытые входы того же логина')
    ok(any('это не я' in t and 'Проверка' in t and '`' not in t for t in said('это не я')), '«это не я» — итог проверки в бот')
    ok(req(SHELL + '/api/login/mark', {'id': sD['id'], 'mine': True}, RA)[0] == 409, 'вход «это не я» не подтвердить задним числом')
    ok(not any(x['id'] == sD['id'] for x in data('logins')[1].get('logins', [])), 'отмеченный вход с карточки ушёл')
    own = req(SHELL + '/api/login/mark', {'id': sA['id'], 'mine': True}, RA)
    ok(own[0] == 409 and 'другого устройства' in own[1], 'свой вход не подтвердить — только с другого устройства')
    RO2 = {**RO, 'Cookie': tokO}
    code, body, _ = req(SHELL + '/api/login/mark', {'id': sA['id'], 'mine': True}, RO2)
    r = json.loads(body) if code == 200 else {}
    ok(code == 200 and r.get('mark') == 'mine' and (r.get('by') or {}).get('user') == 'владелец' and not r.get('here'),
       '«это я» с другого входа — видно, кто подтвердил')
    ok(req(SHELL + '/api/login/mark', {'id': sA['id'], 'mine': True}, RO2)[0] == 409, 'второй раз не подтверждается')
    page = req(SHELL + '/login', headers=R)[1]
    ok('autocomplete="username"' in page and 'autocomplete="current-password"' in page, 'на странице входа — логин и пароль: телефон их запомнит')
    store.set_login('новый пароль владельца', secret)
    ok(req(SHELL + '/api/state', headers={**R, 'Cookie': tokO})[0] == 401 and req(SHELL + '/api/state', headers={**R, 'Cookie': tokA})[0] == 200,
       'смена пароля владельца закрывает только его входы')
    store.rename_user('example', 'example.tech')
    ok(store.users() == sorted(['владелец', 'example.tech']) and req(SHELL + '/api/state', headers={**R, 'Cookie': tokA})[0] == 200,
       'вход переименован: пароль, код и открытые сессии те же')
    store.rename_user('владелец', 'owner')
    ok(store.users() == sorted(['owner', 'example.tech']),
       'прежний вход владельца (кириллицей) переименовывается в латинский')
    try:
        store.rename_user('owner', 'Владелец')
        bad = 'переименован'
    except wa.Refuse as e:
        bad = str(e)
    ok('латиницей' in bad, 'новое имя кириллицей — отказ')
    store.remove_user('example.tech')
    ok(req(SHELL + '/api/state', headers={**R, 'Cookie': tokA})[0] == 401 and store.users() == ['owner'], 'вход убран — его сессии закрыты')
    lg = TMP / 'legacy'
    ls = wa.Store(lg / 'conf', lg / 'ws', 'Пример')
    ls.set_login('старый пароль 2026', secret)
    lf = lg / 'conf' / 'workspace' / 'login.json'
    lf.write_text(json.dumps(json.loads(lf.read_text(encoding='utf-8'))['users']['Пример']), encoding='utf-8', newline='\n')      # как писала прежняя версия: один вход в корне
    lt = ls.check('старый пароль 2026', wa.totp_at(secret, int(time.time() // 30)))
    ok(ls.users() == ['Пример'] and ls.enabled() and (ls.session(lt) or {}).get('user') == 'Пример', 'прежний login.json — вход владельца')
    ls.set_login('пароль примера 2026', secret2, 'example')
    ok(ls.users() == sorted(['Пример', 'example']) and ls.session(lt), 'второй вход к прежнему: владелец остался, его сессия жива')
    TS, TP = f'http://127.0.0.1:{P + 2}', f'http://127.0.0.1:{P + 3}'
    ok(req(TS + '/api/state', headers={'Host': '127.0.0.1'})[0] in (401, 403) and req(TP + '/api/page?id=today', headers={'Host': '127.0.0.1'})[0] in (401, 403)
       and req(TS + '/api/state', headers={'Host': 'os.test'})[0] == 401, 'порты туннеля: без входа ничего, даже без заголовков прокси и с именем 127.0.0.1')
    p = subprocess.run([sys.executable, '-c', 'import sys; sys.path.insert(0, sys.argv[1]); import workspace as ws; '
                        'print([ws.bare_host(d) for d in ("os.test:8443", "OS.test", "os.test:", "os.test")])', str(HERE)],
                       capture_output=True, text=True, env=dict(env, LIFEOS_VAULT=str(V)), encoding='utf-8')
    ok(p.stdout.strip() == "['os.test', 'os.test', 'os.test:', 'os.test']",
       f'имя извне с портом (вход не на 443): сверяется без порта ({p.stdout.strip() or p.stderr.strip()[-200:]})')
    # провайдер по умолчанию: без chat-prefs.json — Codex, если найден, иначе Claude Code
    prov = []
    for cx in (fakebin.launcher(FAKE_CODEX), ''):
        pw = TMP / ('prefs-' + ('cx' if cx else 'none'))
        pw.mkdir(parents=True, exist_ok=True)
        p = subprocess.run([sys.executable, '-c', 'import sys, pathlib; sys.path.insert(0, sys.argv[1]); import workspace as ws; '
                            'ws.codex_bin = (lambda: sys.argv[2] or None); print(ws.prefs()["provider"])', str(HERE), cx],
                           capture_output=True, text=True, env=dict(env, LIFEOS_WORKSPACE=str(pw)), encoding='utf-8')
        prov.append(p.stdout.strip() or p.stderr.strip()[-200:])
    ok(prov == ['codex', 'claude'], f'провайдер по умолчанию: Codex есть — Codex, нет — Claude ({prov})')
    w(TMP / 'names' / 'lifeos.yaml', 'owner: Проверка\nworkspace_domain: [os.test, old.test:8443]\n'
                                     'workspace_pages_domain: [os-pages.test, old-pages.test:8443]\n')
    p = subprocess.run([sys.executable, '-c', 'import sys; sys.path.insert(0, sys.argv[1]); import workspace as ws; '
                        'ws.cfg.update(one="a.test", lst=["b.test", " "]); print(ws.PAIRS, ws._names("one"), ws._names("lst"), ws._names("no"))',
                        str(HERE)], capture_output=True, text=True, env=dict(env, LIFEOS_VAULT=str(TMP / 'names')), encoding='utf-8')
    ok(p.stdout.strip() == "[('os.test', 'os-pages.test'), ('old.test:8443', 'old-pages.test:8443')] ['a.test'] ['b.test'] []",
       f'имена извне: списки — пары по порядку, одно имя строкой — как раньше ({p.stdout.strip() or p.stderr.strip()[-200:]})')
    # опрос сервиса статистики из оболочки: адрес и токен — только https и только с токеном; CSP оболочки — ровно этот адрес
    w(TMP / 'stats' / 'lifeos.yaml', 'owner: Проверка\nstats_url: https://stats.test/\n')
    w(TMP / 'stats' / '.obsidian/plugins/lifeos-chat/data.json', '{"statsToken": "tok-1"}')
    p = subprocess.run([sys.executable, '-c', 'import sys, json; sys.path.insert(0, sys.argv[1]); import workspace as ws; '
                        'a = ws.stats_target(); ws.cfg.update(stats_url="http://stats.test"); b = ws.stats_target(); '
                        'ws.cfg.update(stats_url="https://x.test/?a=1"); c = ws.stats_target(); '
                        'ws.cfg.update(stats_url="https://stats.test"); s = ws.Shell.__new__(ws.Shell); s.pages_origin = lambda: "https://p.test"; '
                        'print(json.dumps([a, b, c, [x for x in s.csp().split("; ") if x.startswith("connect-src")]]))',
                        str(HERE)], capture_output=True, text=True, env=dict(env, LIFEOS_VAULT=str(TMP / 'stats')), encoding='utf-8')
    try:
        a, b, c, src = json.loads(p.stdout)
    except ValueError:
        a = b = c = src = None
    ok(a == {'url': 'https://stats.test', 'origin': 'https://stats.test', 'token': 'tok-1'} and b is None and c is None
       and src == ["connect-src 'self' https://stats.test"],
       f'сервис статистики: только https с токеном, CSP оболочки — ровно его адрес ({p.stdout.strip() or p.stderr.strip()[-200:]})')
    ok(req(TS + '/api/permission/ask', {'tool': 'Bash', 'input': {}}, {'Host': 'os.test', 'X-Workspace-Key': 'wrong'})[0] == 403,'мост подтверждений с порта туннеля — отказ')
    for _ in range(5):
        req(SHELL + '/api/login', {'password': 'нет', 'code': '000000'}, RO)
    code, body, _ = req(SHELL + '/api/login', {'password': 'правильный пароль 2026', 'code': wa.totp_at(secret, int(time.time() // 30) + 1)}, RO)
    ok(code == 403 and 'закрыт' in body, 'пять неверных попыток — вход закрыт даже с верным паролем')
    log = (W / 'auth' / 'log.jsonl').read_text(encoding='utf-8').splitlines()
    ok(len(log) >= 8 and any('"ok": true' in x for x in log) and mode600((W / 'auth' / 'log.jsonl')), 'попытки входа — в журнале (600)')

    print('Команда check')
    w(V / 'workspace' / 'Bad.md', '---\ntype: page\ntitle: x\n---\n')
    w(V / 'workspace' / 'readme.md', '# не страница\n')
    w(V / 'workspace' / 'q.md', '---\ntype: page\ntitle: Q\n---\n```lifeos-view\nнет-такого\n```\n')
    w(V / 'workspace' / 'sys.md', '---\ntype: page\ntitle: S\n---\n```lifeos-view\nsystem\n```\n')   # жизненные показатели — свой вид пульта
    w(V / 'workspace' / 'views' / 'half.py', 'print(1)\n')
    w(V / 'workspace' / 'views' / '_common.py', 'X = 1\n')
    w(V / 'workspace' / 'views' / '_broken.py', 'def (\n')
    p = subprocess.run([sys.executable, str(HERE / 'workspace.py'), 'check'], env=env, capture_output=True, text=True, encoding='utf-8')
    ok(p.returncode == 1 and 'строчные латинские' in p.stdout and 'readme' not in p.stdout and 'нет представления «нет-такого»' in p.stdout and 'нет представления «system»' not in p.stdout
       and 'нет half.js' in p.stdout, 'check: имя, неизвестное представление, неполное своё; заметка без type: page — не страница')
    ok('_common' not in p.stdout and '_broken.py, строка' in p.stdout and 'нет _broken.js' not in p.stdout,
       'check: `_…py` в views — общий модуль: без пары .js и без правила имени, но синтаксис проверяется')
    for f in ('_common.py', '_broken.py'):
        (V / 'workspace' / 'views' / f).unlink()

    print('Дело компании: страницы и представление model')
    M = TMP / 'company'
    from core import _bootstrap_command
    subprocess.run([*_bootstrap_command(), 'model', 'demo', str(M)], cwd=V, env=env, capture_output=True, text=True, check=True, encoding='utf-8')
    probe = textwrap.dedent('''
        import json, os, sys
        sys.path.insert(0, sys.argv[1])
        import workspace as ws
        ws.ensure()
        out = {'pages': [p['id'] for p in ws.pages()], 'bad': ws.problems_now()}
        out['today'] = ws.view_data('model', {'show': 'today'})
        out['board'] = ws.view_data('model', {'show': 'board'})
        out['section'] = ws.view_data('model', {'show': 'Деньги'})['kind']
        open(os.path.join(ws.VAULT, 'deals', 'Без клиента.md'), 'w').write('---\\ntype: deal\\n---\\n# x\\n')
        out['broken'] = ws.view_data('model', {'show': 'today'})['problems']
        os.remove(os.path.join(ws.VAULT, 'deals', 'Без клиента.md'))
        out['fixed'] = ws.view_data('model', {'show': 'today'})['problems']
        try:
            os.remove(os.path.join(ws.VAULT, 'settings.md'))
            ws.view_data('model', {})
            out['plain'] = 'отдал'
        except ws.Refuse as e:
            out['plain'] = str(e)
        print(json.dumps(out, ensure_ascii=False, default=str))
    ''')
    subprocess.run(['git', '-C', str(M), 'init', '-q'])
    p = subprocess.run([sys.executable, '-c', probe, str(HERE)], capture_output=True, text=True,
                       env=dict(env, LIFEOS_VAULT=str(M), LIFEOS_WORKSPACE=str(TMP / 'ws-company')), encoding='utf-8')
    try:
        r = json.loads(p.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        r = {}
        print(p.stderr[-1500:])
    ok(r.get('pages') == ['today', 'deals', 'money', 'documents', 'rules', 'base'] and not r.get('bad'),
       'хранилище с settings.md — свои первые страницы: Сегодня, Сделки, Деньги, Документы, Регламент, База')
    t = r.get('today') or {}
    ok(t.get('kpi', {}).get('open') and any(a['items'] for a in t.get('alerts') or []) and t.get('tasks') and not t.get('problems'),
       'model today: цифры, тревоги с заметками, задачи')
    b = r.get('board') or {}
    ok(len(b.get('deals') or []) == 11 and b.get('stages') and 'alerts' not in b, 'model board: сделки по стадиям, без лишнего')
    ok(r.get('section') == 'md', 'model «Деньги» — сводная заметка')
    ok(any(x['where'] == 'deals/Без клиента.md' and 'client' in x['what'] for x in r.get('broken') or []),
       'сломанная заметка — пересчёт не записан, ошибка видна над блоком')
    ok(r.get('fixed') == [], 'заметку поправили — пересчёт сам, ошибок нет')
    ok('settings.md' in str(r.get('plain')), 'без settings.md представление model отказывает')

    # одно соединение на несколько запросов (так держит его Caddy): тело, которое обработчик не читает (выход с «{}»),
    # не должно стать началом следующего запроса — раньше это был ответ 501 на «{}GET /api/state»
    import http.client
    c = http.client.HTTPConnection('127.0.0.1', P, timeout=20)
    c.request('POST', '/api/logout', body=b'{}', headers={'X-Workspace': '1', 'Content-Type': 'application/json'})
    r1 = c.getresponse(); r1.read()
    c.request('GET', '/api/state')
    r2 = c.getresponse(); r2.read()
    c.request('POST', '/api/pages-ticket', body=b'{}', headers={'X-Workspace': '1', 'Content-Type': 'application/json'})
    r3 = c.getresponse(); r3.read()
    c.request('GET', '/api/state')
    r4 = c.getresponse(); r4.read()
    c.close()
    ok(r1.status == 200 and r2.status == 200 and r3.status == 200 and r4.status == 200,
       f'недочитанное тело POST не ломает следующий запрос на том же соединении ({r1.status}, {r2.status}, {r3.status}, {r4.status})')
finally:
    srv.terminate()
    srv.wait(5)

print(f'\n{COUNT[0] - len(FAILS)} из {COUNT[0]}' + (' — всё прошло' if not FAILS else ''))
if FAILS:
    print('Не прошло:\n- ' + '\n- '.join(FAILS))
    print(srv.stdout.read()[-2000:] if srv.stdout else '')
    sys.exit(1)
