#!/usr/bin/env python3
"""Exercise one scheduling interval per role with a local CLI and no background jobs."""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


def interval():
    events = []
    ticks = iter([None])
    clock = SimpleNamespace(sleep=lambda _: next(ticks), time=lambda: 1000)
    with patch.multiple(ws, time=clock, SERVER_EVERY=1, SERVER_LAST=[0], due=lambda _: True,
                        settings=lambda: {}, busy=lambda: [], action=lambda name, **kw: events.append(name),
                        hub_start=lambda name, **kw: events.append(name),
                        run_scheduled=lambda emit: events.append('digest')):
        try:
            ws.scheduler(lambda *args: None)
        except StopIteration:
            return events


with tempfile.TemporaryDirectory() as folder:
    root = Path(folder).resolve()
    vault, conf = root / 'vault', root / 'conf'
    vault.mkdir()
    (vault / 'lifeos.yaml').write_text('owner: Fixture\n', encoding='utf-8')
    fixture = Path(__file__).resolve().parents[3] / 'fixtures/core_cli.py'
    os.environ.update(LIFEOS_VAULT=str(vault), LIFEOS_CONF=str(conf), LIFEOS_WORKSPACE=str(root / 'workspace'),
                      LIFEOS_CLI=json.dumps([sys.executable, str(fixture)]))
    import workspace as ws

    jobs = ['refresh-server', 'digest']
    missing = 'lifeos: no tool «hub» in the core or in /fixture/tools\nUsage'
    with patch.object(subprocess, 'run', return_value=subprocess.CompletedProcess([], 2, '', missing)):
        assert ws.hub_state()['role'] == 'active' and not ws.hub_state()['enabled']
        assert interval() == jobs
        with patch.dict(ws.cfg, hub_lock='custom/lock.json'):
            assert interval() == []
        for marker in (vault / '.lifeos/hub.json', conf / 'hub/role.json'):
            marker.parent.mkdir(parents=True)
            marker.write_text('{}', encoding='utf-8')
            assert interval() == [] and ws.hub_state()['error']
            marker.unlink()
    status = dict(enabled=True, machine='test', holder='test', since=None, orphan=None,
                  checkpoint_every=900, last_checkpoint=None)
    for code, out, err, expected in [
        (2, '', 'Cannot read role', []), (1, '', missing, []), (0, '{', '', []),
        (0, '{"role":"active"}', '', []), (0, json.dumps(dict(status, role='standby')), '', []),
        (0, json.dumps(dict(status, role='active')), '', ['checkpoint', *jobs]),
    ]:
        with patch.object(subprocess, 'run', return_value=subprocess.CompletedProcess([], code, out, err)):
            assert interval() == expected
    with patch.object(subprocess, 'run', side_effect=subprocess.TimeoutExpired('hub', 15)):
        assert interval() == []
print('Single machine, hub roles and offline status errors passed')
