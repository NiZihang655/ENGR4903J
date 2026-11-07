"""Native LabVIEW SOC acceptance; never enables sandbox playback."""
from pathlib import Path
import json,time,argparse
import win32com.client.dynamic
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
INITIAL='initial_table: object_type | object_id | property | value'

def refs():
 a=win32com.client.dynamic.Dispatch('LabVIEW.Application');a._FlagAsMethod('GetVIReference','BringToFront')
 vs=[]
 for name in ('V5_Controller.vi','V5_Day_Control_Panel.vi'):
  v=a.GetVIReference(str(ROOT/'labview'/name),'',False,0)
  v._FlagAsMethod('Run','SetControlValue','GetControlValue','Abort')
  assert Path(v.Path).resolve()==(ROOT/'labview'/name).resolve(),v.Path
  vs.append(v)
 return a,*vs

def request(panel,operation,values,tag,timeout=1800):
 rows=tuple(('storage',f'DESD{i}','soc_percent',str(x)) for i,x in enumerate(values,1)) if values is not None else (('component','PV1','enabled','true'),)
 panel.SetControlValue(INITIAL,rows)
 panel.SetControlValue('response JSON (UTF-8 bytes)','')
 panel.SetControlValue('status','awaiting_submit')
 panel.SetControlValue('operation',operation);panel.SetControlValue('Submit',True)
 start=time.monotonic();last=None;response=None
 while time.monotonic()-start<timeout:
  raw=panel.GetControlValue('response JSON (UTF-8 bytes)')
  try:response=json.loads(raw)
  except (ValueError,TypeError):time.sleep(.3);continue
  status=panel.GetControlValue('status')
  # Responses are replaced only when a new request enters the native loop.
  if response.get('terminal') and time.monotonic()-start>1:
   if operation=='validate' and status in ('validated','rejected'):break
   if operation=='prepare' and status in ('prepared','failed','rejected'):break
   if operation=='run' and status in ('completed','failed','rejected'):break
   if operation=='results' and status in ('results','failed','rejected'):break
  if status!=last:print(tag,status,flush=True);last=status
  time.sleep(.5)
 else:raise TimeoutError(tag)
 out=ROOT/'docs/integration/native_soc';out.mkdir(parents=True,exist_ok=True)
 assert response.get('server_root')==str(ROOT),'Response came from a different backend'
 (out/(tag+'.json')).write_text(json.dumps(dict(operation=operation,input_rows=rows,response=response,main_panel_path=panel.Path),ensure_ascii=False,indent=2),encoding='utf-8')
 print(tag,{k:response.get(k) for k in ('status','job_id','error','scenario_sha256')},flush=True)
 graph_names={'PV1 power (kW)':'plot_pv1_tsv','ResArea1 power (kW)':'plot_load3_tsv',
  'PV2 current magnitude (A)':'plot_pv2_current_tsv','PV2 switch (0=open, 1=closed)':'plot_pv2_switch_tsv',
  'All node power (kW, signed)':'plot_all_power_tsv'}
 checks=[]
 for label,key in graph_names.items():
  values=np.asarray(panel.GetControlValue(label),dtype=float)
  if response['status'] in ('completed','results'):
   wanted=np.asarray([[float(x) for x in row.split('\t')] for row in response[key].splitlines()])
   assert values.shape==wanted.shape and np.array_equal(values,wanted),label
   checks.append(dict(graph=label,shape=list(values.shape),max_error=0.0))
  else:
   assert values.size==0,(tag,label,'Old graph was not cleared')
   checks.append(dict(graph=label,cleared=True))
 (out/(tag+'_graphs.json')).write_text(json.dumps(checks,indent=2),encoding='utf-8')
 return response

def main():
 p=argparse.ArgumentParser();p.add_argument('--phase',choices=['prepare','run20','run80','legacy','checks','boundaries'],default='prepare');args=p.parse_args()
 a,main,panel=refs()
 if main.ExecState==1:
  panel.FPWinOpen=False
  main.SetControlValue('5-Day Rainstorm-to-Flood',False);main.SetControlValue('Tab Control',2)
  panel.SetControlValue('Submit',False);panel.SetControlValue('Stop',False);panel.SetControlValue('Stop Panel',False)
  main.FPWinBounds=(0,0,1500,1000);main.FPWinOpen=True;main.Run(True)
  for _ in range(100):
   if panel.ExecState==2:break
   time.sleep(.1)
 assert main.ExecState==2 and panel.ExecState==2
 if args.phase=='prepare':
  assert request(panel,'validate',[20]*4,'validate20')['status']=='validated'
  assert request(panel,'prepare',[20]*4,'prepare20')['status']=='prepared'
 elif args.phase in ('run20','run80'):
  n=int(args.phase[3:]);res=request(panel,'run',[n]*4,args.phase)
  assert res['status']=='completed',res.get('error')
 elif args.phase=='legacy':
  for tag,values in [('legacy_prepare',None),('explicit_default_prepare',[100*200/12000,0,100*100/16000,8]),('repeat_prepare20',[20]*4)]:
   res=request(panel,'prepare',values,tag);assert res['status']=='prepared',res.get('error')
 elif args.phase=='boundaries':
  for pct in (0,50,100):
   res=request(panel,'prepare',[pct]*4,'boundary_prepare'+str(pct));assert res['status']=='prepared',res.get('error')
 else:
  assert request(panel,'results',[20]*4,'results20')['status']=='results'
  assert request(panel,'results',[80]*4,'results80')['status']=='results'
  assert request(panel,'results',[50]*4,'results50_unmatched')['status']=='rejected'
  assert request(panel,'validate',['true',20,20,20],'invalid_bool')['status']=='rejected'
  assert request(panel,'validate',[20,20,20],'invalid_partial')['status']=='rejected'
  assert request(panel,'results',[80]*4,'final_results80')['status']=='results'

if __name__=='__main__':main()
