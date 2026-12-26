#!/usr/bin/env python3
"""Check help and missing-context errors without a vault, writes or a live installation."""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent
CORE = Path(os.environ.get('LIFEOS_CORE_CHECKOUT', PACKAGE.parents[2] / 'lifeos'))
with tempfile.TemporaryDirectory(prefix='panel-help-check-') as tmp:
    root = Path(tmp).resolve()
    env = {key: value for key, value in os.environ.items() if not key.startswith('LIFEOS_')}
    env.update(HOME=str(root), LIFEOS_CONF=str(root / 'conf'), PYTHONDONTWRITEBYTECODE='1',
               PYTHONPATH=str(PACKAGE.parent), LIFEOS_CLI=str(CORE / 'bin/lifeos'))
    for tool, target in [('workspace', 'shell/workspace.py'), ('server', 'server/lifeos_server.py')]:
        for prefix in ([sys.executable, '-m', 'lifeos_panel', tool], [sys.executable, str(PACKAGE / target)]):
            for flag in ('--help', '-h'):
                result = subprocess.run([*prefix, flag], cwd=root, env=env, capture_output=True, text=True)
                assert result.returncode == 0 and 'usage:' in result.stdout.lower(), result.stderr
                assert not result.stderr and not list(root.iterdir())
            command = [*prefix, 'where'] if tool == 'workspace' else prefix
            result = subprocess.run(command, cwd=root, env=env, capture_output=True, text=True)
            assert result.returncode == 2 and 'hint:' in result.stderr, result.stderr
            assert 'Traceback' not in result.stderr and not list(root.iterdir())
    # The core forwards help to this source distribution, never to the installed old wheel.
    if os.name != 'nt':
        wrapper = root / 'panel'
        wrapper.write_text(f'#!{sys.executable}\nfrom lifeos_panel.__main__ import main\nraise SystemExit(main())\n', encoding='utf-8')
        wrapper.chmod(0o700)
        env['LIFEOS_PANEL_BIN'] = str(wrapper)
        for tool in ('workspace', 'server'):
            result = subprocess.run([str(CORE / 'bin/lifeos'), tool, '--help'], cwd=root, env=env,
                                    capture_output=True, text=True)
            assert result.returncode == 0 and 'usage:' in result.stdout.lower(), result.stderr
            assert list(root.iterdir()) == [wrapper]
print('Panel help: direct, script and forwarded usage; missing context; no writes passed')
