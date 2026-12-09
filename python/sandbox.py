"""Verified timed CSV -> existing sandbox TXT protocol. No network transmission."""
from pathlib import Path
import hashlib
import json
import math

from day_results import ALL_POWER_NODES, _read_trace, build_result_payload
from scenario import compile_scenario, strict_json, write_json
from project_config import ROOT, settings
import device_mapping as mapping

DEVICE_IDS = set(range(101,116)) | set(range(51,55)) | {81,91}


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read_commands(path):
    rows=[]
    for number,line in enumerate(Path(path).read_text(encoding='utf-8-sig').splitlines(),1):
        if not line.strip() or line.lstrip().startswith('#'):continue
        left,sep,right=line.partition('|')
        values=left.split()
        if sep!='|' or len(values)!=6:raise ValueError(f'Invalid command line {number}')
        dev,*args=map(int,values);wait=int(right.strip())
        if dev not in DEVICE_IDS or any(not 0<=x<=255 for x in args) or wait<0:
            raise ValueError(f'Invalid device/byte/wait at line {number}')
        if dev in range(51,55) and args[0]>100:raise ValueError('SOC byte exceeds 100')
        rows.append((dev,*args,wait))
    return rows


def _parameters(records,topology, *, branch_flows=None, building_records=None):
    commands={}
    endpoints = {name: (records[name], cfg['type']) for name, cfg in topology['nodes'].items()}
    # A passive junction contributes no device injection or switch condition.
    for junction in topology.get('junctions', ()):
        endpoints[junction] = ({'P': 0, 'status': 'NORMAL'}, 'Junction')
    flows = dict(branch_flows or {})
    # The transformer has no injection between the two series feeders.
    grid = records['GRID']
    flows['115'] = flows.get('115', grid['P']) if grid['status'] == 'NORMAL' else 0.0
    for edge,cfg in topology['feeders'].items():
        f,t=cfg['from'],cfg['to']
        from_node, to_node = endpoints[f], endpoints[t]
        flow = flows.get(cfg.get('series_with', edge))
        load = cfg.get('load_terminal')
        if load is not None:
            # The supply-side device taps the bus. Its isolation switch
            # does not isolate the load terminal displayed on this strip.
            bus = ({'P': 0, 'status': 'NORMAL'}, 'Junction')
            demand = max(0, records[load]['P'])
            if load == f:
                to_node, flow = bus, -demand
            else:
                from_node, flow = bus, demand
        p=mapping.map_feeder(cfg, *from_node, *to_node, branch_flow_w=flow, display=topology['feeder_display'])
        # Legacy mapping used 1=forward; the manual specifies 0=forward.
        direction=topology['direction_forward'] if p.direction==1 else 1-topology['direction_forward']
        commands[int(cfg['device_id'].removeprefix('LED'))]=(direction,p.color,p.brightness,p.length,p.speed)
    for name,cfg in topology['nodes'].items():
        if cfg['type']=='DESD':
            p=mapping.map_desd_oled(records[name])
            # Explicit zero display replaces stale screen content. This is not
            # claimed to be a hardware blanking command (none documented).
            commands[int(cfg['device_id'].removeprefix('SCREEN'))]=(p.battery_pct,p.voltage1,p.voltage2,0,0) if p else (0,0,0,0,0)
        elif cfg['type']=='WT':
            p=mapping.map_wind_turbine(records[name],cfg)
            commands[int(cfg['device_id'].removeprefix('WT'))]=(p.speed,0,0,0,0)
    a,b=mapping.map_io_bitmask(records if building_records is None else building_records,topology)
    commands[int(topology['io_device']['device_id'])]=(a,b,0,0,0)
    return commands


def _changed(dev,old,new):
    if old is None:return True
    if 101<=dev<=115:
        return old[:2]!=new[:2] or old[3]!=new[3] or abs(old[2]-new[2])>10 or abs(old[4]-new[4])>2
    if 51<=dev<=54:return abs(old[0]-new[0])>3 or any(abs(x-y)>5 for x,y in zip(old[1:3],new[1:3]))
    if dev==81:return abs(old[0]-new[0])>3
    return old!=new


def export_commands(folder, *, demo_ms=None, step_seconds=3600, config_path=None, output_dir=None):
    folder=Path(folder).resolve()
    demo_ms=settings()['demo_duration_ms'] if demo_ms is None else demo_ms
    if type(demo_ms) is not int or demo_ms<=0:raise ValueError('demo_ms must be a positive integer')
    if step_seconds not in (60,300,900,1800,3600):raise ValueError('Unsupported playback interval')
    result=strict_json((folder/'run_result.json').read_text(encoding='utf-8'))
    compiled=strict_json((folder/'compiled.json').read_text(encoding='utf-8'))
    if result.get('mapping_profile')!='report16_v1':
        raise ValueError('This is a historical/unknown node mapping. New timed SOC logs and report16_v1 are required; rerun the scenario.')
    actual=compile_scenario(compiled['scenario'])
    if actual['components']!=compiled['components']:
        raise ValueError('Compiled component mapping differs from current mapping')
    build_result_payload(folder,actual['scenario_sha256'])
    config_path=Path(config_path) if config_path else ROOT/'config/sandbox.json'
    topology=json.loads(config_path.read_text(encoding='utf-8'))
    if topology['mapping_profile']!=result['mapping_profile']:raise ValueError('Sandbox mapping mismatch')
    ready=result['ready_start_sim_seconds'];traces={};sources={}
    for name in [*(f'DayPowerW_{n}' for n in ALL_POWER_NODES),
                 *(f'DaySOCPercent_DESD{i}' for i in range(1,5)),
                 *(f'DayVoltageV_DESD{i}' for i in range(1,5))]:
        traces[name]=[r[2] for r in _read_trace(folder,name,ready)]
        sources[name+'.csv']=sha(folder/(name+'.csv'))
    for i in range(1,5):
        if any(not -1e-8<=v<=100+1e-8 for v in traces[f'DaySOCPercent_DESD{i}']):
            raise ValueError('SOC outside percentage range')
        if compiled.get('storage_initialization',{}).get('contract')=='rated_soc_floor10_v3':
            if min(traces[f'DaySOCPercent_DESD{i}']) < 10-1e-6:
                raise ValueError(f'DESD{i}: measured SOC below the 10% floor')
    profiles={c['id']:c for c in compiled['components']}
    from event_plan import State, compile_plan, appearance
    display_events=actual['scenario'].get('display_events',[])
    display_trace=compile_plan(dict(schema='event_plan_v1',days=1,events=display_events))['trace']
    states={};event_index=0
    def interval_records(start,end):
        begin=start//60;stop=end//60;hour=start//3600; width=(end-start)//60
        records={}
        for node in ALL_POWER_NODES:
            cfg=topology['nodes'][node]
            # The endpoint at 86400 is validated, never counted as a 1441st
            # one-minute interval. Power is averaged on [start,end).
            raw=sum(traces[f'DayPowerW_{node}'][begin:stop])/width
            power=raw if cfg['type']=='DESD' else abs(raw)
            profile=profiles.get(node)
            status='NORMAL'
            if profile and not profile['enabled'][hour]:status='OFFLINE'
            elif profile and not profile['closed'][hour]:status='ISOLATED'
            record=dict(P=power,status=status,measured_signed_w=raw,
                        power_scale=profile['power_scale'][hour] if profile else 1)
            if cfg['type']=='DESD':
                record['soc_pct']=traces[f'DaySOCPercent_{node}'][begin]
                record['voltage_v']=traces[f'DayVoltageV_{node}'][begin]
            records[node]=record
        # Main-grid measurement is absent. This residual is deliberately
        # marked a visual proxy and ignores network losses.
        residual=sum(records[n]['P'] for n in ALL_POWER_NODES if topology['nodes'][n]['type']=='Load')-sum(records[n]['P'] for n in ALL_POWER_NODES if topology['nodes'][n]['type']!='Load')
        records['GRID']=dict(P=residual,status='NORMAL',provenance='unmeasured_balance_proxy')
        return records

    boundaries=set(range(0,86401,step_seconds))|{e['minute']*60 for e in display_events}
    previous=None
    for start in range(0,86400,60):
        minute_records=interval_records(start,start+60)
        minute_params=_parameters(minute_records,topology)
        # Split at colour, direction and transmission changes even during an hourly block.
        signature=tuple((p[0],p[1],p[2]>0) for dev,p in minute_params.items() if 101<=dev<=115)
        signature += tuple(minute_records[f'DESD{i}']['P']>0 for i in range(1,5))
        if signature!=previous:
            boundaries.add(start)
        previous=signature
    boundaries=sorted(boundaries)
    blocks=[];ledger=[];last={}
    for start,end in zip(boundaries,boundaries[1:]):
        records=interval_records(start,end)
        current=_parameters(records,topology)
        # Mean wattage controls intensity. Preserve the classification at the
        # interval start even if a deadband condition changes sign inside it.
        sample=_parameters(interval_records(start,start+60),topology)
        for dev in range(101,116):
            direction,hue,brightness,length,speed=sample[dev]
            if brightness==0 or current[dev][2]==0:
                current[dev]=sample[dev]
            else:
                current[dev]=(direction,hue,*current[dev][2:])
        applied=[]
        while event_index<len(display_trace) and display_trace[event_index]['minute']*60<=start:
            event=display_trace[event_index];states[event['target']]=State(**event['after']);applied.append(event);event_index+=1
        for target,state in states.items():
            dev=int(target[1:]);old=current[dev];visual=appearance(state)
            # Display permissions can extinguish a line, but annotations must
            # never override its SOC colour or energise an isolated endpoint.
            if visual=='off':current[dev]=(old[0],0,0,0,0)
        # Reassert LEDs and the wind motor hourly, even when unchanged, so a
        # lost start command cannot leave the motor stopped for the whole day.
        refresh=topology['feeder_display'].get('led_refresh_seconds',3600)
        changed=[(dev,p) for dev,p in current.items()
                 if _changed(dev,last.get(dev),p) or ((101<=dev<=115 or dev==81) and start%refresh==0)]
        wait=round(end/86400*demo_ms)-round(start/86400*demo_ms)
        if changed:
            blocks.append(dict(start=start,commands=changed,wait=wait))
            last.update(changed)
        else:
            blocks[-1]['wait']+=wait
        led_values={f'F{dev}':{'hue':p[1],'brightness':p[2]} for dev,p in current.items() if 101<=dev<=115}
        ledger.append(dict(effective_start_seconds=start,effective_end_seconds=end,records=records,feeder_output=led_values,display_events_applied=applied,display_states={k:v.__dict__ for k,v in states.items()}))
    lines=[f'# {topology["feeder_display"]["version"]} job={folder.name} scenario_sha256={actual["scenario_sha256"]}',
           '# Units: W / Wh / SOC percent. Feeder direction and grid balance are visual proxies.',
           '# Display timing: power interval mean; SOC at interval start; final endpoint is validation only.']
    for block in blocks:
        lines.append(f'# Day 1, hour {block["start"]//3600:02d}:{block["start"]%3600//60:02d}')
        for j,(dev,args) in enumerate(block['commands']):
            lines.append(' '.join(map(str,(dev,*args)))+' | '+str(block['wait'] if j==len(block['commands'])-1 else 0))
        lines.append('')
    output=Path(output_dir).resolve() if output_dir else folder
    output.mkdir(parents=True,exist_ok=True)
    target=output/'commands.txt';target.write_text('\n'.join(lines)+'\n',encoding='utf-8')
    rows=read_commands(target)
    assert sum(r[-1] for r in rows)==demo_ms
    assert {r[0] for r in rows}==DEVICE_IDS
    manifest=dict(schema='sandbox_commands_v1',available=True,job_id=folder.name,scenario_sha256=actual['scenario_sha256'],
                  mapping_profile=result['mapping_profile'],mapping_config_sha256=sha(config_path),
                  command_sha256=sha(target),commands_file=str(target),command_count=len(rows),
                  total_wait_ms=sum(r[-1] for r in rows),playback_step_seconds=step_seconds,
                  source_hashes=sources,endpoint_policy='validate 1441; aggregate 1440 minute intervals',
                  power_unit='W',energy_unit='Wh',soc_unit='percent',
                  limitations=['Feeder flows and main-grid balance are visual estimates, not branch measurements.',
                    'Offline OLED is explicitly set to zero; no documented hardware blanking opcode.',
                    'Wind speed is a power-based visual estimate.', 'Physical hardware response requires on-site acceptance.'])
    manifest['display_event_count']=len(display_events)
    manifest['feeder_display']=topology['feeder_display']
    manifest['display_events_are_physical']=False
    write_json(output/'event_trace.json',dict(schema='event_trace_v1',physical_executed=False,trace=display_trace))
    write_json(output/'commands_manifest.json',manifest)
    write_json(output/'display_ledger.json',dict(job_id=folder.name,scenario_sha256=actual['scenario_sha256'],intervals=ledger))
    if output_dir is None:
        write_json(ROOT/'runs/latest_commands.json',manifest)
    return manifest
