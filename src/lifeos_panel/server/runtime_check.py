#!/usr/bin/env python3
"""Exercise the relocated server and sync protocol on an invented vault without agents or a ticker."""
import base64
import http.client
import json
import os
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

with tempfile.TemporaryDirectory(prefix='panel-server-check-') as tmp:
    root = Path(tmp).resolve()
    vault, conf = root / 'vault', root / 'conf'
    vault.mkdir(); conf.mkdir()
    (vault / 'lifeos.yaml').write_text('owner: Check\nsync_skip: [excluded/]\n', encoding='utf-8')
    (vault / 'Note.md').write_text('Initial fixture', encoding='utf-8')
    (vault / 'reader.session').write_text('fixture-session-canary', encoding='utf-8')
    settings = vault / '.obsidian/plugins/lifeos-chat/data.json'
    settings.parent.mkdir(parents=True)
    settings.write_text('fixture-device-canary', encoding='utf-8')
    (conf / 'token').write_text('fixture-token', encoding='utf-8')
    os.environ.update(LIFEOS_VAULT=str(vault), LIFEOS_CONF=str(conf))
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'shell'))
    blocked = {'_path', 'paths', 'metrics', 'hub', 'private', 'agentbin', 'links'}
    class NoCore:
        def find_spec(self, fullname, path=None, target=None):
            if fullname in blocked:
                raise AssertionError('Core import in relocated server: ' + fullname)
    sys.meta_path.insert(0, NoCore())
    import lifeos_server as server
    assert server.TOKEN_FILE == str(conf / 'token')
    srv = server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
    srv.token = 'fixture-token'
    worker = threading.Thread(target=srv.serve_forever, daemon=True)
    worker.start()
    def request(method, route, payload=None, authenticated=True):
        conn = http.client.HTTPConnection('127.0.0.1', srv.server_port, timeout=10)
        headers = {'Authorization': 'Bearer fixture-token'} if authenticated else {}
        conn.request(method, route, body=json.dumps(payload) if payload is not None else None, headers=headers)
        response = conn.getresponse()
        status, body = response.status, json.loads(response.read())
        conn.close()
        return status, body
    try:
        assert request('GET', '/health', authenticated=False) == (200, {'ok': True})
        assert request('GET', '/', authenticated=False)[0] == 401
        assert request('POST', '/pair', {'invite': 'fixture'}, authenticated=False)[0] == 404
        assert request('GET', '/sync/list', authenticated=False)[0] == 401
        status, listing = request('GET', '/sync/list')
        assert status == 200 and 'Note.md' in listing['files']
        assert 'reader.session' not in listing['files']
        assert 'fixture-device-canary' not in json.dumps(listing)
        for path in ('reader.session', '.obsidian/plugins/lifeos-chat/data.json'):
            assert request('GET', '/sync/file?path=' + path)[0] == 403
            assert request('POST', '/sync/put', {'path': path, 'base': None, 'data': base64.b64encode(b'fixture-upload-canary').decode()})[0] == 403
        assert settings.read_text() == 'fixture-device-canary'
        digest = listing['files']['Note.md']['hash']
        status, note = request('GET', '/sync/file?path=Note.md')
        assert status == 200 and base64.b64decode(note['data']) == b'Initial fixture'
        changed = {'path': 'Note.md', 'base': digest, 'data': base64.b64encode(b'Edited fixture').decode()}
        status, updated = request('POST', '/sync/put', changed)
        assert status == 200 and (vault / 'Note.md').read_bytes() == b'Edited fixture'
        assert request('POST', '/sync/put', changed)[0] == 409
        assert request('POST', '/sync/put', {**changed, 'path': 'system/Denied.md', 'base': None})[0] == 403
        assert request('GET', '/sync/file?path=../outside')[0] == 403
        assert request('POST', '/sync/delete', {'path': 'Note.md', 'base': updated['hash']}) == (200, {'deleted': True})
        assert not (vault / 'Note.md').exists()
        assert list((vault / '.lifeos/state/sync-trash').rglob('Note.md.*'))
        subprocess.run(['node', str(Path(__file__).with_name('sync_retry_check.js')),
                        f'http://127.0.0.1:{srv.server_port}', str(vault)], check=True, timeout=30)
        assert not blocked & sys.modules.keys()
    finally:
        srv.shutdown(); srv.server_close(); worker.join(10)
print('Relocated server: CONF token, auth, sync reads/writes, conflicts and trash passed without core imports')
