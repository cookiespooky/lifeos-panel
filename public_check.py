#!/usr/bin/env python3
"""Standalone panel checks using an invented CLI, with no sibling checkout or accounts."""
import json,os,subprocess,sys,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parent
PACKAGE=ROOT/'src/lifeos_panel'
with tempfile.TemporaryDirectory(prefix='panel-public-') as tmp:
 root=Path(tmp);vault=root/'invented vault';vault.mkdir()
 (vault/'lifeos.yaml').write_text('owner: Fixture\n',encoding='utf-8')
 env={k:os.environ[k] for k in ('PATH','LANG','TMPDIR','TEMP','TMP','SYSTEMROOT','WINDIR','COMSPEC','PATHEXT') if k in os.environ}
 env.update(HOME=str(root/'home'),USERPROFILE=str(root/'home'),PYTHONUTF8='1',LIFEOS_VAULT=str(vault),LIFEOS_CONF=str(root/'conf'),PYTHONPATH=str(ROOT/'src'),
            LIFEOS_CLI=json.dumps([sys.executable,str(ROOT/'fixtures/core_cli.py')]),PYTHONDONTWRITEBYTECODE='1')
 for args in [('--help',),('paths','--json'),('workspace','--help'),('server','--help'),('service','--help'),('drop','--help')]:
  p=subprocess.run([sys.executable,'-m','lifeos_panel',*args],cwd=root,env=env,capture_output=True,text=True,encoding='utf-8')
  assert p.returncode==0,p.stderr
 # Help must work before the core or a vault exists.
 for route in ('workspace', 'server', 'service', 'drop'):
  no_core = dict(env, LIFEOS_CLI=json.dumps([str(root/'missing')]), LIFEOS_VAULT=str(root/'missing'))
  p = subprocess.run([sys.executable, '-m', 'lifeos_panel', route, '--help'], cwd=root, env=no_core,
                     capture_output=True, text=True, encoding='utf-8')
  assert p.returncode == 0 and 'usage:' in p.stdout, (route, p.stderr)
 for name in ('obsidian_plugin/manifest.json','shell/workspace_app/page/index.html','docs/agent/workspace.md',
              'remote/panel-tls.sh','shell/workspace_app/static/fonts/Onest-OFL.txt','shell/workspace_app/static/fonts/JetBrainsMono-OFL.txt'):
  assert (PACKAGE/name).is_file(),name
 assert json.loads((PACKAGE/'obsidian_plugin/manifest.json').read_text(encoding='utf-8'))['id']=='lifeos-chat'
 target=root/'Vault with spaces Ж'
 prefs=target/'.obsidian/plugins/lifeos-chat/data.json'
 prefs.parent.mkdir(parents=True)
 prefs.write_bytes(b'{"fixture":true}')
 def plugin(folder, *flags):
  return subprocess.run([sys.executable,'-m','lifeos_panel','plugin','install',str(folder),'--json',*flags],
                         cwd=root,env=env,capture_output=True,text=True,encoding='utf-8')
 before=plugin(target,'--dry-run')
 assert before.returncode==0 and json.loads(before.stdout)['dry_run'] and not (prefs.parent/'main.js').exists()
 installed=plugin(target)
 assert installed.returncode==0 and Path(json.loads(installed.stdout)['destination'])==prefs.parent.resolve(),installed.stderr
 for name in ('manifest.json','main.js','styles.css'):
  assert (prefs.parent/name).read_bytes()==(PACKAGE/'obsidian_plugin'/name).read_bytes()
 assert prefs.read_bytes()==b'{"fixture":true}'
 missing=plugin(root/'No such vault')
 assert missing.returncode==2 and 'no .obsidian' in missing.stderr
 for relative in ['shell/core_paths_check.py','shell/scheduler_check.py','shell/workspace_empty_check.py','server/runtime_check.py','server/pairing_check.py']:
  p=subprocess.run([sys.executable,str(PACKAGE/relative)],cwd=root,env=env,capture_output=True,text=True,encoding='utf-8')
  assert p.returncode==0,p.stdout+p.stderr
 print('Standalone panel: CLI fixture, resources, paths, blocked core imports, auth/sync conflicts passed')
