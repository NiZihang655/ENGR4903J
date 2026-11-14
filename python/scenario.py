"""Validated 24-hour scenario compiler. Pure Python, no MATLAB dependency."""
from __future__ import annotations

import copy
import hashlib
import json
import math
import re
from pathlib import Path

HOURS = 24
STORAGE_IDS = tuple(f'DESD{i}' for i in range(1,5))
STORAGE_MIN_WH = (0.,0.,0.,0.)
STORAGE_MAX_WH = (12000.,9000.,16000.,10000.)
STORAGE_DEFAULT_WH = (200.,0.,100.,800.)
STORAGE_DEFAULT_SOC = tuple(100*(e-lo)/(hi-lo) for e,lo,hi in zip(STORAGE_DEFAULT_WH,STORAGE_MIN_WH,STORAGE_MAX_WH))


def storage_initialization(scenario):
    from project_config import settings
    cfg=settings()
    rows=scenario['initial'].get('storage')
    profile = cfg.get('storage_profile')
    if profile in ('rated_soc_terminal50_v2', 'rated_soc_floor10_v3'):
        floor = 0.10 if profile == 'rated_soc_floor10_v3' else 0.20
        values=(50.,)*4 if rows is None else tuple(next(r['soc_percent'] for r in rows if r['id']==name) for name in STORAGE_IDS)
        if any(abs(p-50)>1e-9 for p in values):
            raise ScenarioError('The current SOC algorithm requires all four initial SOC values to be 50%.')
        cap=list(STORAGE_MAX_WH)
        return dict(contract=profile,source='fixed_initial_and_terminal_50_percent',
                    order=list(STORAGE_IDS),soc_percent=list(values),E_capacity_Wh=cap,
                    E_init_Wh=[0.5*c for c in cap],E_target_Wh=[0.5*c for c in cap],
                    E_min_Wh=[floor*c for c in cap],E_max_Wh=[0.8*c for c in cap])
    values=STORAGE_DEFAULT_SOC if rows is None else tuple(next(r['soc_percent'] for r in rows if r['id']==name) for name in STORAGE_IDS)
    energy=[e if p==default else lo+p/100*(hi-lo) for p,default,e,lo,hi in zip(values,STORAGE_DEFAULT_SOC,STORAGE_DEFAULT_WH,STORAGE_MIN_WH,STORAGE_MAX_WH)]
    return dict(contract='initial_soc_v1',source='legacy_model_default' if rows is None else 'explicit_soc_percent',
                order=list(STORAGE_IDS),soc_percent=list(values),E_init_Wh=energy,E_min_Wh=list(STORAGE_MIN_WH),E_max_Wh=list(STORAGE_MAX_WH))
AGENTS = ["PVAgent1", "LoadAgent1", "GenAgent1", "WTAgent1", "LoadAgent2",
          "DESDAgent1", "DESDAgent2", "GenAgent2", "LoadAgent3", "DESDAgent3",
          "PVAgent2", "DESDAgent4", "LoadAgent4"]
COMPONENTS = {
    "PV1": ("PVAgent1", "PV_profile", 1),
    "PV2": ("PVAgent2", "PV_profile", 2),
    "Hospital": ("LoadAgent2", "Load_profile", 2),
    "CommCenter": ("LoadAgent4", "Load_profile", 4),
    "ResArea1": ("LoadAgent1", "Load_profile", 1),
    "ResArea2": ("LoadAgent3", "Load_profile", 3),
}
ELECTRICAL = {f"E_{name}": name for name in COMPONENTS}
COMMUNICATION = {f"C{i:02d}_{j:02d}": (i - 1, j - 1)
                 for i in range(1, 14) for j in range(i + 1, 14)}


class ScenarioError(ValueError):
    pass


def strict_json(text):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ScenarioError(f"duplicate JSON key: {key}")
            result[key] = value
        return result
    try:
        return json.loads(text, object_pairs_hook=pairs,
                          parse_constant=lambda x: (_ for _ in ()).throw(ScenarioError(f"nonfinite number: {x}")))
    except (ValueError, UnicodeError) as exc:
        raise ScenarioError(str(exc)) from exc


def _keys(value, required, optional=(), label="object"):
    if not isinstance(value, dict):
        raise ScenarioError(f"{label}: expected object")
    missing = set(required) - value.keys()
    extra = value.keys() - set(required) - set(optional)
    if missing or extra:
        raise ScenarioError(f"{label}: missing={sorted(missing)}, unknown={sorted(extra)}")


def _value(kind, target, prop, value):
    if kind == 'storage':
        if target not in STORAGE_IDS or prop!='soc_percent':
            raise ScenarioError('storage: expected DESD1..DESD4 and soc_percent')
        if type(value) not in (int,float) or not math.isfinite(value) or not 0<=value<=100:
            raise ScenarioError(f'{target}.soc_percent: expected finite JSON number in [0,100], 50 means 50%')
        return
    registries = {"component": COMPONENTS, "electrical_edge": ELECTRICAL,
                  "communication_edge": COMMUNICATION}
    if not isinstance(kind, str) or kind not in registries:
        raise ScenarioError(f"unknown object_type: {kind!r}")
    if not isinstance(target, str) or target not in registries[kind]:
        raise ScenarioError(f"unknown {kind} id: {target!r}")
    allowed = {"enabled", "power_scale"} if kind == "component" else {"closed"}
    if not isinstance(prop, str) or prop not in allowed:
        raise ScenarioError(f"invalid property {prop!r} for {kind}")
    if prop in {"enabled", "closed"}:
        if type(value) is not bool:
            raise ScenarioError(f"{target}.{prop}: expected JSON boolean")
    elif type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= 1:
        raise ScenarioError(f"{target}.power_scale: expected finite number in [0, 1]")


def scenario_from_tables(scenario):
    """Convert native LabVIEW string tables to the canonical typed scenario.

    Empty rows are ignored, but partially completed rows are rejected with row numbers.
    Strings are serialized by LabVIEW Flatten To JSON, never interpolated as JSON code.
    """
    _keys(scenario, ("schema_version", "scenario_id", "horizon_hours", "input_format",
                     "initial_table", "event_table"), label="table scenario")
    if scenario["input_format"] != "table_v1":
        raise ScenarioError("input_format must be table_v1")
    result = {key: copy.deepcopy(scenario[key])
              for key in ("schema_version", "scenario_id", "horizon_hours")}
    groups = {"component": "components", "electrical_edge": "electrical_edges",
              "communication_edge": "communication_edges"}
    result.update(initial={name: [] for name in groups.values()}, events=[])
    initial_objects = {}
    for table_name, width in (("initial_table", 4), ("event_table", 5)):
        rows = scenario[table_name]
        if not isinstance(rows, list) or len(rows) > 4096:
            raise ScenarioError(f"{table_name}: expected at most 4096 rows")
        for index, row in enumerate(rows, 1):
            label = f"{table_name} row {index}"
            if not isinstance(row, list) or len(row) != width or any(type(cell) is not str for cell in row):
                raise ScenarioError(f"{label}: expected {width} string cells")
            cells = [cell.strip() for cell in row]
            if not any(cells):
                continue
            if not all(cells):
                raise ScenarioError(f"{label}: incomplete row")
            kind, target, prop, text_value = cells[-4:]
            if kind == 'display_feeder':
                if table_name != 'event_table':raise ScenarioError('display_feeder只能填入事件表')
                match=re.fullmatch(r'(\d{1,2}):(\d{2})',cells[0])
                if not match or int(match[1])>=24 or int(match[2])>=60:raise ScenarioError('展示时间请填HH:MM，范围00:00至23:59')
                payload=strict_json(text_value)
                _keys(payload,('value','reason'),label='display_feeder value')
                result.setdefault('display_events',[]).append(dict(minute=int(match[1])*60+int(match[2]),order=index,target=target,kind=prop,value=payload['value'],reason=payload['reason'],mode='display'))
                continue
            try:
                value = strict_json(text_value)
                _value(kind, target, prop, value)
            except ScenarioError as exc:
                raise ScenarioError(f"{label}: {exc}") from exc
            if table_name == "event_table":
                if kind=='storage':raise ScenarioError(f'{label}: initial SOC cannot be an hourly event')
                clock = re.fullmatch(r"([0-9]{1,2}):([0-9]{2})", cells[0])
                if clock:
                    hour = int(clock[1])
                    if not 0 <= hour < HOURS or clock[2] != "00":
                        raise ScenarioError(f"{label}: physical events require whole hours, 00:00 to 23:00")
                elif re.fullmatch(r"(?:0|[1-9][0-9]*)", cells[0]) and 0 <= int(cells[0]) < HOURS:
                    hour = int(cells[0])  # Preserve existing integer-hour inputs.
                else:
                    raise ScenarioError(f"{label}: time must be HH:00 in [00:00, 23:00] or an integer hour in [0, 23]")
                result["events"].append(dict(hour=hour, object_type=kind,
                                             object_id=target, property=prop, value=value))
            else:
                if kind=='storage':
                    result['initial'].setdefault('storage',[])
                    groups['storage']='storage'
                key = (kind, target)
                target_row = initial_objects.get(key)
                if target_row is None:
                    target_row = {"id": target}
                    initial_objects[key] = target_row
                    result["initial"][groups[kind]].append(target_row)
                if prop in target_row:
                    raise ScenarioError(f"{label}: duplicate initial property {target}.{prop}")
                target_row[prop] = value
    return result


def normalize(scenario):
    if isinstance(scenario, dict) and "input_format" in scenario:
        scenario = scenario_from_tables(scenario)
    _keys(scenario, ("schema_version", "scenario_id", "horizon_hours", "initial", "events"), ("display_events", "forecast_sha256"))
    if type(scenario["schema_version"]) is not int or scenario["schema_version"] != 1:
        raise ScenarioError("schema_version must be integer 1")
    if type(scenario["horizon_hours"]) is not int or scenario["horizon_hours"] != HOURS:
        raise ScenarioError("horizon_hours must be integer 24")
    if not isinstance(scenario["scenario_id"], str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", scenario["scenario_id"]):
        raise ScenarioError("scenario_id must contain 1..64 ASCII letters, digits, '_' or '-'")
    _keys(scenario["initial"], (), ("components", "electrical_edges", "communication_edges", "storage"), "initial")
    normalized = copy.deepcopy(scenario)
    if 'forecast_sha256' in normalized and not re.fullmatch(r'[0-9a-f]{64}', str(normalized['forecast_sha256'])):
        raise ScenarioError('forecast_sha256 must be a SHA-256 digest')
    if 'display_events' in normalized:
        from event_plan import compile_plan
        try:
            events=normalized['display_events']
            if not isinstance(events,list) or any(not isinstance(e,dict) or not str(e.get('target','')).startswith('F') for e in events):
                raise ValueError('本阶段仅支持独立馈线展示事件')
            compile_plan(dict(schema='event_plan_v1',days=1,events=events))
            normalized['display_events']=sorted(events,key=lambda e:(e['minute'],e['order'],e['target']))
        except (ValueError,TypeError,KeyError) as exc:raise ScenarioError(str(exc)) from exc
    if 'storage' in normalized['initial']:
        rows=normalized['initial']['storage']
        if not isinstance(rows,list) or len(rows)!=4:
            raise ScenarioError('initial.storage must contain exactly four complete DESD entries; omit the whole field for legacy defaults')
        seen_storage=set()
        for row in rows:
            _keys(row,('id','soc_percent'),label='initial.storage')
            _value('storage',row['id'],'soc_percent',row['soc_percent'])
            if row['id'] in seen_storage:raise ScenarioError('duplicate storage id: '+row['id'])
            seen_storage.add(row['id'])
        rows.sort(key=lambda x:x['id'])
    for group, kind in (("components", "component"), ("electrical_edges", "electrical_edge"),
                        ("communication_edges", "communication_edge")):
        rows = normalized["initial"].setdefault(group, [])
        if not isinstance(rows, list):
            raise ScenarioError(f"initial.{group}: expected array")
        seen = set()
        for row in rows:
            props = ("enabled", "power_scale") if kind == "component" else ("closed",)
            _keys(row, ("id",), props, f"initial.{group}")
            if len(row) == 1:
                raise ScenarioError("initial row needs at least one property")
            for prop in row.keys() - {"id"}:
                _value(kind, row["id"], prop, row[prop])
            if row["id"] in seen:
                raise ScenarioError(f"duplicate initial object: {row['id']}")
            seen.add(row["id"])
        rows.sort(key=lambda row: row["id"])
    events = normalized["events"]
    if not isinstance(events, list) or len(events) > 4096:
        raise ScenarioError("events must be an array of at most 4096 events")
    seen = set()
    for event in events:
        _keys(event, ("hour", "object_type", "object_id", "property", "value"), label="event")
        hour = event["hour"]
        if type(hour) is not int or not 0 <= hour < HOURS:
            raise ScenarioError("event.hour must be integer in [0, 23]")
        _value(event["object_type"], event["object_id"], event["property"], event["value"])
        if event['object_type']=='storage':raise ScenarioError('Initial SOC is not an hourly event')
        key = (hour, event["object_type"], event["object_id"], event["property"])
        if key in seen:
            raise ScenarioError(f"conflicting simultaneous event: {key}")
        seen.add(key)
    events.sort(key=lambda e: (e["hour"], e["object_type"], e["object_id"], e["property"]))
    return normalized


def _connected(a):
    reached, pending = {0}, [0]
    while pending:
        node = pending.pop()
        for other, linked in enumerate(a[node]):
            if linked and other not in reached:
                reached.add(other)
                pending.append(other)
    return len(reached) == len(a)


def compile_scenario(scenario):
    scenario = normalize(scenario)
    canonical = json.dumps(scenario, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    from project_config import settings
    algorithm_identity=settings().get('algorithm_identity')
    if algorithm_identity:
        canonical += '\nalgorithm=' + algorithm_identity
    state = {("component", name): {"enabled": True, "power_scale": 1.0} for name in COMPONENTS}
    state.update({("electrical_edge", name): {"closed": True} for name in ELECTRICAL})
    state.update({("communication_edge", name): {"closed": True} for name in COMMUNICATION})
    for group, kind in (("components", "component"), ("electrical_edges", "electrical_edge"),
                        ("communication_edges", "communication_edge")):
        for row in scenario["initial"][group]:
            state[(kind, row["id"])].update({k: v for k, v in row.items() if k != "id"})
    profiles = {name: {"id": name, "agent": info[0], "forecast_field": info[1],
                       "forecast_row": info[2], "electrical_edge": f"E_{name}",
                       "enabled": [], "power_scale": [], "closed": [], "effective_scale": []}
                for name, info in COMPONENTS.items()}
    a_flat, w_flat, edge_profiles = [], [], {name: [] for name in COMMUNICATION}
    for hour in range(HOURS):
        for event in scenario["events"]:
            if event["hour"] == hour:
                state[(event["object_type"], event["object_id"])][event["property"]] = event["value"]
        for name, profile in profiles.items():
            component = state[("component", name)]
            closed = state[("electrical_edge", f"E_{name}")]["closed"]
            for prop in ("enabled", "power_scale"):
                profile[prop].append(component[prop])
            profile["closed"].append(closed)
            profile["effective_scale"].append(float(component["enabled"] * component["power_scale"] * closed))
        a = [[0] * 13 for _ in range(13)]
        for edge, (i, j) in COMMUNICATION.items():
            closed = state[("communication_edge", edge)]["closed"]
            edge_profiles[edge].append(closed)
            a[i][j] = a[j][i] = int(closed)
        if not _connected(a):
            raise ScenarioError(f"communication graph disconnected at hour {hour}; island scheduling is not supported")
        degree = [sum(row) for row in a]
        epsilon = 1.0 / (max(degree) + 1)
        # Flat h,j,i order is deliberately MATLAB column-major: reshape(...,13,13,24).
        for j in range(13):
            for i in range(13):
                a_flat.append(a[i][j])
                w_flat.append((1 - epsilon * degree[i]) if i == j else epsilon * a[i][j])
    return {"schema_version": 1, "scenario_id": scenario["scenario_id"], "horizon_hours": HOURS,
            "scenario_sha256": hashlib.sha256(canonical.encode()).hexdigest(),
            "mapping_profile": "report16_v1",
            "storage_initialization": storage_initialization(scenario),
            "scenario": scenario, "agent_order": AGENTS, "components": list(profiles.values()),
            "A_flat": a_flat, "W_flat": w_flat,
            "communication_edges": [{"id": key, "indices": [i + 1, j + 1], "closed": edge_profiles[key]}
                                    for key, (i, j) in COMMUNICATION.items()]}


def load_scenario(path):
    return strict_json(Path(path).read_text(encoding="utf-8-sig"))


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    temporary.replace(path)
