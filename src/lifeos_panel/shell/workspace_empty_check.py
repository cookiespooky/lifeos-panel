#!/usr/bin/env python3
"""Check first launch order on invented pages using loopback only."""
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
with tempfile.TemporaryDirectory(prefix='panel-empty-') as folder:
    root = Path(folder)
    vault = root / 'vault'
    vault.mkdir()
    (vault / 'lifeos.yaml').write_text('owner: Fixture\n', encoding='utf-8')
    env = {**os.environ, 'LIFEOS_VAULT': str(vault), 'LIFEOS_CONF': str(root / 'conf'),
           'LIFEOS_WORKSPACE': str(root / 'state'), 'LIFEOS_WORKSPACE_CWD': str(vault),
           'LIFEOS_WORKSPACE_PAGES': str(vault / 'workspace')}
    command = [sys.executable, str(HERE / 'workspace.py')]
    # A vault nested in an unrelated repository must not version or stage its parent's data.
    subprocess.run(['git', 'init', '-q', '-b', 'main', str(root)], check=True)
    (root / '.gitignore').write_text('vault/\n', encoding='utf-8')
    (root / 'ParentData.md').write_text('Unrelated staged owner data\n', encoding='utf-8')
    subprocess.run(['git', '-C', str(root), 'add', '--', '.gitignore', 'ParentData.md'], check=True)
    parent_index = (root / '.git/index').read_bytes()
    def check():
        return subprocess.run([*command, 'check'], env=env, capture_output=True, text=True, encoding='utf-8', timeout=30)
    result = check()
    assert result.returncode == 1 and 'No workspace pages found' in result.stderr, result.stderr
    assert not (vault / 'workspace').exists(), 'check must not seed pages'
    def first_run():
        for _ in range(100):
            reservations = []
            try:
                first = socket.socket()
                first.bind(('127.0.0.1', 0))
                port = first.getsockname()[1]
                reservations.append(first)
                for offset in range(1, 4):
                    sock = socket.socket()
                    reservations.append(sock)
                    sock.bind(('127.0.0.1', port + offset))
                break
            except OSError:
                continue
            finally:
                for sock in reservations:
                    sock.close()
        else:
            raise AssertionError('No free loopback ports')
        with (root / 'server.log').open('w', encoding='utf-8') as log:
            process = subprocess.Popen([*command, 'run', '--port', str(port)], env=env, stdout=log, stderr=log)
            try:
                for _ in range(200):
                    if process.poll() is not None:
                        raise AssertionError((root / 'server.log').read_text(encoding='utf-8'))
                    if (vault / 'workspace/today.md').is_file():
                        break
                    time.sleep(0.05)
                else:
                    raise AssertionError('First launch did not create its initial page')
            finally:
                process.terminate()
                process.wait(timeout=15)
        assert (root / '.git/index').read_bytes() == parent_index, 'first launch changed the parent index'
        result = check()
        assert result.returncode == 0, result.stdout + result.stderr

    (vault / 'posts').mkdir()
    code = """
import workspace as w
assert w.socialpage.menu() == {'on': False, 'nets': []}
assert not any(item['id'] == 'social' for item in w.integ.items())
assert 'refresh-metrics' not in w.ACTIONS
assert 'boot-wait' in (w.APP / 'static/index.html').read_text(encoding='utf-8')
assert 'ws-loader' in (w.APP / 'page/index.html').read_text(encoding='utf-8')
fixture = w.VAULT / 'detail.md'
fixture.write_text('---\\ntype: page\\nsidebar: false\\n---\\n')
assert w.read_page(fixture)['sidebar'] is False
assert 'data-quick' not in (w.APP / 'static/index.html').read_text(encoding='utf-8')
"""
    subprocess.run([sys.executable, '-c', code], cwd=HERE, env=env, check=True, timeout=30)
    first_run()
    page = vault / 'workspace/today.md'
    page.rename(root / 'first-page.md')
    result = check()
    assert result.returncode == 1 and 'workspace run' in result.stderr
    assert not list(page.parent.iterdir())
    first_run()
    assert page.read_bytes() == (root / 'first-page.md').read_bytes()
    page.write_text('Owner notes only', encoding='utf-8')
    result = check()
    assert result.returncode == 1 and 'type: page' in result.stderr and 'workspace run' not in result.stderr
    code = "import workspace; workspace.ensure()"
    subprocess.run([sys.executable, '-c', code], cwd=HERE, env=env, check=True, timeout=30)
    assert page.read_text(encoding='utf-8') == 'Owner notes only'
    page.write_bytes((root / 'first-page.md').read_bytes())
    original = page.read_bytes()
    page.write_text('---\ntype: page\ntitle: Invalid\n---\n```lifeos-view\nunknown-fixture-view\n```\n', encoding='utf-8')
    before = page.read_bytes()
    assert check().returncode == 1 and page.read_bytes() == before
    page.write_bytes(original)
    assert check().returncode == 0 and page.read_bytes() == original
print('Empty/invalid checks are read-only; first launch seeds pages without staging a parent repository')
