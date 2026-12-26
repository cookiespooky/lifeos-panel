"""Generate two distinct morning pages with the consumer's optional, file-only example."""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from _check_env import ROOT

HERE = Path(__file__).resolve().parent
REVIEW = ROOT.parent / 'examples/code/automation-map/review.py'
with tempfile.TemporaryDirectory(prefix='panel-map-check-') as tmp:
    root = Path(tmp)
    profiles = [
        ('studio', 'Requests', 'Approve draft', 'scheduled', 'hourly', 'verified'),
        ('research', 'References', 'Check citations', 'on-demand', 'on request', 'missing access'),
    ]
    for profile, title, action, mode, trigger, health in profiles:
        vault = root / profile
        pages = vault / 'workspace'
        pages.mkdir(parents=True)
        (vault / 'lifeos.yaml').write_text('owner: Fixture\n', encoding='utf-8')
        record = vault / (title + '.md')
        record.write_text(f'---\nprocess_id: {profile}\ntitle: {title}\nintent: wanted\n'
                          f'expected_mode: {mode}\ntrigger: {trigger}\nhuman_step: {action}\n---\n'
                          'Handwritten paragraph.\n', encoding='utf-8')
        facts = root / (profile + '.json')
        page = pages / 'morning.md'
        previous = pages / 'old.md'
        previous.write_text('---\ntype: page\ntitle: Yesterday\n---\nKeep this.\n', encoding='utf-8')
        env = {**os.environ, 'HOME': str(root / 'home'), 'LIFEOS_VAULT': str(vault),
               'LIFEOS_CONF': str(root / (profile + '-conf')), 'LIFEOS_WORKSPACE': str(root / (profile + '-state')),
               'LIFEOS_WORKSPACE_PAGES': str(pages), 'LIFEOS_WORKSPACE_CWD': str(vault),
               'LIFEOS_CLI': str(ROOT.parent / 'bin/lifeos')}

        def run(*args):
            result = subprocess.run([sys.executable, *args], cwd=HERE, env=env, capture_output=True, text=True)
            assert result.returncode == 0, result.stdout + result.stderr
            return result.stdout

        def update(observed, state):
            facts.write_text(json.dumps({profile: dict(mode=observed, health=state, checked='11:00',
                                                       trigger=trigger, last_success='10:00', source='fixture')}))
            run(REVIEW, record.name, '--vault', vault, '--facts', facts, '--page', 'workspace/morning.md', '--apply')
            run(HERE / 'workspace.py', 'check')
            probe = ("import json, workspace as w; page=w.read_page(w.PAGES / 'morning.md'); "
                     "assert not page['error']; print(json.dumps(w.view_data('note', {'path':" + repr(record.name) + "})))")
            text = json.loads(run('-c', probe))['text']
            assert 'Mode: ' + observed in text and 'Health: ' + state in text and 'Last success: 10:00' in text
            return text

        update(mode, health)
        assert record.name in page.read_text() and action in record.read_text()
        original = page.read_bytes()
        record.write_text(record.read_text().replace('title: ' + title, 'title: Renamed'), encoding='utf-8')
        result = update('paused', 'unverified')
        assert 'Wait for permission to resume' in result and 'Handwritten paragraph.' in result
        assert page.read_bytes() == original and 'Keep this.' in previous.read_text()
print('Personalised pages passed: distinct routines, different health, source updates and owner edits')
