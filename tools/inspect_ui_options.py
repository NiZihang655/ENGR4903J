from pathlib import Path
import win32com.client.dynamic,json
R=Path('weekly/v5_sandbox_preflight').resolve();O=R/'evidence/ui_playback_20261107';O.mkdir(exist_ok=True)
a=win32com.client.dynamic.Dispatch('LabVIEW.Application');a._FlagAsMethod('GetVIReference')
for n in ['Controller.vi','Day_Control_Panel.vi','Day_Scenario_Table_Editor.vi']:
 v=a.GetVIReference(str(R/'labview'/n),'',False,0);v._FlagAsMethod('ExportVIStringsUTF8');print(n,v.ExecState,v.Path);v.ExportVIStringsUTF8(str(O/(n+'.xml')),False,str(O/'export.log'),True,True)
