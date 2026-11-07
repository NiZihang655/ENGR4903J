from pathlib import Path
import win32com.client.dynamic,json
R=Path('weekly/v5_sandbox_preflight').resolve();O=R/'evidence/ui_guard_20261107';O.mkdir(exist_ok=True)
a=win32com.client.dynamic.Dispatch('LabVIEW.Application');a._FlagAsMethod('GetVIReference')
for name in ['Day_Control_Panel.vi','Day_Scenario_Table_Editor.vi','Controller.vi']:
 v=a.GetVIReference(str(R/'labview'/name),'',False,0);v._FlagAsMethod('ExportVIStringsUTF8');print(name,v.ExecState)
 v.ExportVIStringsUTF8(str(O/(name+'.xml')),False,str(O/'export.log'),True,True)
