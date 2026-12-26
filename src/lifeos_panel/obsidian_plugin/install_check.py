#!/usr/bin/env python3
"""Check plugin identity, configuration isolation and idempotent installation on a scratch vault."""
import contextlib
import io
import json
import os
import tempfile
from pathlib import Path
import install as plugin

with tempfile.TemporaryDirectory(prefix='panel-plugin-check-') as tmp:
    root = Path(tmp).resolve()
    vault, conf = root / 'vault', root / 'conf'
    (vault / '.obsidian').mkdir(parents=True)
    conf.mkdir()
    (conf / 'token').write_text('fixture-server-token', encoding='utf-8')
    (conf / 'stats-token').write_text('fixture-stats-token', encoding='utf-8')
    result = plugin.install(vault, conf, dry_run=True)
    dest = Path(result['destination'])
    assert result['dry_run'] and not dest.exists()
    plugin.install(vault, conf, hostname='fixture-device')
    settings = dest / 'data.json'
    data = json.loads(settings.read_text(encoding='utf-8'))
    assert data == {'endpoint': 'http://fixture-device.local:8790', 'token': 'fixture-server-token',
                    'folder': 'chat', 'statsToken': 'fixture-stats-token'}
    assert json.loads((dest / 'manifest.json').read_text(encoding='utf-8'))['id'] == 'lifeos-chat'
    assert os.name == 'nt' or settings.stat().st_mode & 0o777 == 0o600
    for name in plugin.FILES:
        assert (dest / name).read_bytes() == (plugin.HERE / name).read_bytes()
    preserved = b'{"endpoint":"http://existing.example:8790","token":"existing-token","statsToken":"existing-stats","custom":true}\n'
    settings.write_bytes(preserved)
    plugin.install(vault, conf, hostname='other-device')
    assert settings.read_bytes() == preserved
    assert '.obsidian/plugins/lifeos-chat/data.json' in (vault / '.gitignore').read_text()
    archive = root / 'mobile.zip'
    plugin.bundle(archive)
    with plugin.ZipFile(archive) as source:
        assert set(source.namelist()) == {'.obsidian/plugins/lifeos-chat/' + n for n in plugin.FILES}
        source.extractall(root / 'phone')
    for name in plugin.FILES:
        assert (root / 'phone/.obsidian/plugins/lifeos-chat' / name).read_bytes() == (plugin.HERE / name).read_bytes()
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        plugin.main([str(vault), '--conf', str(conf), '--dry-run', '--json'])
    assert json.loads(out.getvalue())['dry_run'] and 'fixture-server-token' not in out.getvalue()
print('Plugin install: stable ID, selected CONF, private settings, dry run and preserved preferences passed')
