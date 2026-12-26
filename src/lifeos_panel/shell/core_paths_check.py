#!/usr/bin/env python3
"""Check CLI path discovery with a stand-in CLI, including prefixes and incompatible responses."""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent

with tempfile.TemporaryDirectory(prefix='lifeos-panel-paths-check-') as tmp:
    tmp = Path(tmp).resolve()
    vault = tmp / 'vault with spaces'
    vault.mkdir()
    config = vault / 'lifeos.yaml'
    config.write_text('owner: File owner\nnotes: [inbox, projects]\nflag: no\nfolder: [relative folder, ignored]\n',
                      encoding='utf-8', newline='\n')
    report = {'vault': str(vault), 'config': str(config), 'state': str(tmp / 'state'),
              'conf': str(tmp / 'conf'), 'code': str(tmp / 'other core'), 'site': str(tmp / 'site'),
              'cli': str(tmp / 'cli with spaces'), 'owner': 'CLI owner'}
    fake = tmp / 'fake cli.py'
    log = tmp / 'calls'
    report['cli_run'] = [sys.executable, str(fake), 'runtime']
    fake.write_text('import json, sys\nfrom pathlib import Path\n'
                    "assert sys.argv[1:] == ['bootstrap', 'path', '--json']\n"
                    f"with open({str(log)!r}, 'a', encoding='utf-8', newline='\\n') as out: out.write('x')\n"
                    f'print({json.dumps(report)!r})\n', encoding='utf-8', newline='\n')
    env = {**os.environ, 'LIFEOS_CLI': json.dumps([sys.executable, str(fake), 'bootstrap'])}
    probe = '''
import json, sys
from pathlib import Path
import core
class BlockPaths:
    def find_spec(self, fullname, path=None, target=None):
        if fullname == 'paths':
            raise AssertionError('No core paths import is allowed for discovery')
sys.meta_path.insert(0, BlockPaths())
report = json.loads(sys.argv[1])
for name, field in (('VAULT', 'vault'), ('CONFIG', 'config'), ('STATE', 'state'), ('CONF', 'conf'),
                    ('CODE', 'code'), ('SITE', 'site'), ('CLI', 'cli')):
    assert getattr(core, name) == Path(report[field])
assert core.OWNER == 'CLI owner' and core.cfg['owner'] == 'File owner'
assert core.CLI_RUN == report['cli_run']
assert core.cfg['flag'] == 'no' and core.lst('notes') == ['inbox', 'projects']
assert core.path('folder') == core.VAULT / 'relative folder'
assert 'paths' not in sys.modules
assert Path(sys.argv[2]).read_text(encoding='utf-8') == 'x'
'''
    result = subprocess.run([sys.executable, '-c', probe, json.dumps(report), str(log)], cwd=HERE, env=env,
                            capture_output=True, text=True, encoding='utf-8')
    assert result.returncode == 0, result.stderr

    failures = '''
import json, subprocess, sys
from types import SimpleNamespace
from unittest.mock import patch
import core
report = json.loads(sys.argv[1])
for stdout in ('not JSON', '{}', '[]', json.dumps({**report, 'cli_run': []})):
    with patch.object(core.subprocess, 'run', return_value=SimpleNamespace(returncode=0, stdout=stdout)):
        try:
            core.VAULT
        except RuntimeError as error:
            assert 'lifeos path --json' in str(error)
        else:
            raise AssertionError('An incompatible path response must fail')
    assert core._context is None
with patch.object(core.subprocess, 'run', side_effect=subprocess.TimeoutExpired('path', 15)):
    try:
        core.VAULT
    except RuntimeError:
        pass
    else:
        raise AssertionError('Path discovery must handle a timed-out CLI')
with patch.object(core.subprocess, 'run', return_value=SimpleNamespace(returncode=2, stderr='CLI unavailable')):
    try:
        core.VAULT
    except RuntimeError as error:
        assert 'CLI unavailable' in str(error)
    else:
        raise AssertionError('A failed CLI must not initialize the panel')
assert core._context is None and 'paths' not in sys.modules
with patch.object(core.subprocess, 'run', return_value=SimpleNamespace(returncode=0, stdout=json.dumps(report))):
    assert str(core.VAULT) == report['vault']
# A complete JSON prefix is preserved on every platform; scalar Windows launchers use Git Bash.
with patch.object(core, 'os', SimpleNamespace(environ={'LIFEOS_CLI': report['cli']}, path=core.os.path, name='nt')), patch.object(core, '_bash', return_value='git-bash'):
    assert core._bootstrap_command() == ['git-bash', core.CLI.as_posix()]
with patch.dict(core.os.environ, LIFEOS_CLI='[]'):
    try:
        core._bootstrap_command()
    except RuntimeError:
        pass
    else:
        raise AssertionError('An empty bootstrap prefix must fail')
'''
    result = subprocess.run([sys.executable, '-c', failures, json.dumps(report)], cwd=HERE, env=env,
                            capture_output=True, text=True, encoding='utf-8')
    assert result.returncode == 0, result.stderr

print('Panel paths: authoritative CLI fields, config parsing, caching, prefixes and failures passed')
