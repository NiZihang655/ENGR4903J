"""Compile an existing five-day hourly trial into the sandbox display protocol."""
import math
from pathlib import Path

from integrated_playback import atomic, publish
from project_config import ROOT, settings
from recovery_events import LOADS, STORY_END_HOUR
from sandbox import DEVICE_IDS, _parameters, read_commands, sha
from scenario import ScenarioError, strict_json, write_json


SCHEMA = "five_day_recovery_hourly_v1"
PLAYBACK_KIND = "five_day_recovery"


def _hour_parameters(sample, topology):
    sources = sample["source_w"]
    served = sample["served_w"]
    caps = sample["source_capacity_w"]
    soc = sample["soc_start_percent"]
    grid_w = sample["grid_exchange_w"]
    values = [*sources.values(), *served.values(), *sample["demand_w"].values(), grid_w]
    if any(not math.isfinite(value) or value < 0 for value in values):
        raise ValueError("Recovery power must be finite and nonnegative.")
    if (not math.isclose(sum(sources.values()), sum(served.values()), abs_tol=1e-6)
            or any(served[name] > sample["demand_w"][name] + 1e-6 for name in LOADS)
            or not math.isclose(sources["GRID"], grid_w, abs_tol=1e-6)
            or (not sample["grid_tie_closed"] and grid_w > 0)):
        raise ValueError(f"Invalid power balance at {sample['time']}.")
    deadband = topology["feeder_display"]["deadband_w"]
    records, lights = {}, {}
    for name, node in topology["nodes"].items():
        kind = node["type"]
        power = served[name] if kind == "Load" else sources[name]
        lit = power > deadband
        if kind == "DESD":
            lit = name in sample["connected_storage"] or name in sample.get("storage_arrivals", ())
            battery_soc = soc.get(name, 0)
            if not math.isfinite(battery_soc) or not 0 <= battery_soc <= 100:
                raise ValueError(f"Invalid SOC for {name}.")
            # The energy-balance model supplies no voltage measurement.
            state = {"soc_pct": battery_soc, "voltage_v": 0}
        else:
            state = {}
        if kind == "Gen":
            lit = caps[name] > 0
        elif kind == "Grid":
            lit = sample["grid_tie_closed"]
        connected = sample["load_eligible"][name] if kind == "Load" else lit
        if kind == "DESD":
            connected = name in sample["connected_storage"]
        records[name] = {"P": power, "status": "NORMAL" if connected else "ISOLATED", **state}
        lights[name] = {"status": "NORMAL" if lit else "ISOLATED"}

    # F115 depicts the model grid import. During the hospital-only stage F109
    # depicts Gen1 supply to the hospital. Other lines use existing proxies.
    flows = {"115": grid_w}
    if not sample["grid_tie_closed"] and not any(sample["load_eligible"][name] for name in LOADS[1:]):
        flows["109"] = sources["Gen1"]
    return _parameters(records, topology, branch_flows=flows, building_records=lights)


def export_five_day_commands(result_file, *, duration_ms=None):
    result_file = Path(result_file).resolve()
    folder = result_file.parent
    report = strict_json(result_file.read_text(encoding="utf-8"))
    if report.get("schema") != SCHEMA or report.get("step_hours") != 1:
        raise ValueError("A completed five-day hourly report is required.")
    samples = report["samples"]
    if [row["hour"] for row in samples] != list(range(STORY_END_HOUR)):
        raise ValueError("Recovery report must contain 120 consecutive hourly samples.")
    if sha(folder / "forecast_input.mat") != report["forecast_sha256"]:
        raise ValueError("The saved forecast does not match the recovery report.")

    duration = settings()["demo_duration_ms"] if duration_ms is None else duration_ms
    if type(duration) is not int or duration < STORY_END_HOUR:
        raise ValueError("Playback requires at least one millisecond per event hour.")
    config_file = ROOT / "config/sandbox.json"
    topology = strict_json(config_file.read_text(encoding="utf-8"))
    report_hash = sha(result_file)
    lines = [f"# Five-day recovery display | job={folder.name} | report_sha256={report_hash}",
             "# Hourly ideal-bus trial. Feeder flows are display proxies. OLED voltage bytes are zero (unavailable)."]
    timeline = []
    for sample in samples:
        hour = sample["hour"]
        commands = _hour_parameters(sample, topology)
        if set(commands) != DEVICE_IDS:
            raise ValueError("Unexpected sandbox device mapping.")
        start_ms = round(hour * duration / STORY_END_HOUR)
        wait = round((hour + 1) * duration / STORY_END_HOUR) - start_ms
        lines.append(f"# {sample['time']} | playback {start_ms} ms")
        for index, (dev, args) in enumerate(commands.items()):
            delay = wait if index == len(commands) - 1 else 0
            lines.append(" ".join(map(str, (dev, *args))) + f" | {delay}")
        timeline.append(dict(time=sample["time"], playback_ms=start_ms,
                             building_bytes=commands[91][:2], grid_led_brightness=commands[115][2],
                             hospital_led_brightness=commands[109][2]))

    target = folder / "commands.txt"
    atomic(target, ("\n".join(lines) + "\n").encode("ascii"))
    rows = read_commands(target)
    if len(rows) != len(DEVICE_IDS) * STORY_END_HOUR or sum(row[-1] for row in rows) != duration:
        raise ValueError("The generated five-day playback failed its timing check.")
    manifest = dict(schema="sandbox_commands_v1", playback_kind=PLAYBACK_KIND, available=True,
                    job_id=folder.name, scenario_sha256=report_hash, mapping_profile=topology["mapping_profile"],
                    mapping_config_sha256=sha(config_file), command_sha256=sha(target), commands_file=str(target),
                    command_count=len(rows), total_wait_ms=duration, playback_step_seconds=3600,
                    source_hashes={result_file.name: report_hash, "forecast_input.mat": report["forecast_sha256"]},
                    physical_simulation_executed=False,
                    limitations=["Feeder directions are display proxies.", "OLED voltage is unavailable and sent as zero."])
    write_json(folder / "commands_manifest.json", manifest)
    write_json(folder / "playback_timeline.json", timeline)
    return manifest


def stage_latest_five_day(output_root):
    root = Path(output_root).resolve()
    candidates = sorted(root.glob("*/recovery_result.json"), key=lambda path: path.stat().st_mtime_ns, reverse=True)
    for path in candidates:
        report = strict_json(path.read_text(encoding="utf-8"))
        if report.get("schema") == SCHEMA:
            break
    else:
        raise ScenarioError("Run run_five_days to create a playback source.")
    return stage_five_day_result(path)


def stage_five_day_result(result_file):
    manifest = export_five_day_commands(result_file)
    response = publish(dict(output_dir=str(Path(result_file).parent), job_id=manifest["job_id"],
                            scenario_sha256=manifest["scenario_sha256"]))
    return {**response, "job_id": manifest["job_id"], "command_count": manifest["command_count"],
            "total_wait_ms": manifest["total_wait_ms"], "source_commands_file": manifest["commands_file"]}
