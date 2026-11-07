from pathlib import Path
import json,hashlib,shutil
V=Path('weekly/v5_sandbox_preflight');O=V/'evidence/events_20261107_stage2';O.mkdir(exist_ok=True)
files=['python/scenario.py','python/sandbox.py'];m=[]
for n in files:
 p=V/n;q=O/'before'/n;q.parent.mkdir(parents=True,exist_ok=True);assert not q.exists();shutil.copy2(p,q);m.append(dict(file=n,sha256=hashlib.sha256(p.read_bytes()).hexdigest()))
(O/'backup_manifest.json').write_text(json.dumps(m,indent=2))
p=V/'python/scenario.py';s=p.read_text(encoding='utf-8-sig')
s=s.replace('            try:\n                value = strict_json(text_value)', '''            if kind == 'display_feeder':
                if table_name != 'event_table':raise ScenarioError('display_feeder只能填入事件表')
                match=re.fullmatch(r'(\\d{1,2}):(\\d{2})',cells[0])
                if not match or int(match[1])>=24 or int(match[2])>=60:raise ScenarioError('展示时间请填HH:MM，范围00:00至23:59')
                payload=strict_json(text_value)
                _keys(payload,('value','reason'),label='display_feeder value')
                result.setdefault('display_events',[]).append(dict(minute=int(match[1])*60+int(match[2]),order=index,target=target,kind=prop,value=payload['value'],reason=payload['reason'],mode='display'))
                continue
            try:
                value = strict_json(text_value)''')
s=s.replace('_keys(scenario, ("schema_version", "scenario_id", "horizon_hours", "initial", "events"))','_keys(scenario, ("schema_version", "scenario_id", "horizon_hours", "initial", "events"), ("display_events",))')
s=s.replace('    normalized = copy.deepcopy(scenario)','''    normalized = copy.deepcopy(scenario)
    if 'display_events' in normalized:
        from event_plan import compile_plan
        try:
            events=normalized['display_events']
            if not isinstance(events,list) or any(not isinstance(e,dict) or not str(e.get('target','')).startswith('F') for e in events):
                raise ValueError('本阶段仅支持独立馈线展示事件')
            compile_plan(dict(schema='event_plan_v1',days=1,events=events))
            normalized['display_events']=sorted(events,key=lambda e:(e['minute'],e['order'],e['target']))
        except (ValueError,TypeError,KeyError) as exc:raise ScenarioError(str(exc)) from exc''')
p.write_text(s,encoding='utf-8')
p=V/'python/sandbox.py';s=p.read_text(encoding='utf-8-sig')
s=s.replace('    blocks=[];ledger=[];last={};width=step_seconds//60\n    for start in range(0,86400,step_seconds):','''    from event_plan import State, compile_plan, appearance
    display_events=actual['scenario'].get('display_events',[])
    display_trace=compile_plan(dict(schema='event_plan_v1',days=1,events=display_events))['trace']
    states={};event_index=0
    boundaries=sorted(set(range(0,86401,step_seconds))|{e['minute']*60 for e in display_events})
    blocks=[];ledger=[];last={}
    for start,end in zip(boundaries,boundaries[1:]):''')
s=s.replace('        end=start+step_seconds;begin=start//60;stop=end//60;hour=start//3600','        begin=start//60;stop=end//60;hour=start//3600; width=(end-start)//60')
s=s.replace('        current=_parameters(records,topology)','''        current=_parameters(records,topology)
        applied=[]
        while event_index<len(display_trace) and display_trace[event_index]['minute']*60<=start:
            event=display_trace[event_index];states[event['target']]=State(**event['after']);applied.append(event);event_index+=1
        for target,state in states.items():
            dev=int(target[1:]);old=current[dev];visual=appearance(state)
            # Retain physical endpoint isolation: a normal overlay cannot energise it.
            if visual=='off':current[dev]=(old[0],0,0,0,0)
            elif visual=='fault':current[dev]=(old[0],0,255,35,45)
            elif old[2]>0:current[dev]=(old[0],32 if visual=='limited' else 128,*old[2:])''')
s=s.replace('records=records))','records=records,display_events_applied=applied,display_states={k:v.__dict__ for k,v in states.items()}))')
s=s.replace("    write_json(output/'commands_manifest.json',manifest)","    manifest['display_event_count']=len(display_events)\n    manifest['display_events_are_physical']=False\n    write_json(output/'event_trace.json',dict(schema='event_trace_v1',physical_executed=False,trace=display_trace))\n    write_json(output/'commands_manifest.json',manifest)")
p.write_text(s,encoding='utf-8')
