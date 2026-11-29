"""Publish only verified current-job commands for the integrated native main VI."""
from pathlib import Path
import hashlib,json,os,shutil
ROOT=Path(__file__).resolve().parents[1]

def atomic(path,data):
 path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
 temp=path.with_suffix(path.suffix+'.tmp');temp.write_bytes(data);os.replace(temp,path)

def notify_native(text):
 # Optional status readout only. Never starts a VI or toggles a hardware control.
 try:
  import pythoncom,win32com.client,win32com.client.dynamic,subprocess
  pythoncom.CoInitialize()
  try:
   running=subprocess.run(['tasklist','/FI','IMAGENAME eq LabVIEW.exe','/FO','CSV','/NH'],capture_output=True).stdout
   if b'labview.exe' not in running.lower():return
   app=win32com.client.dynamic.Dispatch('LabVIEW.Application');app._FlagAsMethod('GetVIReference')
   path=ROOT/'labview/Controller.vi'
   if not path.is_file():return
   vi=app.GetVIReference(str(path),'',False,0);vi._FlagAsMethod('SetControlValue','GetControlValue')
   if Path(vi.Path).resolve()==path.resolve() and vi.ExecState in (1,2) and not vi.GetControlValue('5-Day Rainstorm-to-Flood'):
    vi.SetControlValue(' script Status',text)
  finally:pythoncom.CoUninitialize()
 except Exception:
  pass

def native_playback_state(vi=None):
 if vi is not None:
  try:
   if Path(vi.Path).resolve() != (ROOT/'labview/Controller.vi').resolve():
    return None
   if vi.ExecState != 2:
    return False
   vi._FlagAsMethod('GetControlValue')
   return bool(vi.GetControlValue('5-Day Rainstorm-to-Flood'))
  except Exception:
   return None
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


def defer_change(action,payload,vi=None):
 state=native_playback_state() if vi is None else native_playback_state(vi)
 if state is False:return False
 atomic(ROOT/'runtime/pending_publication.json',json.dumps(dict(action=action,payload=payload,reason='playing' if state else 'native_state_unknown'),ensure_ascii=False).encode('utf-8'))
 return True


def invalidate(status,notify=True,vi=None):
 if defer_change('invalidate',{'status':str(status)},vi=vi):return False
 atomic(ROOT/'runtime/current_commands.txt',b'# No current completed task. Submit run or matching results.\n')
 atomic(ROOT/'runtime/current_task.json',json.dumps(dict(available=False,status=status)).encode())
 if notify:notify_native('No current completed task: '+str(status))

def publish(response):
 from sandbox import read_commands
 folder=Path(response['output_dir']).resolve()
 folder.relative_to(ROOT/'runs')
 manifest=json.loads((folder/'commands_manifest.json').read_text(encoding='utf-8'))
 file=folder/'commands.txt'
 digest=hashlib.sha256(file.read_bytes()).hexdigest()
 if digest!=manifest['command_sha256'] or manifest['job_id']!=response['job_id'] or manifest['scenario_sha256']!=response['scenario_sha256']:
  raise ValueError('Refusing to publish mismatched command identity')
 read_commands(file)
 if defer_change('publish',response):
  return dict(publication_deferred=True,commands_published=False,publication_reason='Stop playback and request matching results to publish')
 atomic(ROOT/'runtime/current_commands.txt',file.read_bytes())
 snapshot={**manifest,'source_commands_file':str(file),'integrated_commands_file':str(ROOT/'runtime/current_commands.txt')}
 atomic(ROOT/'runtime/current_task.json',json.dumps(snapshot,ensure_ascii=False,indent=2).encode('utf-8'))
 atomic(ROOT/'runs/latest_commands.json',json.dumps(manifest,ensure_ascii=False,indent=2).encode('utf-8'))
 if manifest.get('playback_kind') == 'native_multiday':
  notify_native(f"SIMULINK TXT READY  {response['job_id']}  {manifest['total_wait_ms']//1000} s  {manifest['command_count']} commands")
 elif manifest.get('playback_kind') == 'five_day_recovery':
  status = f"FIVE-DAY TXT READY  {response['job_id'][:8]}  {manifest['total_wait_ms']/1000:g} s  {manifest['command_count']} commands"
  if 'event_row_count' in manifest:
   status += f"  {manifest['event_row_count']} events"
  if 'storage_discharge_kwh' in manifest:
   status += f"  {manifest['storage_discharge_kwh']:.2f} kWh storage"
  notify_native(status)
 else:
  notify_native('CURRENT JOB: '+response['job_id']+'  '+str(manifest['total_wait_ms']/1000)+' s  '+str(manifest['command_count'])+' commands. Static 5-day image is a reference only.')
 return dict(integrated_commands_file=str(ROOT/'runtime/current_commands.txt'),current_task_file=str(ROOT/'runtime/current_task.json'))
