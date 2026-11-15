"""Return verified, actual Simulink day samples to the native LabVIEW client.

No MATLAB dependency and no interpolation. The TSV views avoid nested JSON
arrays, which NI's native Unflatten From JSON does not accept as a 2D array.
"""
from __future__ import annotations

import csv
import json
import math
import re
from pathlib import Path

from bridge import MAX_FRAME
from scenario import ScenarioError, compile_scenario, strict_json, write_json

DT = 60
SAMPLES = 1441
TIME_TOLERANCE = 1e-5
PLOT_FIELDS = ("plot_pv1_tsv", "plot_load3_tsv", "plot_pv2_current_tsv", "plot_pv2_switch_tsv")
# Keep native VI legend slots stable; named CSV channels now resolve through
# the corrected report16_v1 role-to-agent map (not through slot indices).
ALL_POWER_NODES = ("PV1", "Hospital", "Gen1", "WT1", "CommCenter", "DESD1", "DESD2",
                   "Gen2", "ResArea1", "DESD3", "PV2", "DESD4", "ResArea2")
EXTRA_POWER_NODES = ("Gen1", "WT1", "DESD1", "DESD2", "Gen2", "DESD3", "DESD4")
ALL_POWER_PLOT = "plot_all_power_tsv"
SOC_PLOT = "plot_soc_tsv"


def display_response(value):
    """Every terminal response replaces the previous native graph data.

    Successful result frames retain their actual samples. Validation, preparation,
    rejection and failure clear the plots instead of showing stale results or
    causing a missing-JSON-path error in the native client.
    """
    if value.get("terminal") is not True:
        return value
    available = (value.get("status") in {"completed", "results"}
                 and value.get("simulation_completed") is True)
    if available:
        if any(not isinstance(value.get(name), str) or not value[name] for name in PLOT_FIELDS):
            raise ValueError("Completed result response is missing native plot data")
        return {**value, "result_available": True}
    return {**value, "result_available": False, "result_all_power_available": False,
            "result_day_end_available": False, "result_day_end": {},
            "result_soc_available": False,
            **dict.fromkeys((*PLOT_FIELDS, ALL_POWER_PLOT, SOC_PLOT), "")}


def _read_trace(folder, name, ready):
    samples = {}
    with (folder / f"{name}.csv").open(newline="", encoding="utf-8-sig") as stream:
        for row in csv.reader(stream):
            if len(row) != 3:
                raise ValueError(f"{name}: expected raw time, effective time, value")
            raw, effective, value = map(float, row)
            if not all(map(math.isfinite, (raw, effective, value))):
                raise ValueError(f"{name}: nonfinite result")
            if effective < -TIME_TOLERANCE or effective > 86400 + TIME_TOLERANCE:
                continue
            index = round(effective / DT)
            if abs(effective - index * DT) > TIME_TOLERANCE:
                raise ValueError(f"{name}: samples are not on the 60 second grid")
            if abs(raw - effective - ready) > TIME_TOLERANCE:
                raise ValueError(f"{name}: raw and effective time disagree")
            if index in samples:
                raise ValueError(f"{name}: duplicate sample at {index * DT} seconds")
            samples[index] = (raw, effective, value)
    if set(samples) != set(range(SAMPLES)):
        raise ValueError(f"{name}: incomplete day: {len(samples)}/{SAMPLES} samples")
    return [samples[i] for i in range(SAMPLES)]


def _tsv(*rows):
    # Rows are graph plots, columns are consecutive one-minute samples.
    return "\n".join("\t".join(format(x, ".17g") for x in row) for row in rows)


def _all_power_fields(folder, ready, reference, traces):
    """Keep old verified jobs readable; never invent missing node samples."""
    extra = [(folder / f"DayPowerW_{node}.csv").is_file() for node in EXTRA_POWER_NODES]
    build = folder / "model_build.json"
    advertised = (build.is_file() and "all_power_nodes" in strict_json(build.read_text(encoding="utf-8")))
    fields = dict(result_all_power_available=False, result_all_power_node_order=[],
                  result_all_power_series_count=0, result_all_power_unit="kW (signed)",
                  plot_all_power_tsv="")
    if not any(extra) and not advertised:
        return fields
    if not all(extra):
        raise ValueError("Incomplete thirteen-node physical power catalog")
    rows = []
    for node in ALL_POWER_NODES:
        name = f"DayPowerW_{node}"
        trace = traces.get(name)
        if trace is None:
            trace = _read_trace(folder, name, ready)
        if any(abs(row[j] - ref[j]) > TIME_TOLERANCE
               for row, ref in zip(trace, reference) for j in (0, 1)):
            raise ValueError(f"{name}: time axis differs from other result channels")
        rows.append([r[2] / 1000 for r in trace])
    return {**fields, "result_all_power_available": True,
            "result_all_power_node_order": list(ALL_POWER_NODES),
            "result_all_power_series_count": len(rows), "plot_all_power_tsv": _tsv(*rows)}


def build_result_payload(folder, expected_sha):
    folder = Path(folder)
    result = strict_json((folder / "run_result.json").read_text(encoding="utf-8"))
    compiled = strict_json((folder / "compiled.json").read_text(encoding="utf-8"))
    digest = compiled['scenario'].get('forecast_sha256')
    if digest:
        import hashlib
        forecast = folder / 'forecast_input.mat'
        if not forecast.is_file() or hashlib.sha256(forecast.read_bytes()).hexdigest() != digest:
            raise ValueError('Saved forecast snapshot does not match the scenario')
    if result.get('mapping_profile') != 'report16_v1':
        raise ValueError('Historical/unknown component mapping: cannot label old curves using the new building names')
    if compiled['components'] != compile_scenario(compiled['scenario'])['components']:
        raise ValueError('Saved component mapping does not match this version')
    actual_sha = compile_scenario(compiled["scenario"])["scenario_sha256"]
    if result.get("scenario_sha256") != expected_sha or actual_sha != expected_sha:
        raise ValueError("Saved result scenario does not match accepted request")
    if compiled.get("scenario_sha256") != expected_sha:
        raise ValueError("Saved compiled scenario identity mismatch")
    checks = result.get("checks", [])
    if (result.get("status") != "completed" or result.get("simulation_executed") is not True
            or result.get("timed_events_executed") is not True
            or not checks or any(c.get("passed") is not True for c in checks)):
        raise ValueError("Only completed and verified physical simulations can return curves")
    if abs(result["effective_day_seconds"] - 86400) > TIME_TOLERANCE:
        raise ValueError("Saved simulation did not cover the effective 24 hour day")
    ready = result["ready_start_sim_seconds"]
    names = ("DayTargetPower_PV1", "DayPowerW_PV1", "DayTargetPower_ResArea1",
             "DayPowerW_ResArea1", "DayCurrentA_PV2", "DaySwitch_PV2")
    traces = {name: _read_trace(folder, name, ready) for name in names}
    reference = traces[names[0]]
    for name, rows in traces.items():
        if any(abs(row[j] - ref[j]) > TIME_TOLERANCE
               for row, ref in zip(rows, reference) for j in (0, 1)):
            raise ValueError(f"{name}: time axis differs from other result channels")
    values = {name: [r[2] for r in rows] for name, rows in traces.items()}
    closed = values["DaySwitch_PV2"]
    if any(x not in (0.0, 1.0) for x in closed):
        raise ValueError("PV2 switch must contain only 0 or 1")
    payload = dict(
        result_schema="day_result_v1", result_available=True, result_source_job_id=folder.name,
        result_scenario_sha256=expected_sha, result_sample_count=SAMPLES,
        result_sample_interval_seconds=DT, result_time_unit="seconds",
        result_time_seconds=[i * DT for i in range(SAMPLES)],
        result_raw_sim_time_seconds=[r[0] for r in reference],
        result_logged_effective_time_seconds=[r[1] for r in reference],
        result_ready_start_sim_seconds=ready,
        result_pv1_target_w=values[names[0]], result_pv1_measured_signed_w=values[names[1]],
        result_resarea1_target_w=values[names[2]], result_resarea1_measured_signed_w=values[names[3]],
        result_pv2_current_signed_a=values[names[4]], result_pv2_closed=closed,
        result_plot_x_unit="minute", result_plot_row_order="command, measured magnitude",
        plot_pv1_tsv=_tsv([x / 1000 for x in values[names[0]]],
                          [abs(x) / 1000 for x in values[names[1]]]),
        plot_load3_tsv=_tsv([x / 1000 for x in values[names[2]]],
                            [abs(x) / 1000 for x in values[names[3]]]),
        plot_pv2_current_tsv=_tsv([abs(x) for x in values[names[4]]]),
        plot_pv2_switch_tsv=_tsv(closed),
        result_plot_units=dict(plot_pv1_tsv="kW", plot_load3_tsv="kW",
                               plot_pv2_current_tsv="A (magnitude)", plot_pv2_switch_tsv="0=open, 1=closed"),
    )
    payload.update(_all_power_fields(folder, ready, reference, traces))
    # Historical jobs without SOC traces remain readable, but never get fabricated curves.
    soc_files=[folder/f'DaySOCPercent_DESD{i}.csv' for i in range(1,5)]
    payload.update(result_soc_available=False,plot_soc_tsv='')
    if any(p.is_file() for p in soc_files):
        soc_rows=[]
        for file in soc_files:
            trace=_read_trace(folder,file.stem,ready)
            if any(abs(row[j]-ref[j])>TIME_TOLERANCE
                   for row,ref in zip(trace,reference) for j in (0,1)):
                raise ValueError(f'{file.stem}: SOC time axis mismatch')
            values_soc=[row[2] for row in trace]
            if any(not 0<=v<=100 for v in values_soc):raise ValueError('SOC outside percentage range')
            soc_rows.append(values_soc)
        payload.update(result_soc_available=True,result_soc_node_order=[f'DESD{i}' for i in range(1,5)],
                       plot_soc_tsv=_tsv(*soc_rows),result_soc_unit='percent')
    if 'storage_initialization' in compiled:
        expected_storage=compile_scenario(compiled['scenario'])['storage_initialization']
        if compiled['storage_initialization']!=expected_storage:
            raise ValueError('Saved SOC input does not match canonical scenario')
        receipt_file=folder/'initial_soc_verification.json'
        if not receipt_file.is_file():raise ValueError('SOC extension result is missing physical start verification')
        receipt=strict_json(receipt_file.read_text(encoding='utf-8'))
        if receipt['scenario_sha256']!=expected_sha:raise ValueError('SOC verification identity mismatch')
        payload['storage_initialization']=expected_storage
        payload['soc_start_percent']=receipt['measured_start_percent']
        payload['soc_end_percent']=receipt['measured_end_percent']
        from day_end import day_end_summary
        payload['result_day_end']=day_end_summary(folder,expected_storage,
            receipt['measured_start_percent'],receipt['measured_end_percent'])
        payload['result_day_end_available']=True
    # Leave space for the existing checks and response envelope in the 1 MiB VI.
    if len(json.dumps(payload, allow_nan=False, separators=(",", ":")).encode()) > MAX_FRAME - 65536:
        raise ValueError("Result curves exceed the native LabVIEW frame limit")
    return payload


def load_saved_result(compiled, output_root):
    """Explicit results operation: never launches MATLAB or claims a fresh run."""
    candidates = []
    for folder in Path(output_root).iterdir():
        file = folder / "run_result.json"
        if not re.fullmatch(r"[0-9a-f]{32}", folder.name) or not file.is_file():
            continue
        result = strict_json(file.read_text(encoding="utf-8"))
        if (result.get("status") == "completed" and result.get("scenario_sha256") == compiled["scenario_sha256"]
                and result.get('mapping_profile') == 'report16_v1'):
            candidates.append((file.stat().st_mtime_ns, folder))
    if not candidates:
        raise ScenarioError("No completed saved simulation matches this scenario; use operation run first")
    folder = max(candidates)[1]
    payload = build_result_payload(folder, compiled["scenario_sha256"])
    return dict(status="results", terminal=True, simulation_executed=False,
                simulation_completed=True, result_from_saved_run=True,
                job_id=folder.name, scenario_sha256=compiled["scenario_sha256"],
                output_dir=str(folder), **payload)


def attach_result_payload(result, folder):
    payload = build_result_payload(folder, result["scenario_sha256"])
    response = {**result, "result_from_saved_run": False, "simulation_completed": True, **payload}
    # Check the complete response before writing/sending a completed status.
    if len(json.dumps(response, allow_nan=False, separators=(",", ":")).encode()) > MAX_FRAME - 1024:
        raise ValueError("Completed response exceeds native frame limit")
    write_json(Path(folder) / "labview_result.json", payload)
    return response
