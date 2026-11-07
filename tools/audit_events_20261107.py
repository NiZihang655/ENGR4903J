from pathlib import Path
import hashlib,json,datetime,re,csv
V=Path(__file__).resolve().parents[1];R=V.parent;O=V/'evidence/events_20261107';O.mkdir(parents=True,exist_ok=True)
files=['python/scenario.py','python/device_mapping.py','python/sandbox.py','python/service.py','python/integrated_playback.py','matlab/common/read_day_configuration.m','matlab/common/prepare_day_inputs.m','labview/Controller.vi','labview/Day_Control_Panel.vi','labview/Day_Build_Request.vi']
manifest=[]
for n in files:
 p=V/n;q=O/'before'/n;q.parent.mkdir(parents=True,exist_ok=True)
 if not q.exists():q.write_bytes(p.read_bytes())
 manifest.append({'path':n,'sha256':hashlib.sha256(q.read_bytes()).hexdigest(),'current_sha256':hashlib.sha256(p.read_bytes()).hexdigest()})
(O/'backup_manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
blocks=[];cur=None
for line,s in enumerate((R/'rainstorm_flood_1min_commands.txt').read_text().splitlines(),1):
 m=re.match(r'# D(\d) (\d\d):(\d\d) (.*)',s)
 if m:
  cur={'line':line,'minute':(int(m[1])-1)*1440+int(m[2])*60+int(m[3]),'description':m[4],'commands':[]};blocks.append(cur)
 elif s.strip() and not s.startswith('#') and cur:
  left,right=s.split('|');cur['commands'].append({'line':line,'bytes':list(map(int,left.split())),'wait_ms':int(right)})
(O/'reference_events.json').write_text(json.dumps(blocks,ensure_ascii=False,indent=2),encoding='utf-8')
with (O/'参考逐事件审计.md').open('w',encoding='utf-8') as f:
 f.write('# 参考逐事件审计\n\n每项保留注释与实际字节，尚未等同可计算事件。当前UI/后端仅单日整数小时；所有D2及以后、分钟事件均缺少直接贯通。\n\n')
 for b in blocks:
  f.write(f"## 第{b['line']}行 / 绝对分钟{b['minute']}\n\n{b['description']}\n\n")
  f.write('设备：'+', '.join(str(x['bytes'][0]) for x in b['commands'])+'\n\n')
  f.write('LED字节（ID,方向,颜色,亮度,参数35位置,速度）：'+str([x['bytes'] for x in b['commands'] if x['bytes'][0]>=101])+'\n\n')
 f.write('## 明确冲突\n\n文件头160与正文32不一致；D3 10:10故障110在10:15被普通功率刷新覆盖；D4 13:30隔离维修106显示黄色，按新合同应仍熄灭；D5最终全亮覆盖全部状态。SOC/发电机百分比是剧本叙述，不能作为优化器强制结果。\n')
(O/'progress.json').write_text(json.dumps({'status':'in_progress','completed':['backup','reference_full_parse','legacy_contract_review'],'pending':['UI plan integration','minute physical adapter','multi-day runner','real simulation','native playback loopback']},indent=2))
print(len(blocks),'reference event groups archived')
