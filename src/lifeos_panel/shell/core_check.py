#!/usr/bin/env python3
"""Keep panel imports behind core.py and preserve deferred loading on an invented vault."""
import ast
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
from _check_env import ROOT
CORE_AREAS = ('vault', 'inbox', 'company', 'sources', 'publish', 'restore')
modules = {p.stem for folder in (ROOT, *(ROOT / a for a in CORE_AREAS)) for p in folder.glob('*.py')}
modules.discard('droppull')  # The drop reader moves with the panel.
files = [*HERE.rglob('*.py'), *(HERE.parent / 'server').rglob('*.py'), *(HERE.parent / 'remote').rglob('*.py')]
violations = []
for p in files:
    for node in ast.walk(ast.parse(p.read_text(encoding='utf-8'))):
        names = ([node.module] if isinstance(node, ast.ImportFrom) and node.module and node.level == 0 else
                 [a.name for a in node.names] if isinstance(node, ast.Import) else [])
        for name in names:
            if name.split('.')[0] in modules:
                violations.append(f'{p.name}:{node.lineno}: {name}')
assert not violations, '\n'.join(violations)

# These small pure helpers preserve the existing configuration and Windows launcher semantics.
panel_tree = ast.parse((HERE / 'core.py').read_text(encoding='utf-8'))
core_tree = ast.parse((ROOT / 'paths.py').read_text(encoding='utf-8'))
for name in ('_parse', '_bash'):
    panel_fn = next(node for node in panel_tree.body if isinstance(node, ast.FunctionDef) and node.name == name)
    core_fn = next(node for node in core_tree.body if isinstance(node, ast.FunctionDef) and node.name == name)
    assert ast.dump(panel_fn, include_attributes=False) == ast.dump(core_fn, include_attributes=False), name

with tempfile.TemporaryDirectory(prefix='lifeos-panel-core-check-') as tmp:
    tmp = Path(tmp).resolve()
    vault = tmp / 'vault'
    vault.mkdir()
    (vault / 'lifeos.yaml').write_text('owner: Check\nworkspace_dir: ' + (tmp / 'ws').as_posix() + '\n',
                                      encoding='utf-8', newline='\n')
    env = {**os.environ, 'LIFEOS_VAULT': str(vault), 'LIFEOS_CONF': str(tmp / 'conf'),
           'LIFEOS_WORKSPACE': str(tmp / 'ws'), 'LIFEOS_WORKSPACE_PAGES': str(vault / 'workspace'),
           'LIFEOS_WORKSPACE_CWD': str(vault), 'LIFEOS_CLI': str(ROOT.parent / 'bin' / 'lifeos')}
    probe = '''
import sys
from pathlib import Path
import core
assert 'paths' not in sys.modules
from core import fakebin
assert 'paths' not in sys.modules
assert not {'metrics', 'yougile', 'postview', 'vault_map', 'hub'} & sys.modules.keys()
class NoCorePaths:
    def find_spec(self, fullname, path=None, target=None):
        if fullname in {'_path', 'paths', 'metrics', 'yougile', 'tg_tool_bridge', 'vault_map', 'hub'}:
            raise AssertionError('Panel path discovery must not import core paths')
blocker = NoCorePaths()
sys.meta_path.insert(0, blocker)
from core import VAULT, CONF, CONFIG, STATE, CLI, CLI_RUN, SITE, CODE, OWNER, cfg, path, lst, hub_status
assert 'paths' not in sys.modules
assert VAULT == Path(sys.argv[1]) and CONFIG == VAULT / 'lifeos.yaml'
assert STATE == VAULT / '.lifeos' / 'state' and CONF.name == 'conf' and SITE is None
assert CLI == CODE / 'bin' / 'lifeos' and CLI_RUN and OWNER == 'Check'
assert path('workspace_dir').name == 'ws' and lst('owner') == ['Check']
assert lst('missing', ['one']) == ['one']
cfg['items'] = ['one', 'two']
assert lst('items') == ['one', 'two']
assert core._parse('flag: no\\nempty: []\\nnumber: 12\\nquoted: "yes" # comment\\nitems: ["a", \"b\", c]\\n') == {
    'flag': 'no', 'empty': [], 'number': '12', 'quoted': 'yes', 'items': ['a', 'b', 'c']}
status = hub_status()
assert 'paths' not in sys.modules
assert status['role'] == 'active' and not status['enabled']
assert status['checkpoint_every'] > 0 and status['holder'] is None
assert 'hubrole' not in sys.modules and 'hub' not in sys.modules
role = CONF / 'hub' / 'role.json'
role.parent.mkdir(parents=True)
role.write_text('{"role":"standby","checkpoint_at":42}', encoding='utf-8', newline='\\n')
changed = hub_status()
assert changed['role'] == 'standby' and changed['enabled'] and changed['last_checkpoint'] == 42
assert 'hubrole' not in sys.modules and 'hub' not in sys.modules
from core import private, is_private, ignored, panel_env, tasklines, agentbin, cli, links
assert VAULT == Path(sys.argv[1])
assert is_private is private.private and ignored is private.ignored
assert all(name not in sys.modules for name in ('paths', 'hubrole', 'private', 'tasklines', 'agentbin', 'cli', 'links', 'aitext', 'fakebin'))
assert panel_env() == {}
assert tasklines.parse('- [ ] Example')['text'] == 'Example'
assert cli.USAGE == 2 and links.strip_ai('Owner\\n> [!ai] Model\\n> hidden') == 'Owner'
try:
    core.missing_attribute
except AttributeError:
    pass
else:
    raise AssertionError('Unknown bridge names must fail')
assert not {'metrics', 'yougile', 'postview', 'vault_map', 'hub'} & sys.modules.keys()
import workspace as ws
assert Path(core.__file__).resolve() in ws.SHELL_FILES
assert Path(core.__file__).resolve().parent / 'runtime_cli.py' in ws.SHELL_FILES
assert Path(core.__file__).resolve().parent / 'panel_support' in ws.SHELL_FILES
assert Path(core.__file__).resolve().parent / 'view_api' in ws.SHELL_FILES
assert 'paths' not in sys.modules
view = ws.hub_state()
assert view['role'] == 'standby' and view['checkpoint_at'] == 42 and view['enabled']
from workspace_app import settings
settings.set_yaml({'yougile_board': 'Updated board', 'notes': '[inbox, projects]'})
from core import postview
assert postview.cfg is cfg and cfg['yougile_board'] == 'Updated board'
assert lst('notes') == ['inbox', 'projects']
settings.set_yaml({'yougile_board': ''})
assert 'yougile_board' not in postview.cfg
assert not {'_path', 'paths', 'metrics', 'yougile', 'tg_tool_bridge', 'vault_map', 'hub'} & sys.modules.keys()
from unittest.mock import patch
with patch.object(ws, 'hub_status', side_effect=RuntimeError('offline status unavailable')):
    unavailable = ws.hub_state()
    assert unavailable['role'] is None and not unavailable['enabled']
    assert unavailable['error'] == 'offline status unavailable'
with patch.object(core.subprocess, 'run', side_effect=core.subprocess.TimeoutExpired('hub', 15)):
    try:
        core.hub_status()
    except RuntimeError:
        pass
    else:
        raise AssertionError('CLI timeouts must become a handled hub status error')
class Done:
    returncode = 0
    def communicate(self):
        return '{}', ''
class InlineThread:
    def __init__(self, target, daemon):
        self.target = target
    def start(self):
        self.target()
with patch.object(ws, 'hub_status', return_value=changed), patch.object(ws.subprocess, 'Popen', return_value=Done()) as start, patch.object(ws.threading, 'Thread', InlineThread):
    ws.hub_start('checkpoint', scheduled=True, emit=lambda *args: None)
    argv = start.call_args.args[0]
    assert argv[:len(ws.CLI_RUN) + 2] == [*ws.CLI_RUN, 'hub', 'checkpoint']
    assert '--scheduled' in argv and '--json' in argv
'''
    result = subprocess.run([sys.executable, '-c', probe, str(vault)], cwd=HERE, env=env,
                            capture_output=True, text=True, encoding='utf-8')
    assert result.returncode == 0, result.stderr

print('Panel core boundary: CLI paths, owned settings and integration imports blocked passed')
