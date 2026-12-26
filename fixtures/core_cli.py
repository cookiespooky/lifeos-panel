#!/usr/bin/env python3
"""An invented CLI contract fixture, never a real data source or replacement core."""
import json,os,sys
from pathlib import Path
args=sys.argv[1:];vault=Path(os.environ['LIFEOS_VAULT']).resolve();conf=Path(os.environ['LIFEOS_CONF']).resolve()
if args[:1]==['path']:
 data={'vault':str(vault),'conf':str(conf),'state':str(vault/'.lifeos/state'),'code':str(vault.parent/'core'),
       'config':str(vault/'lifeos.yaml'),'cli':str(Path(__file__).resolve()),'site':str(vault.parent/'site'),
       'owner':'Fixture','cli_run':[sys.executable,str(Path(__file__).resolve())]}
 print(json.dumps(data));raise SystemExit(0)
print(json.dumps({'error':'fixture has no such capability','hint':'use a separately supplied public core for integration checks','code':2}),file=sys.stderr)
raise SystemExit(2)
