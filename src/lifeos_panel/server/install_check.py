#!/usr/bin/env python3
"""Validate the actual installer's plist generation on scratch paths; launchd is never called."""
import plistlib
import subprocess
import sys
import tempfile
from pathlib import Path

script = Path(__file__).with_name('install.sh').read_text(encoding='utf-8')
generator = script.split("<<'PYPLIST'\n", 1)[1].split('\nPYPLIST', 1)[0]
with tempfile.TemporaryDirectory(prefix='panel-install-check-') as tmp:
    root = Path(tmp).resolve()
    vault, conf = root / 'vault & notes', root / 'conf & keys'
    plist = root / 'job.plist'
    runtime = root / 'installed package/server/lifeos_server.py'
    cli = root / 'core path/bin/lifeos'
    result = subprocess.run([sys.executable, '-', str(plist), 'org.example.panel.lifeos', str(runtime), '8790',
                             str(vault), str(conf), str(cli)], input=generator, text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
    with plist.open('rb') as source:
        data = plistlib.load(source)
    assert data['ProgramArguments'] == [sys.executable, str(runtime), '--port', '8790']
    assert data['WorkingDirectory'] == str(vault)
    env = data['EnvironmentVariables']
    assert env['LIFEOS_VAULT'] == str(vault) and env['LIFEOS_CONF'] == str(conf) and env['LIFEOS_CLI'] == str(cli)
    assert data['KeepAlive'] and data['RunAtLoad']
    assert list(root.iterdir()) == [plist]
print('Server installer: valid plist, installed runtime, selected vault/CONF/CLI; no launchd changes')
