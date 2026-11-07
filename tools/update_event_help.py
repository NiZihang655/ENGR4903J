from pathlib import Path
import re,win32com.client.dynamic
R=Path('weekly/v5_sandbox_preflight').resolve();O=R/'evidence/ui_guard_20261107'
a=win32com.client.dynamic.Dispatch('LabVIEW.Application');a._FlagAsMethod('GetVIReference')
helptext='Display only: HH:MM | display_feeder | F101..F115 | capacity/fault/connected/repairing/repair_complete | {""value"":true,""reason"":""explanation""}. capacity uses 0..1. fault=true red; connected=false off; repair_complete=true clears fault without reconnect. Physical events still use integer hours.'
for n in ['Day_Control_Panel.vi','Day_Scenario_Table_Editor.vi']:
 s=(O/(n+'.xml')).read_text(encoding='utf-8-sig')
 pat=r'(<CONTROL ID=225 type="Table Control" name="event_table[^\n]*>\s*<DESC>).*?(</DESC>\s*<TIP>).*?(</TIP>)'
 s,count=re.subn(pat,lambda m:m[1]+helptext+m[2]+helptext+m[3],s,flags=re.S);assert count==1
 if n=='Day_Control_Panel.vi':
  s=s.replace('Validate/prepare/error clear current playback. Finish playback before changing the scenario.','Display events: HH:MM | display_feeder | F101..F115. Hover event table for choices.<LF>\nStop playback before publishing; deferred results require matching results again.')
 q=O/(n+'.updated.xml');q.write_text(s,encoding='utf-8')
 v=a.GetVIReference(str(R/'labview'/n),'',False,0);assert v.ExecState!=2
 v._FlagAsMethod('ImportVIStrings','SaveInstrument','ExportVIStringsUTF8')
 v.ImportVIStrings(str(q));v.SaveInstrument();v.ExportVIStringsUTF8(str(O/(n+'.verified.xml')),False,str(O/'verify.log'),True,True)
 print(n,'saved')
