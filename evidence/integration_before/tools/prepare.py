from pathlib import Path
import shutil,json,hashlib
R=Path(__file__).resolve().parents[1]; V=R.parent/'v4_soc_input'; J='07adfccd6d3045d99c0df919205a7ca3'
for d in ['python','config','source','playback','evidence','docs','templates','protocol']:(R/d).mkdir(exist_ok=True)
for p in (V/'python').glob('*.py'):shutil.copy2(p,R/'python'/p.name)
for p in (V/'config').glob('*.json'):shutil.copy2(p,R/'config'/p.name)
shutil.copytree(V/'labview',R/'labview',dirs_exist_ok=True)
shutil.copy2(V/'version.json',R/'version.json')
for p in (V/'runs'/J).iterdir():
 if p.is_file() and (p.suffix in ['.json','.csv','.txt']):shutil.copy2(p,R/'source'/p.name)
for rel in ['docs/verification/review_20261028/acceptance.json','experiments/boundary_20261028/run_matrix.json','experiments/boundary_20261028/analysis.json']:
 shutil.copy2(V/rel,R/'evidence'/('historical_'+Path(rel).name))
for p in V.parent.parent.glob('交大沙盘资料*/交大沙盘资料/esp32源码/*/*.ino'):shutil.copy2(p,R/'protocol'/p.name)
shutil.copy2(V/'tools/launch_playback.py',R/'tools/launch_playback.py')
# Preserve source export identity (folder name must remain original job ID).
S=R/'source'; T=R/'frozen'/J; T.parent.mkdir(exist_ok=True); S.rename(T)
files={str(p.relative_to(V)):hashlib.sha256(p.read_bytes()).hexdigest() for p in (V/'runs'/J).iterdir() if p.is_file() and p.suffix in ['.json','.csv','.txt']}
files['runs/latest_commands.json']=hashlib.sha256((V/'runs/latest_commands.json').read_bytes()).hexdigest()
(R/'evidence/source_before.json').write_text(json.dumps(files,indent=2))
# Exporter is a working copy: explicit destination, no latest pointer writes.
p=R/'python/sandbox.py';t=p.read_text(encoding='utf-8');t=t.replace('config_path=None):','config_path=None, output_dir=None):');t=t.replace("target=folder/'commands.txt'","output=Path(output_dir).resolve() if output_dir else folder\n    output.mkdir(parents=True,exist_ok=True)\n    target=output/'commands.txt'");t=t.replace("write_json(folder/'commands_manifest.json'","write_json(output/'commands_manifest.json'").replace("write_json(folder/'display_ledger.json'","write_json(output/'display_ledger.json'");t=t.replace("    write_json(ROOT/'runs/latest_commands.json',manifest)\n",'');p.write_text(t,encoding='utf-8')
print('Prepared',R)
