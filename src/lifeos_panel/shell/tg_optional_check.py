#!/usr/bin/env python3
"""Keep panel Integrations usable when the optional Telegram tool is absent."""
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from _check_env import CLI

with tempfile.TemporaryDirectory(prefix='panel-without-tg-') as tmp:
    root = Path(tmp).resolve()
    vault = root / 'vault'
    vault.mkdir()
    (vault / 'lifeos.yaml').write_text('owner: Check\n', encoding='utf-8', newline='\n')
    env = dict(os.environ, LIFEOS_VAULT=str(vault), LIFEOS_CONF=str(root / 'conf'),
               LIFEOS_WORKSPACE=str(root / 'workspace'), LIFEOS_WORKSPACE_CWD=str(vault),
               LIFEOS_WORKSPACE_PAGES=str(vault / 'workspace'), LIFEOS_CLI=str(CLI),
               TG_TOOL_BIN=str(root / 'missing-tg'), LIFEOS_MANAGED_BIN=str(root / 'empty-bin'))
    probe = '''
from workspace_app import settings
rows = {row['id']: row for row in settings.state()['items']}
assert rows['bot']['state'] != 'on' and rows['telegram-account']['state'] == 'off'
result = settings.check('bot')
assert 'github.com/cookiespooky/tg-tool' in result['text']
'''
    result = subprocess.run([sys.executable, '-c', probe], cwd=Path(__file__).parent, env=env,
                            capture_output=True, text=True, encoding='utf-8')
    assert result.returncode == 0, result.stderr
print('Panel Integrations without tg-tool: availability and install hint passed')
