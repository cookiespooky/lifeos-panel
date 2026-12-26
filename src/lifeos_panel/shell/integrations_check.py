#!/usr/bin/env python3
"""Check panel-to-core integration calls without accounts, network or real keys."""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
with tempfile.TemporaryDirectory(prefix='lifeos-panel-integrations-check-') as tmp:
    tmp = Path(tmp).resolve()
    (tmp / 'lifeos.yaml').write_text('owner: Check\n', encoding='utf-8', newline='\n')
    env = {**os.environ, 'LIFEOS_VAULT': str(tmp), 'LIFEOS_CONF': str(tmp / 'conf'),
           'LIFEOS_CLI': str(__import__('_check_env').CLI)}
    probe = '''
import json, sys
from types import SimpleNamespace
from unittest.mock import patch
import core
core._load_context()
from workspace_app import settings
secret = 'fixture-password-only'
reply = SimpleNamespace(returncode=0, stdout=json.dumps({'saved': '/unused', 'issued_for': 'Example'}))
with patch.object(core.subprocess, 'run', return_value=reply) as command, patch.object(settings, 'state', return_value={}), patch.object(settings, 'put_secret') as store:
    assert settings.issue('yougile', 'check@example.invalid', secret, 'Example') == {'issued': 'Example'}
    args, kwargs = command.call_args
    assert args[0] == [*core.CLI_RUN, 'yougile', 'key', '--credentials-stdin', '--json']
    assert secret not in repr(args[0]) and secret not in repr(kwargs['env'])
    assert json.loads(kwargs['input']) == {'login': 'check@example.invalid', 'password': secret, 'company': 'Example'}
    assert not store.called
with patch.object(core.subprocess, 'run', return_value=SimpleNamespace(returncode=0, stdout=json.dumps({'needs_company': True, 'companies': ['First', 'Second']}))):
    try:
        settings.issue('yougile', 'check@example.invalid', secret)
    except settings.Refuse as error:
        assert 'First, Second' in str(error)
    else:
        raise AssertionError('The panel must ask for a company')
with patch.object(core.subprocess, 'run', return_value=SimpleNamespace(returncode=0, stdout='{"available":false,"hint":"Install tg-tool"}')) as command:
    assert core.tg_tool_unavailable() == 'Install tg-tool'
    assert command.call_args.args[0][-3:] == ['bot', 'availability', '--json']
with patch.object(core.subprocess, 'run', return_value=SimpleNamespace(returncode=0, stdout='{"refreshed":true}')) as command:
    assert core.refresh_site_metrics()
    assert command.call_args.args[0][-3:] == ['metrics', 'refresh-if-stale', '--json']
with patch.object(core.subprocess, 'run', return_value=SimpleNamespace(returncode=0, stdout='map result')) as command:
    assert core.run_cli('vault-map', json_output=False) == 'map result'
    assert command.call_args.args[0] == [*core.CLI_RUN, 'vault-map']
assert not {'paths', 'metrics', 'yougile', 'vault_map', 'tg_tool_bridge', 'postview', 'hub'} & sys.modules.keys()
'''
    result = subprocess.run([sys.executable, '-c', probe], cwd=HERE, env=env,
                            capture_output=True, text=True, encoding='utf-8')
    assert result.returncode == 0, result.stderr

print('Panel integrations: CLI boundaries, stdin credentials, company selection and local checks passed')
