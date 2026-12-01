"""Freeze editable multi-day inputs for the native solver, independently of playback."""
import hashlib
import json
import re
import tempfile
import uuid
from copy import deepcopy
from pathlib import Path

import forecast_editor as forecasts
from project_config import ROOT, settings
from recovery_events import compile_event_table, daily_consensus_event_table
from scenario import ScenarioError, write_json


def new_scene(days, template=False):
    if template and days != 5:
        raise ScenarioError("Load the recovery template at five days, then resize it.")
    scene = dict(days=days, playback_ms=settings()["demo_duration_ms"],
                 shared=forecasts.selected_digest(), overrides={},
                 events=daily_consensus_event_table() if template else [],
                 terminal_soc_percent=50 if template else None)
    validate(scene)
    return scene


def check_scope(scope, days):
    if scope != 'shared' and (not re.fullmatch(r'D[1-9][0-9]*', scope) or int(scope[1:]) > days):
        raise ScenarioError(f"Invalid profile scope {scope} for {days} days.")


def validate(scene):
    fields = {'days','playback_ms','shared','overrides','events','terminal_soc_percent'}
    if not isinstance(scene, dict) or set(scene) != fields:
        raise ScenarioError(f"Expected scene fields: {', '.join(sorted(fields))}.")
    if not isinstance(scene['overrides'], dict):
        raise ScenarioError("Expected a dictionary of day-specific forecast hashes.")
    schedule = compile_event_table(scene['events'], days=scene['days'], allow_empty=True)
    if type(scene['playback_ms']) is not int or scene['playback_ms'] < len(schedule):
        raise ScenarioError("Allow at least one playback millisecond per scenario hour.")
    target = scene['terminal_soc_percent']
    if target is not None and (type(target) not in (int, float) or not 10 <= target <= 80):
        raise ScenarioError("Optional daily target must lie within the 10–80% storage bounds.")
    for scope, digest in scene['overrides'].items():
        check_scope(scope, scene['days'])
        if scope == 'shared':
            raise ScenarioError("Use the shared field for the common forecast.")
        forecasts.snapshot(digest)
    if scene['shared'] is not None:
        forecasts.snapshot(scene['shared'])
    return schedule


def resize(scene, days, apply=False):
    validate(scene)
    if type(days) is not int or days < 1:
        raise ScenarioError("Expected a positive number of days.")
    events = [r for r in scene['events'] if any(c.strip() for c in r)
              and int(r[0].strip().split()[0][1:]) > days]
    scopes = [k for k in scene['overrides'] if int(k[1:]) > days]
    changes = dict(removed_events=events, removed_profiles=scopes)
    if not apply:
        return changes
    result = deepcopy(scene)
    result.update(days=days, events=[r for r in result['events'] if r not in events])
    for scope in scopes:
        del result['overrides'][scope]
    validate(result)
    return result


def source(scene, scope):
    check_scope(scope, scene['days'])
    digest = scene['overrides'].get(scope, scene['shared'])
    if digest is not None:
        return forecasts.snapshot(digest)
    return Path(settings().get('model_source') or ROOT/'simulink')/'Output'/'forecasted_data_1h.mat'


def set_profile(scene, scope, digest):
    check_scope(scope, scene['days'])
    result = deepcopy(scene)
    if scope == 'shared':
        result['shared'] = digest
    elif digest is None:
        result['overrides'].pop(scope, None)
    else:
        result['overrides'][scope] = digest
    validate(result)
    return result


def freeze(scene, job, *, daily_consensus=False):
    scene = deepcopy(scene)
    schedule = validate(scene)
    if daily_consensus:
        # Connection changes persist in the compiled schedule. Keep forecast
        # multipliers hourly; only electrical access is fixed at midnight.
        for start in range(0,len(schedule),24):
            end = schedule[start+23]
            for hour in schedule[start:start+24]:
                for key in ("eligible","generators","connected_storage","grid_available","grid_tie_closed","standby_allowed"):
                    hour[key] = deepcopy(end[key])
                hour["renewable_connected"] = {k:v>0 for k,v in end["renewable_factors"].items()}
    job = Path(job).resolve()
    job.parent.mkdir(parents=True, exist_ok=True)
    if job.exists():
        raise FileExistsError(job)
    with tempfile.TemporaryDirectory(dir=job.parent) as tmp:
        staged = Path(tmp)/'inputs'
        (staged/'profiles').mkdir(parents=True)
        days = []
        cache = {}
        for number in range(1, scene['days'] + 1):
            scope = f'D{number}'
            path = source(scene, scope)
            if path not in cache:
                data = path.read_bytes()
                digest = hashlib.sha256(data).hexdigest()
                expected = scene['overrides'].get(scope, scene['shared'])
                if expected is not None and expected != digest:
                    raise ScenarioError("Forecast changed during freeze.")
                rel = f'profiles/{digest}.mat'
                (staged/rel).write_bytes(data)
                cache[path] = dict(sha256=digest, file=rel)
            days.append(dict(day=number, source=scope if scope in scene['overrides'] else 'shared',
                             **cache[path]))
        write_json(staged/'scenario.json', scene)
        write_json(staged/'hours.json', [{**s, 'connected_storage':sorted(s['connected_storage'])}
                                         for s in schedule])
        receipt = dict(schema='native_multiday_inputs_v1', job_id=job.name, days=days,
                       hours=len(schedule), playback_ms=scene['playback_ms'],
                       storage_bounds_percent=[10, 80], daily_target_percent=scene['terminal_soc_percent'],
                       simulation_executed=False)
        write_json(staged/'input_receipt.json', receipt)
        staged.rename(job)
    return receipt


def open_editor(scene, scope, runner):
    baseline = source(scene, scope)
    folder = forecasts.FOLDER/'multiday'/uuid.uuid4().hex
    folder.mkdir(parents=True)
    editor_path = folder/'editor.mat'
    result = forecasts.edit_files(runner, lambda *_: None, baseline, editor_path, folder/'baseline.mat')
    initial_editor_sha256 = hashlib.sha256(editor_path.read_bytes()).hexdigest() if editor_path.is_file() else None
    write_json(folder/'session.json', dict(
        scope=scope,
        source_sha256=hashlib.sha256(baseline.read_bytes()).hexdigest(),
        initial_editor_sha256=initial_editor_sha256,
    ))
    return {**result, 'session':str(folder)}


def session_status(folder):
    folder = Path(folder)
    session_file = folder / 'session.json'
    editor_file = folder / 'editor.mat'
    if not session_file.is_file() or not editor_file.is_file():
        return 'missing'
    session = json.loads(session_file.read_text(encoding='utf-8'))
    initial = session.get('initial_editor_sha256')
    current = hashlib.sha256(editor_file.read_bytes()).hexdigest()
    if initial and current != initial:
        return 'pending_load'
    return 'editing'


def load_editor(scene, folder, runner):
    folder = Path(folder)
    session = json.loads((folder/'session.json').read_text(encoding='utf-8'))
    scope = session['scope']
    if hashlib.sha256(source(scene,scope).read_bytes()).hexdigest() != session['source_sha256']:
        raise ScenarioError("The source changed since this editor opened; reopen the selected day.")
    digest = forecasts.import_files(runner, lambda *_: None, folder/'editor.mat', folder/'baseline.mat')
    return set_profile(scene, scope, digest)
