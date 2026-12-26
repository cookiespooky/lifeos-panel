#!/usr/bin/env python3
"""Keep panel helper copies in sync and exercise them with core helper imports blocked."""
import ast
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
from _check_env import ROOT
SOURCES = {'agentbin': 'agentbin.py', 'cli': 'cli.py', 'fakebin': 'fakebin.py',
           'tasklines': 'vault/tasklines.py', 'private': 'vault/private.py',
           'links': 'vault/links.py', 'aitext': 'vault/aitext.py', 'postview': 'publish/postview.py'}
for name, source in SOURCES.items():
    if name == 'postview' and not (ROOT / source).is_file() and os.environ.get('LIFEOS_PANEL_CONSUMER_CHECK') == '1':
        print('Source parity not run for panel-owned postview: public core intentionally excludes it')
        continue
    expected = (ROOT / source).read_text(encoding='utf-8')
    if name == 'private':
        expected = expected.replace('from paths import STATE, VAULT, cfg', 'from core import STATE, VAULT, cfg')
    if name == 'links':
        expected = expected.replace('from aitext import strip_ai', 'from .aitext import strip_ai')
        expected = expected.replace('from private import tagged', 'from .private import tagged')
        expected = expected.replace('from paths import STATE, VAULT', 'from core import STATE, VAULT')
    if name == 'postview':
        expected = expected.replace('from paths import STATE, VAULT, _parse, cfg, path', 'from core import STATE, VAULT, _parse, cfg, path')
    actual = (HERE / 'panel_support' / f'{name}.py').read_text(encoding='utf-8')
    assert actual == expected, f'Panel {name} differs from {source}'

assert json.loads((HERE.parent / 'obsidian_plugin/manifest.json').read_text(encoding='utf-8'))['id'] == 'lifeos-chat'
assert (HERE / 'fixtures/tasklines_cases.json').read_bytes() == (ROOT / 'vault/tasklines_cases.json').read_bytes()

source = (ROOT / 'restore/hubrole.py').read_text(encoding='utf-8')
expected = source[source.index('def panel_env():'):].replace(
    'f = CONF / "panel-tls" / "panel.env"', 'f = __getattr__("CONF") / "panel-tls" / "panel.env"')
actual = next(node for node in ast.parse((HERE / 'core.py').read_text(encoding='utf-8')).body
              if isinstance(node, ast.FunctionDef) and node.name == 'panel_env')
assert ast.dump(actual, include_attributes=False) == ast.dump(ast.parse(expected).body[0], include_attributes=False)

with tempfile.TemporaryDirectory(prefix='lifeos-panel-support-check-') as tmp:
    tmp = Path(tmp).resolve()
    vault, conf = tmp / 'vault', tmp / 'conf'
    vault.mkdir()

    def write(path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8', newline='\n')

    write(vault / 'lifeos.yaml', 'owner: Check\nprivate_tag: restricted\nstate: custom-state\n')
    write(vault / 'custom-state/chat-settings.json', json.dumps({'permissions': {'deny': ['Read(Denied.md)']}}))
    write(vault / '.obsidian/app.json', json.dumps({'userIgnoreFilters': ['ignored']}))
    write(vault / 'Visible.md', 'Owner text\n> [!ai] Model\n> MODEL_MARKER\n')
    write(vault / 'Tagged.md', '#restricted\nPRIVATE_MARKER\n')
    write(vault / 'Denied.md', 'Denied text\n')
    write(vault / 'posts/draft.md', '---\nnetworks: [threads]\n---\nLocal draft\n')
    write(conf / 'panel-tls/panel.env', '# Ignored=value\nTPORT="18796"\nVALUE=\'a=b\'\n')
    env = {**os.environ, 'LIFEOS_VAULT': str(vault), 'LIFEOS_CONF': str(conf),
           'LIFEOS_CLI': str(ROOT.parent / 'bin/lifeos')}
    probe = '''
import argparse, contextlib, io, json, os, subprocess, sys
from pathlib import Path
import core
blocked = {'paths', 'agentbin', 'cli', 'fakebin', 'tasklines', 'private', 'aitext', 'links', 'hubrole', 'postview'}
class NoCoreHelpers:
    def find_spec(self, fullname, path=None, target=None):
        if fullname in blocked:
            raise AssertionError('Core helper imported: ' + fullname)
sys.meta_path.insert(0, NoCoreHelpers())
from core import VAULT, STATE, agentbin, cli, fakebin, tasklines, private, links, panel_env, postview
assert STATE == VAULT / 'custom-state'
assert private.private(VAULT / 'Denied.md') and not private.private(VAULT / 'Visible.md')
assert private.ignored('ignored/child.md') and not private.ignored('visible.md')
assert private.tagged('#restricted') and not private.tagged('#restricted-extra')
assert private.settings_args() == ['--settings', str(STATE / 'chat-settings.json')]
attached, names = links.context(str(VAULT), 'Home.md', '[[Visible]] [[Tagged]]', '[[Elsewhere]]', [])
assert 'Owner text' in attached and 'MODEL_MARKER' not in attached and 'PRIVATE_MARKER' not in attached
assert '(private' in attached and names == ['Elsewhere']
raw = '- [ ] Work ⏫ 🆔 a1b2c3 📅 2026-12-23'
parsed = tasklines.parse(raw)
assert parsed['due'] == '2026-12-23' and parsed['priority'] == 'high' and parsed['id'] == 'a1b2c3'
assert tasklines.edit(raw, '2026-12-22') == raw
assert tasklines.parse(tasklines.edit(raw, '2026-12-22', done=True))['done_date'] == '2026-12-22'
parser = cli.add_common(argparse.ArgumentParser(), writes=True)
args = parser.parse_args(['--json', '--dry-run'])
output = io.StringIO()
with contextlib.redirect_stdout(output):
    cli.emit(args, {'dry_run': cli.dry(args)})
assert json.loads(output.getvalue()) == {'dry_run': True}
program = fakebin.write(VAULT / 'fake agent.py', 'import json, sys; print(json.dumps(sys.argv[1:]))')
os.environ['LIFEOS_WORKSPACE_CLAUDE'] = fakebin.launcher(program)
reply = subprocess.run([*agentbin.claude(), 'one argument'], capture_output=True, text=True, encoding='utf-8')
assert reply.returncode == 0 and json.loads(reply.stdout) == ['one argument']
assert postview.notes()[0]['parts'] == ['Local draft']
assert postview.cfg is core.cfg
assert panel_env() == {'TPORT': '18796', 'VALUE': 'a=b'}
assert not blocked & sys.modules.keys()
'''
    result = subprocess.run([sys.executable, '-c', probe], cwd=HERE, env=env,
                            capture_output=True, text=True, encoding='utf-8')
    assert result.returncode == 0, result.stderr

print('Panel helpers: copy parity, privacy, linked context, task edits and agent launch passed without core imports')
