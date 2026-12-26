#!/usr/bin/env python3
"""Run panel modules and old/new custom views outside the core source tree."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
from _check_env import ROOT
with tempfile.TemporaryDirectory(prefix='lifeos-panel-detached-check-') as tmp:
    tmp = Path(tmp).resolve()
    install, vault = tmp / 'panel', tmp / 'vault'
    shutil.copytree(HERE, install / 'shell', ignore=shutil.ignore_patterns('__pycache__'))
    shutil.copytree(HERE.parent / 'server', install / 'server', ignore=shutil.ignore_patterns('__pycache__'))
    shutil.copytree(HERE.parent / 'obsidian_plugin', install / 'obsidian_plugin', ignore=shutil.ignore_patterns('__pycache__'))
    views = vault / 'workspace/views'
    views.mkdir(parents=True)
    (vault / 'lifeos.yaml').write_text('owner: Check\n', encoding='utf-8', newline='\n')
    state = vault / '.lifeos/state'
    state.mkdir(parents=True)
    (state / 'chat-settings.json').write_text(json.dumps({'permissions': {'deny': ['Read(Secret.md)']}}),
                                            encoding='utf-8', newline='\n')
    (views / 'legacy.py').write_text('''import json, os, sys
from pathlib import Path
sys.path.insert(0, os.environ['LIFEOS_CODE'])
import _path
import paths
from paths import STATE, path
from private import private
print(json.dumps({'state': str(STATE), 'folder': str(path('records', 'records')),
                  'closed': private('Secret.md'), 'paths_module': paths.__file__, 'bootstrap': _path.__file__}))
''', encoding='utf-8', newline='\n')
    (views / 'modern.py').write_text('''import json, os, sys
sys.path.insert(0, os.environ['LIFEOS_PANEL_CODE'])
from core import STATE, is_private
print(json.dumps({'state': str(STATE), 'closed': is_private('Secret.md')}))
''', encoding='utf-8', newline='\n')
    env = {**os.environ, 'LIFEOS_VAULT': str(vault), 'LIFEOS_CONF': str(tmp / 'conf'),
           'LIFEOS_WORKSPACE': str(tmp / 'workspace-state'), 'LIFEOS_WORKSPACE_PAGES': str(vault / 'workspace'),
           'LIFEOS_WORKSPACE_CWD': str(vault), 'LIFEOS_CLI': str(ROOT.parent / 'bin/lifeos')}
    env.pop('PYTHONPATH', None)
    probe = '''
import json, sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
install, vault, original = map(Path, sys.argv[1:])
sys.path[:0] = [str(install / 'shell'), str(install / 'server')]
blocked = {'_path', 'paths', 'agentbin', 'private', 'tasklines', 'cli', 'links', 'metrics', 'hub', 'yougile', 'tg_tool_bridge'}
class NoCore:
    def find_spec(self, fullname, path=None, target=None):
        if fullname in blocked:
            raise AssertionError('Core module imported in panel process: ' + fullname)
sys.meta_path.insert(0, NoCore())
import core, workspace as ws, services, lifeos_server as server
assert not blocked & sys.modules.keys()
assert str(original) not in sys.path
legacy = ws.local_data('legacy', {})
modern = ws.local_data('modern', {})
assert legacy['closed'] and modern['closed']
assert legacy['state'] == modern['state'] == str(vault / '.lifeos/state')
assert legacy['folder'] == str(vault / 'records')
assert Path(legacy['paths_module']).parent == install / 'shell/view_api'
assert Path(legacy['bootstrap']).parent == install / 'shell/view_api'
assert services.wanted()[0][1] == [*core.CLI_RUN, 'workspace', 'run']
with patch.object(server, 'refresh_site_metrics'), patch.object(server, 'vault_changed_since_build', return_value=True), patch.object(server.subprocess, 'run', return_value=SimpleNamespace(stdout='fixture context', stderr='', returncode=0)) as run:
    assert server.observe_context() == 'fixture context'
    assert [call.args[0] for call in run.call_args_list] == [[*core.CLI_RUN, 'observe', 'build'], [*core.CLI_RUN, 'observe', 'context']]
assert not blocked & sys.modules.keys()
'''
    result = subprocess.run([sys.executable, '-c', probe, str(install), str(vault), str(ROOT)], cwd=vault, env=env,
                            capture_output=True, text=True, encoding='utf-8')
    assert result.returncode == 0, result.stderr

print('Detached panel: no core imports; legacy/modern views and CLI service/index calls passed')
