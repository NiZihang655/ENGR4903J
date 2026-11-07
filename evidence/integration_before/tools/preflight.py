from pathlib import Path
import sys,json,csv,hashlib,socket,threading,time,ipaddress,argparse
R=Path(__file__).resolve().parents[1];sys.path.insert(0,str(R/'python'))
from sandbox import read_commands,export_commands,DEVICE_IDS,_parameters,_changed
from scenario import compile_scenario
J='07adfccd6d3045d99c0df919205a7ca3'; F=R/'frozen'/J
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
def dump(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2),encoding='utf-8')
def frame(row):return bytes([170,1,0 if 51<=row[0]<=54 else 1,*row[1:6],187])
def check():
 result=json.loads((F/'run_result.json').read_text(encoding='utf-8-sig')); compiled=json.loads((F/'compiled.json').read_text(encoding='utf-8-sig'));m=json.loads((F/'commands_manifest.json').read_text(encoding='utf-8-sig'))
 assert result['status']=='completed' and result['simulation_executed'] and all(x['passed'] for x in result['checks'])
 assert compile_scenario(compiled['scenario'])['scenario_sha256']==result['scenario_sha256']==m['scenario_sha256']
 assert result['mapping_profile']==m['mapping_profile']=='report16_v1'
 assert sha(F/'commands.txt')==m['command_sha256'];assert sha(R/'config/sandbox.json')==m['mapping_config_sha256']
 for n,h in m['source_hashes'].items():assert sha(F/n)==h,n
 for duration in [60000,600000]:export_commands(F,demo_ms=duration,output_dir=R/'playback'/str(duration))
 a=read_commands(R/'playback/60000/commands.txt');b=read_commands(R/'playback/600000/commands.txt')
 assert a==read_commands(F/'commands.txt');assert [r[:-1] for r in a]==[r[:-1] for r in b]
 assert sum(r[-1] for r in a)==60000 and sum(r[-1] for r in b)==600000
 assert len(a)==203 and {r[0] for r in a[:21]}==DEVICE_IDS
 topo=json.loads((R/'config/sandbox.json').read_text(encoding='utf-8-sig')); ledger=json.loads((F/'display_ledger.json').read_text(encoding='utf-8-sig'))['intervals']
 for duration,rows in [(60000,a),(600000,b)]:
  elapsed=0;timeline=[];last={};expected=[]
  for interval in ledger:
   cur=_parameters(interval['records'],topo);changes=[(dev,*p) for dev,p in cur.items() if _changed(dev,last.get(dev),p)]
   expected += [(interval['effective_start_seconds']*duration//86400,c) for c in changes];last.update({c[0]:tuple(c[1:]) for c in changes})
  assert len(expected)==len(rows)
  for i,r in enumerate(rows):
   assert (elapsed,r[:-1])==expected[i],(i,elapsed,expected[i])
   timeline.append([i,r[0],elapsed,elapsed*86400/duration/3600,' '.join(map(str,r[1:6])),frame(r).hex(' '),r[-1]])
   elapsed+=r[-1]
  with (R/'playback'/str(duration)/'timeline.csv').open('w',newline='',encoding='utf-8-sig') as f:
   w=csv.writer(f);w.writerow(['index','device_id','expected_ms','simulation_hour','parameters','hex_frame','wait_after_ms']);w.writerows(timeline)
 # Malformed/missing input checks. Empty input is rejected at launcher boundary.
 cases=['999 0 0 0 0 0 | 0','51 101 0 0 0 0 | 0','101 0 0 0 0 0 | -1','broken','101 0 256 0 0 0 | 0']
 for text in cases:
  p=R/'evidence/invalid_input.txt';p.write_text(text)
  try:read_commands(p)
  except ValueError:pass
  else:raise AssertionError(text)
 p.unlink()
 dump(R/'evidence/offline.json',dict(status='passed',job_id=J,checks=len(result['checks']),rows=len(a),initial_targets=21,waits=[60000,600000],csv_hashes=len(m['source_hashes']),sparse_timing_verified=True,hardware_sent=False))
 print('Offline passed: 203 commands; 69 original checks re-read; 21 initial targets.')
def loopback():
 rows=read_commands(R/'playback/60000/commands.txt'); host='127.0.0.1';port=18008
 assert ipaddress.ip_address(host).is_loopback
 rx=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);rx.bind((host,port));rx.settimeout(3)
 received=[];sending=[];start=time.monotonic();stop=threading.Event()
 def receive():
  while not stop.is_set() or len(received)<len(rows):
   try:data,addr=rx.recvfrom(65535)
   except socket.timeout:break
   received.append(dict(hex=data.hex(),monotonic=time.monotonic(),source=addr))
 thread=threading.Thread(target=receive);thread.start();tx=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
 elapsed=0
 for row in rows:
  tx.sendto(frame(row),(host,port));sending.append(dict(device_id=row[0],hex=frame(row).hex(),expected_ms=elapsed,monotonic=time.monotonic(),target=[host,port]))
  time.sleep(row[-1]/1000);elapsed+=row[-1]
 stop.set();thread.join();wall=time.monotonic()-start;tx.close();rx.close()
 assert [x['hex'] for x in sending]==[x['hex'] for x in received]
 drift=max(abs((x['monotonic']-start)*1000-x['expected_ms']) for x in sending)
 dump(R/'evidence/udp_raw.json',dict(start_monotonic=start,sent=sending,received=received))
 dump(R/'evidence/loopback.json',dict(status='passed' if drift<2000 else 'failed',host=host,port=port,count=len(received),max_schedule_error_ms=drift,tolerance_ms=2000,wall_seconds=wall,ack_emulated=False,hardware_sent=False,scope='Python sender; sleep after each command, scheduler and processing overhead accumulate'))
 print('Loopback',len(received),'max drift ms',drift)
def integrity():
 manifest=R/'SHA256.json'
 if manifest.exists():
  expected=json.loads(manifest.read_text(encoding='utf-8-sig'));bad=[n for n,h in expected.items() if not (R/n).is_file() or sha(R/n)!=h]
  assert not bad,bad
 for d in ['60000','600000']:
  p=R/'playback'/d/'commands.txt'; m=json.loads((p.parent/'commands_manifest.json').read_text(encoding='utf-8-sig'));assert sha(p)==m['command_sha256'];assert read_commands(p)
 print('Integrity OK. No network packets sent. Read docs/现场手册.md before field operation.')
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('action',choices=['build','loopback','verify']);a=p.parse_args()
 {'build':check,'loopback':loopback,'verify':integrity}[a.action]()

