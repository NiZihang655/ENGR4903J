"""Compile an existing five-day hourly trial into the sandbox display protocol."""
import math
from pathlib import Path

from device_mapping import COLOR_BLUE, LED_BRIGHTNESS_MIN, LED_SPEED_MAX
from integrated_playback import atomic, publish
from project_config import ROOT, settings
from recovery_events import LOADS, STORY_END_HOUR, compile_event_table
from sandbox import DEVICE_IDS, _parameters, read_commands, sha
from scenario import STORAGE_IDS, ScenarioError, strict_json, write_json


SCHEMA = "five_day_recovery_hourly_v1"
PLAYBACK_KIND = "five_day_recovery"
NOTICE_HOURS = 2
NOTICE_LENGTH = 12
FADE_STEPS_MS = (200, 500)
# Feeder cues follow the sand table geometry. CommCenter shares the Gen2 site.
NOTICE_FEEDERS = {
    "GRID": 115, "Gen1": 109, "Gen2": 104,
    "Hospital": 109, "CommCenter": 106, "ResArea1": 114, "ResArea2": 102,
    "PV1": 110, "PV2": 113, "WT1": 102,
    "DESD1": 112, "DESD2": 108, "DESD3": 107, "DESD4": 101,
}


def _hour_parameters(sample, topology):
    sources = sample["source_w"]
    served = sample["served_w"]
    caps = sample["source_capacity_w"]
    soc = sample["soc_start_percent"]
    grid_w = sample["grid_exchange_w"]
    values = [*(power for name, power in sources.items() if name not in STORAGE_IDS),
              *served.values(), *sample["demand_w"].values(), grid_w]
    if any(not math.isfinite(value) or value < 0 for value in values):
        raise ValueError("Recovery power must be finite and nonnegative.")
    for name in STORAGE_IDS:
        power = sources[name]
        if not math.isfinite(power) or (power != 0 and name not in sample["connected_storage"]):
            raise ValueError(f"Invalid storage power for {name} at {sample['time']}.")
    if (not math.isclose(math.fsum(sources.values()), math.fsum(served.values()), abs_tol=1e-6)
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
            lit = name in sample["connected_storage"]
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
    # During charging, use the battery's signed power for the direction cue.
    # Endpoint injections can both be negative on a load-to-battery strip.
    for edge, feeder in topology["feeders"].items():
        for endpoint, direction in (("from", 1), ("to", -1)):
            name = feeder[endpoint]
            if name in STORAGE_IDS and sources[name] < 0:
                flows[edge] = direction * sources[name]
    return _parameters(records, topology, branch_flows=flows, building_records=lights)


def _connection_notices(table):
    return _schedule_notices(compile_event_table(table))


def _schedule_notices(schedule):
    notices = [{} for _ in schedule]

    states = [
        {"GRID": step["grid_tie_closed"], **step["generators"], **step["eligible"],
         **{name: scale > 0 for name, scale in step["renewable_factors"].items()},
         **{name: name in step["connected_storage"] for name in STORAGE_IDS}}
        for step in schedule
    ]
    for hour, (before, upcoming) in enumerate(zip(states, states[1:]), start=1):
        forming_island = upcoming["Gen1"] and not (before["Gen1"] or before["GRID"])
        for name, feeder in NOTICE_FEEDERS.items():
            if not upcoming[name] or before[name]:
                continue
            for lead in range(1, min(NOTICE_HOURS, hour) + 1):
                index = hour - lead
                step = schedule[index]
                # These are visual cues. Allow a one-hour preparation cue for
                # the sources forming the island before its bus is energized.
                preparing_island = lead == 1 and forming_island and (name == "Gen1" or name in STORAGE_IDS)
                ready = (step["grid_available"] if name == "GRID" else
                         states[index]["Gen1"] or states[index]["GRID"] or preparing_island)
                just_opened = index > 0 and states[index - 1][name]
                if ready and not states[index][name] and not just_opened:
                    notices[index].setdefault(feeder, {})[name] = lead
    return notices


def _feeder_fade(commands, previous, wait_ms):
    if wait_ms < 3:
        return [(0, commands)]
    first = commands.copy()
    intermediate, final = {}, {}
    for device in range(101, 116):
        direction, hue, brightness, length, speed = commands[device]
        old = previous.get(device)
        if brightness <= 1 or hue == COLOR_BLUE or (old and old[2] and old[1] != COLOR_BLUE):
            continue
        low = min(brightness - 1, max(1, old[2] if old and old[2] else round(brightness * 0.25)))
        mid = low + (brightness - low) // 2
        first[device] = (direction, hue, low, length, speed)
        intermediate[device] = (direction, hue, mid, length, speed)
        final[device] = commands[device]
    if not final:
        return [(0, commands)]
    full_ms = min(FADE_STEPS_MS[1], wait_ms - 1)
    mid_ms = min(FADE_STEPS_MS[0], full_ms // 2)
    return [(0, first), (mid_ms, intermediate), (full_ms, final)]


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
    notices = _connection_notices(report["event_table"])
    report_hash = sha(result_file)
    lines = [f"# Five-day recovery display | job={folder.name} | report_sha256={report_hash}",
             "# Hourly ideal-bus trial. Feeder flows are display proxies. OLED voltage bytes are zero (unavailable).",
             "# Blue short flow: planned connection within two simulated hours."]
    if report.get("dispatch_source") == "prescribed_schedule":
        lines.append("# Stored power follows a checked trial schedule, not the native optimizer.")
    timeline = []
    previous = {}
    command_count = 0
    for sample in samples:
        hour = sample["hour"]
        commands = _hour_parameters(sample, topology)
        if set(commands) != DEVICE_IDS:
            raise ValueError("Unexpected sandbox device mapping.")
        active_notices = {}
        notice_targets = {}
        for feeder, targets in notices[hour].items():
            if commands[feeder][2] == 0:
                commands[feeder] = (topology["direction_forward"], COLOR_BLUE, LED_BRIGHTNESS_MIN,
                                    NOTICE_LENGTH, LED_SPEED_MAX)
                active_notices[feeder] = min(targets.values())
                notice_targets[feeder] = targets
        start_ms = round(hour * duration / STORY_END_HOUR)
        wait = round((hour + 1) * duration / STORY_END_HOUR) - start_ms
        lines.append(f"# {sample['time']} | playback {start_ms} ms")
        frames = _feeder_fade(commands, previous, wait)
        for (offset_ms, frame), next_ms in zip(frames, [offset for offset, _ in frames[1:]] + [wait]):
            for index, (dev, args) in enumerate(frame.items()):
                delay = next_ms - offset_ms if index == len(frame) - 1 else 0
                lines.append(" ".join(map(str, (dev, *args))) + f" | {delay}")
            command_count += len(frame)
        timeline.append(dict(time=sample["time"], playback_ms=start_ms,
                             connection_notice_hours=active_notices,
                             connection_notice_targets=notice_targets,
                             feeder_fade_devices=list(frames[-1][1]) if len(frames) > 1 else [],
                             building_bytes=commands[91][:2], grid_led_brightness=commands[115][2],
                             hospital_led_brightness=commands[109][2]))
        previous = commands

    target = folder / "commands.txt"
    atomic(target, ("\n".join(lines) + "\n").encode("ascii"))
    rows = read_commands(target)
    if len(rows) != command_count or sum(row[-1] for row in rows) != duration:
        raise ValueError("The generated five-day playback failed its timing check.")
    manifest = dict(schema="sandbox_commands_v1", playback_kind=PLAYBACK_KIND, available=True,
                    job_id=folder.name, scenario_sha256=report_hash, mapping_profile=topology["mapping_profile"],
                    mapping_config_sha256=sha(config_file), command_sha256=sha(target), commands_file=str(target),
                    command_count=len(rows), total_wait_ms=duration, playback_step_seconds=3600,
                    source_hashes={result_file.name: report_hash, "forecast_input.mat": report["forecast_sha256"]},
                    physical_simulation_executed=False,
                    dispatch_source=report.get("dispatch_source", "hourly_recovery_model"),
                    event_row_count=len(report["event_table"]),
                    connection_notice=dict(hue=COLOR_BLUE, max_lead_hours=NOTICE_HOURS),
                    feeder_fade_ms=FADE_STEPS_MS,
                    limitations=["Feeder directions are display proxies.", "OLED voltage is unavailable and sent as zero."])
    if report.get("daily_soc"):
        manifest["storage_discharge_kwh"] = math.fsum(
            battery["discharge_kwh"] for day in report["daily_soc"] for battery in day["storage"].values())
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
