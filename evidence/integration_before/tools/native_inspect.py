from pathlib import Path
import sys,json,re,traceback
R=Path(__file__).resolve().parents[1];sys.path.insert(0,str(R/'tools'))
from launch_playback import bind_player
try:
 app,vi,report=bind_player(R/'playback/600000/commands.txt','07adfccd6d3045d99c0df919205a7ca3')
 folder=Path(report['player']).parent
 # Stopped-only inspection; never Run, Abort, or toggle playback.
 report.update(exec_state=vi.ExecState,actual_path=vi.Path,script_switch=vi.GetControlValue('5-Day Rainstorm-to-Flood'),native_udp_test='not_run',reason='Native dependency network targets are not proven entirely loopback. Kept stopped; no native send, stop/replay/exit test.')
 deps=[]
 for name in ['SendUDP.vi','ReceiveUDP.vi',*report['dynamic_panels'].values()]:
  ref=app.GetVIReference(str(folder/name),'',False,0);ref._FlagAsMethod('ExportVIStringsUTF8')
  out=R/'evidence'/('native_'+Path(name).stem+'.xml');ref.ExportVIStringsUTF8(str(out),False,str(R/'evidence/native_export.log'),True,True)
  text=out.read_text(encoding='utf-8-sig');deps.append(dict(name=name,path=ref.Path,addresses=sorted(set(re.findall(r'(?:\d{1,3}\.){3}\d{1,3}',text))),ports=[x for x in ['8008','8009'] if x in text]))
 report['dependency_inspection']=deps
except Exception as e:report=dict(status='blocked',error=str(e),traceback=traceback.format_exc(),native_udp_test='not_run',hardware_sent=False)
(R/'evidence/native.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(report,ensure_ascii=False))
