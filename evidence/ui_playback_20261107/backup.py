from pathlib import Path
import shutil,json,hashlib
R=Path('weekly/v5_sandbox_preflight');O=R/'evidence/ui_playback_20261107/before';files=['tools/launch.py','python/integrated_playback.py','labview/Controller.vi','labview/Day_Control_Panel.vi','labview/Day_Scenario_Table_Editor.vi'];rows=[]
for n in files:
 q=O/n;q.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(R/n,q);rows.append(dict(path=n,sha256=hashlib.sha256(q.read_bytes()).hexdigest()))
(O.parent/'backup_manifest.json').write_text(json.dumps(rows,indent=2))
