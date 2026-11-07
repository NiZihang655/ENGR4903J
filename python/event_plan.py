"""Explicit event state contract. Not yet wired to the production day runner.
Physical execution must use a separately validated model binding; display events
never advertise that an electrical fault was simulated.
"""
from dataclasses import dataclass, replace
import math

NODES={'PV1','PV2','WT1','Gen1','Gen2','DESD1','DESD2','DESD3','DESD4','Hospital','CommCenter','ResArea1','ResArea2','GRID'}
TARGETS=NODES|{f'F{i}' for i in range(101,116)}
COLORS={'normal':128,'limited':32,'fault':0}

@dataclass(frozen=True)
class State:
    permitted: bool=True
    connected: bool=True
    fault: bool=False
    capacity: float=1.0
    demand: float=1.0
    repairing: bool=False
    shed: bool=False


def transition(state,kind,value=True):
    if kind in {'fault','connected','permitted','repairing','shed'}:
        if type(value) is not bool:raise ValueError('状态值必须为布尔值')
        if kind=='fault' and value is False:raise ValueError('清除故障必须使用 repair_complete')
        if kind=='connected' and value and state.fault:raise ValueError('未修复故障不能重新连接')
        return replace(state,**{kind:value})
    if kind=='repair_complete':
        if value is not True:raise ValueError('repair_complete需要true')
        # Repair completion does not reconnect or restore capacity automatically.
        return replace(state,fault=False,repairing=False)
    if kind in {'capacity','demand'}:
        if type(value) not in (int,float) or not math.isfinite(value) or not 0<=value<=1:
            raise ValueError('倍率必须是0到1之间的有限数值')
        return replace(state,**{kind:float(value)})
    raise ValueError('未知事件类型: '+str(kind))


def appearance(state):
    # Isolation has priority; a red preview requires a separate playback cue.
    if not state.connected or not state.permitted or state.shed:return 'off'
    if state.fault:return 'fault'
    return 'limited' if state.capacity<1 else 'normal'


def led(state,flow_w,rated_w,forward=0,deadband_w=1,previous_direction=None):
    if not all(math.isfinite(x) for x in (flow_w,rated_w,deadband_w)) or rated_w<=0 or deadband_w<0:
        raise ValueError('功率和额定值无效')
    if forward not in (0,1) or previous_direction not in (None,0,1):raise ValueError('方向字节无效')
    direction=previous_direction if abs(flow_w)<=deadband_w and previous_direction is not None else (forward if flow_w>=0 else 1-forward)
    visual=appearance(state)
    if visual=='off':return (direction,0,0,0,0)
    if visual=='fault':return (direction,0,255,35,45)
    if abs(flow_w)<=deadband_w:return (direction,COLORS[visual],80,35,45)
    load=min(abs(flow_w)/rated_w,1)
    return (direction,COLORS[visual],round(80+175*load),35,round(45-42*load))


def compile_plan(plan):
    if set(plan)!={'schema','days','events'} or plan['schema']!='event_plan_v1':raise ValueError('事件计划格式无效')
    days=plan['days']
    if type(days) is not int or not 1<=days<=5:raise ValueError('days必须为1至5')
    if not isinstance(plan['events'],list) or len(plan['events'])>4096:raise ValueError('事件列表无效')
    seen=set();prepared=[]
    for e in plan['events']:
        if set(e)!={'minute','order','target','kind','value','reason','mode'}:raise ValueError('事件字段不完整或未知')
        if type(e['minute']) is not int or not 0<=e['minute']<days*1440:raise ValueError('分钟越界')
        if type(e['order']) is not int or e['order']<0:raise ValueError('顺序必须非负整数')
        if e['target'] not in TARGETS:raise ValueError('未知对象')
        if e['mode']!='display':raise ValueError('此合同尚未绑定物理模型，physical模式拒绝执行')
        if not isinstance(e['reason'],str) or not e['reason'].strip():raise ValueError('请填写原因')
        key=(e['minute'],e['order'],e['target'])
        if key in seen:raise ValueError('同刻同对象顺序冲突')
        seen.add(key);prepared.append(dict(e))
    states={x:State() for x in TARGETS};trace=[]
    for e in sorted(prepared,key=lambda x:(x['minute'],x['order'],x['target'])):
        before=states[e['target']];after=transition(before,e['kind'],e['value']);states[e['target']]=after
        trace.append({**e,'before':before.__dict__,'after':after.__dict__,'appearance':appearance(after)})
    return {'schema':'event_trace_v1','days':days,'physical_executed':False,'trace':trace}
