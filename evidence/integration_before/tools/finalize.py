from pathlib import Path
import json,hashlib,sys,shutil,subprocess
R=Path(__file__).resolve().parents[1];V=R.parent/'v4_soc_input';h=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
before=json.loads((R/'evidence/source_before.json').read_text());diff=[n for n,v in before.items() if h(V/n)!=v]
assert not diff
(R/'evidence/source_preservation.json').write_text(json.dumps(dict(status='passed',file_count=len(before),differences=diff,scope='Selected original run json/csv/txt plus v4 latest_commands pointer; no full repository snapshot'),indent=2),encoding='utf-8')
for d in ['60000','600000']:
 p=R/'playback'/d/'commands_manifest.json';v=json.loads(p.read_text(encoding='utf-8'));v['commands_file']='commands.txt';v['provenance']='Re-export from frozen original real simulation; not a new simulation';p.write_text(json.dumps(v,ensure_ascii=False,indent=2),encoding='utf-8')
files=[]
for p in sorted(R.rglob('*')):
 if p.is_file() and not any(x in p.parts for x in ['runs','__pycache__']):
  src=None
  if p.parent.name in ['python','config','labview'] and (V/p.relative_to(R)).is_file():src=V/p.relative_to(R)
  files.append(dict(file=str(p.relative_to(R)),source=str(src) if src else None,modified=bool(src and h(src)!=h(p))))
(R/'evidence/provenance.json').write_text(json.dumps(dict(original_root=str(V),files=files),ensure_ascii=False,indent=2),encoding='utf-8')
# Portable read-only verifier run at alternate absolute path containing spaces.
tmp=R/'migration test space';tmp.mkdir(exist_ok=True)
for d in ['tools','python','config','playback']:shutil.copytree(R/d,tmp/d,dirs_exist_ok=True)
p=subprocess.run([sys.executable,'-B',str(tmp/'tools/preflight.py'),'verify'],capture_output=True,text=True)
(R/'evidence/migration.json').write_text(json.dumps(dict(path=str(tmp),returncode=p.returncode,stdout=p.stdout,stderr=p.stderr,native_migration_tested=False,scope='Python verifier, parser and relative playback dependencies; native VI relocation not tested'),ensure_ascii=False,indent=2),encoding='utf-8')
assert p.returncode==0
# Retain alternate-path evidence, not a second dependency copy. Target checked within new task directory.
assert tmp.resolve().is_relative_to(R.resolve());shutil.rmtree(tmp)
# Package contains source inspection evidence and bound VI copies. Exclude transient runs from immutable distribution manifest.
manifest={str(p.relative_to(R)).replace('\\','/'):h(p) for p in sorted(R.rglob('*')) if p.is_file() and p.name!='SHA256.json' and 'runs' not in p.relative_to(R).parts and '__pycache__' not in p.parts}
(R/'SHA256.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
print('Source preserved',len(before),'portable files hashed',len(manifest),'migration passed')
