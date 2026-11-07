from pathlib import Path
import shutil,json,hashlib
R=Path('weekly/v5_sandbox_preflight');O=R/'evidence/ui_guard_20261107/before';O.mkdir(parents=True,exist_ok=True)
for n in ['python/integrated_playback.py','labview/Day_Control_Panel.vi','labview/Day_Scenario_Table_Editor.vi']:
 q=O/n;q.parent.mkdir(parents=True,exist_ok=True)
 if not q.exists():shutil.copy2(R/n,q)
p=R/'python/integrated_playback.py';s=p.read_text(encoding='utf-8-sig')
s=s.replace('def invalidate(status,notify=True):','''def native_playback_state():
 # None means unknown: never overwrite a potentially active player's input.
 import subprocess
 try:
  running=subprocess.run(['tasklist','/FI','IMAGENAME eq LabVIEW.exe','/FO','CSV','/NH'],capture_output=True,timeout=5)
  if running.returncode!=0:return None
  if b'labview.exe' not in running.stdout.lower():return False
  import pythoncom,win32com.client.dynamic
  pythoncom.CoInitialize()
  try:
   app=win32com.client.dynamic.Dispatch('LabVIEW.Application');app._FlagAsMethod('GetVIReference')
   vi=app.GetVIReference(str(ROOT/'labview/Controller.vi'),'',False,0);vi._FlagAsMethod('GetControlValue')
   if Path(vi.Path).resolve()!=(ROOT/'labview/Controller.vi').resolve():return None
   if vi.ExecState!=2:return False
   return bool(vi.GetControlValue('5-Day Rainstorm-to-Flood'))
  finally:pythoncom.CoUninitialize()
 except Exception:return None


def defer_change(action,payload):
 state=native_playback_state()
 if state is False:return False
 atomic(ROOT/'runtime/pending_publication.json',json.dumps(dict(action=action,payload=payload,reason='playing' if state else 'native_state_unknown'),ensure_ascii=False).encode('utf-8'))
 return True


def invalidate(status,notify=True):
 if defer_change('invalidate',{'status':str(status)}):return False''')
s=s.replace(" atomic(ROOT/'runtime/current_commands.txt',file.read_bytes())"," if defer_change('publish',response):\n  return dict(publication_deferred=True,commands_published=False,publication_reason='Stop playback and request matching results to publish')\n atomic(ROOT/'runtime/current_commands.txt',file.read_bytes())")
p.write_text(s,encoding='utf-8')
