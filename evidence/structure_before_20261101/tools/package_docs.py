from pathlib import Path
import sys,json,csv,hashlib,shutil,subprocess
R=Path(__file__).resolve().parents[1];sys.path.insert(0,str(R/'tools'));from preflight import read_commands,frame,J
cfg=json.loads((R/'config/sandbox.json').read_text(encoding='utf-8'));baseline={r[0]:r for r in read_commands(R/'playback/600000/commands.txt')[:21]}
def csvout(name,headers,rows):
 with (R/name).open('w',newline='',encoding='utf-8-sig') as f:w=csv.writer(f);w.writerow(headers);w.writerows(rows)
rows=[]
for dev in sorted(baseline):
 node=next((n for n,c in cfg['nodes'].items() if c.get('device_id') in [str(dev),'SCREEN'+str(dev)]),'')
 edge=cfg['feeders'].get(str(dev),{});rows.append([dev,f'192.168.10.{dev}',8008,8009,node,edge.get('from',''),edge.get('to',''),'未测','','',''])
csvout('templates/21目标盘点.csv',['device_id','IP','command_port','reply_port','node','from','to','status','firmware','physical_location','evidence'],rows)
csvout('templates/IO位映射.csv',['logical_bit','byte_index_1based','bit_in_byte','node','physical_relay','off_effect','status'],[[c['io_bit'],1+c['io_bit']//8,c['io_bit']%8,n,'','待确认','未测'] for n,c in cfg['nodes'].items() if 'io_bit' in c])
csvout('templates/现场记录.csv',['test_id','job_id','TXT_sha256','device_id','target_IP','simulation_time','expected_play_ms','actual_send_time','actual_reply_time','actual_action_time','expected_parameters','observed','pass_fail_未测','evidence_file','issue','retry'],[])
csvout('templates/网络核对.csv',['computer_IP','mask','adapter','device_IP','ports','firmware','operator','timestamp'],[])
diag=[]
for dev,r in sorted(baseline.items()):
 tests=[]
 if 51<=dev<=54:tests=[('辨识屏幕',(11+(dev-51)*22,255,125,0,0),'SOC=11/33/55/77%，电压380V；拍近景')]
 elif 101<=dev<=115:tests=[('方向0',(0,80,40,20,25),'记录from端到to端实际流水方向'),('方向1',(1,80,40,20,25),'方向应反转'),('亮度等级',(0,80,80,20,25),'亮度增加；不将光珠差当发光长度')]
 elif dev==81:tests=[('风机待确认',(32,0,0,0,0),'负责人确认机械安全和可用PWM上限后，才允许低PWM测试；可能低于启动阈值')]
 else:
  for n,c in cfg['nodes'].items():
   if 'io_bit' in c:
    bit=c['io_bit'];p=list(r[1:6]);p[bit//8]^=1<<(bit%8);tests.append((f'IO翻转{n}/bit{bit}',tuple(p),'只翻转此逻辑位，其他13位保持基准；断电范围待负责人确认后才操作'))
 for name,args,expect in tests:
  rr=(dev,*args,1000);diag.append([name,dev,f'192.168.10.{dev}',frame(rr).hex(' '),' '.join(map(str,args)),expect,frame(r).hex(' '),'恢复该目标初始帧；其他目标不发送；此帧不是安全复位','是，现场确认后人工执行'])
csvout('playback/单设备诊断.csv',['test','device_id','target_IP','hex_frame','five_decimal_args','expected_and_method','restore_initial_hex','restore_policy','physical_action'],diag)
(R/'playback/恢复初始21目标.txt').write_text('\n'.join(' '.join(map(str,r[:-1]))+' | 0' for r in baseline.values())+'\n',encoding='utf-8')
events={8:'PV1停机',10:'ResArea1比例0.5开始',12:'PV1恢复',14:'PV2电气断开',16:'PV2恢复',18:'C01_02通信边断开',20:'通信边恢复'}
csvout('playback/关键事件.csv',['hour','event','fast_actual_TXT_cumulative_ms','slow_actual_TXT_cumulative_ms','ledger_interval','meaning'],[[h,e,h*2500,h*25000,f'[{h*3600},{(h+1)*3600})','时间已由timeline逐条累计核对；通信事件不保证灯光变化'] for h,e in events.items()])
# Add explicit selection to the native binder; no pointer and no Run call.
p=R/'tools/launch_playback.py';t=p.read_text(encoding='utf-8');start=t.index('def main():');t=t[:start]+'''def main():
    import argparse
    from preflight import integrity,read_commands
    parser=argparse.ArgumentParser();parser.add_argument('--seconds',choices=['60','600'],default='600');args=parser.parse_args()
    integrity()
    commands=ROOT/'playback'/str(int(args.seconds)*1000)/'commands.txt'
    if not read_commands(commands):raise ValueError('Empty commands rejected')
    app,vi,report=bind_player(commands,'07adfccd6d3045d99c0df919205a7ca3')
    print(json.dumps(report,ensure_ascii=False,indent=2))
    print('BOUND ONLY. No Run or UDP. Read docs/现场手册.md before hardware operation.')
if __name__=='__main__':main()
''';p.write_text(t,encoding='utf-8')
# Non-sending unique entry; extra explicit native option via documented command only.
(R/'出发前检查.cmd').write_text('@echo off\nsetlocal\nset PYTHONDONTWRITEBYTECODE=1\npy -3.11 -B "%~dp0tools\\preflight.py" verify\nif errorlevel 1 goto done\nstart "" "%~dp0docs\\现场手册.md"\n:done\npause\nendlocal\n',encoding='ascii',errors='ignore')
# Rewrite cmd Unicode path using ASCII-relative README to avoid shell code page ambiguity.
(R/'出发前检查.cmd').write_text('@echo off\nsetlocal\nset PYTHONDONTWRITEBYTECODE=1\npy -3.11 -B "%~dp0tools\\preflight.py" verify\nif errorlevel 1 goto done\nstart "" "%~dp0README.md"\n:done\npause\nendlocal\n',encoding='ascii')
(R/'requirements.txt').write_text('pywin32>=306\n# Python 3.11; offline and Python UDP tools otherwise use standard library only.\n',encoding='utf-8')
print('diagnostics',len(diag))
