"""Native Day Simulation actions. Keep the selected day's table, forecast preview, and timeline in sync."""
import json
import re
import sys
import tempfile
from pathlib import Path

import numpy as np
from scipy.io import loadmat, savemat

import multiday_inputs as inputs
from project_config import BUNDLED_EVENT_JOB, ROOT
from scenario import ScenarioError, write_json
from results_view import TABLE_LABEL, EVENT_TABLE_LABEL

DRAFT = ROOT / "runtime/multiday/panel.json"
DEVICES = {
    "Hospital": ("Load_profile", 1),
    "CommCenter": ("Load_profile", 3),
    "ResArea1": ("Load_profile", 0),
    "ResArea2": ("Load_profile", 2),
    "PV1": ("PV_profile", 0),
    "PV2": ("PV_profile", 1),
    "WT1": ("WT_profile", 0),
}


def set_tables(name, tables):
    import subprocess
    running = subprocess.run(
        ["tasklist", "/FI", "IMAGENAME eq LabVIEW.exe", "/FO", "CSV", "/NH"],
        capture_output=True, timeout=5,
    )
    if b"labview.exe" not in running.stdout.lower():
        return False
    import pythoncom
    import win32com.client.dynamic as com
    pythoncom.CoInitialize()
    try:
        app = com.Dispatch("LabVIEW.Application")
        app._FlagAsMethod("GetVIReference")
        path = (ROOT / "labview" / name).resolve()
        vi = app.GetVIReference(str(path), "", False, 0)
        if Path(vi.Path).resolve() != path:
            raise RuntimeError(f"Unexpected VI path {vi.Path}")
        if name == "Results_Viewer.vi" and not vi.FPWinOpen:
            if not vi.Callers and vi.ExecState == 1:
                vi.FPWinOpen = True
        vi._FlagAsMethod("SetControlValue")
        for label, rows in tables.items():
            vi.SetControlValue(label, rows if isinstance(rows, str) else tuple(map(tuple, rows)))
        return True
    finally:
        pythoncom.CoUninitialize()


def _event_sort_key(row):
    m = re.fullmatch(r"D([1-9][0-9]*)\s+([0-2][0-9]):00", row[0].strip(), flags=re.I)
    if not m:
        return (9999, 99)
    return (int(m.group(1)), int(m.group(2)))


def normalize_day_row(row, day):
    cells = [str(c).strip() for c in row]
    if not any(cells):
        return None
    if len(cells) != 5:
        raise ScenarioError("Each event row requires 5 columns: time, type, device, property and value")
    t = cells[0].upper()
    if re.fullmatch(r"([0-2][0-9]):00", t):
        cells[0] = f"{day} {t}"
    elif re.fullmatch(r"([0-9]):00", t):
        cells[0] = f"{day} 0{t}"
    elif t.startswith(day + " "):
        parts = t.split()
        if len(parts) == 2 and re.fullmatch(r"[0-9]:00", parts[1]):
            cells[0] = f"{day} 0{parts[1]}"
        else:
            cells[0] = f"{day} {parts[1]}" if len(parts) == 2 else cells[0]
    else:
        raise ScenarioError(f"Current tab is {day}; edit events for {day} (e.g. '08:00' or '{day} 08:00'), or switch day first.")
    return cells


def day_rows(scene, day):
    return [row for row in scene["events"] if any(c.strip() for c in row) and row[0].strip().upper().split()[0] == day]


def event_summary(row):
    _, kind, device, prop, value = row
    on = value.lower() == "true"
    if kind == "note":
        return value
    if prop == "scale":
        return f"{device} x{value}"
    if prop == "power_w":
        return f"{device} {float(value):+g} W"
    if prop == "arrival_soc":
        return f"{device} arrival {value}%"
    if kind == "grid":
        if prop == "available":
            return "Grid Available" if on else "Grid Outage"
        return "Grid Tie Closed" if on else "Grid Tie Open"
    if kind == "generator":
        return device + (" Ready" if on else " Off")
    if prop == "standby_allowed":
        return "Standby " + ("On" if on else "Off")
    return device + (" On" if on else " Off")


def template_label(state):
    name = state.get("template_name")
    if name is None:
        return "5-Day Recovery" if state["scene"].get("terminal_soc_percent")==50 else "Custom"
    return "5-Day Recovery" if name in ("暴雨灾后恢复", "5-Day Recovery") else "Custom"


def canonical_action(action):
    words = action.lower().split()
    aliases = {"demo":"md_formal_results", "template":"md_template", "check":"md_check"}
    if len(words) == 1:
        if re.fullmatch(r"d[1-9][0-9]*", words[0]):
            return "md_day " + words[0].upper()
        return aliases.get(words[0], action.strip())
    if len(words) == 2 and words[1].isdigit():
        if words[0] == "day":
            return "md_day D" + words[1]
        if words[0] == "new":
            return "md_new " + words[1]
    return action.strip()


def build_timeline_lines(scene, schedule):
    lines = []
    by_hour = {}
    for row in scene["events"]:
        if not any(c.strip() for c in row):
            continue
        m = re.fullmatch(r"D([1-9][0-9]*)\s+([0-2][0-9]):00", row[0].strip(), flags=re.I)
        if m:
            h = (int(m.group(1)) - 1) * 24 + int(m.group(2))
            by_hour.setdefault(h, []).append(row)
    if not by_hour:
        return ["No events"]
    for h, events in sorted(by_hour.items()):
        labels = ", ".join(event_summary(row) for row in events)
        lines.append(f"D{h//24+1} {h%24:02d}:00  {labels}")
    return lines


def check_reserve_feasibility(scene):
    """Run fast LP feasibility check on the current scene before launching MATLAB."""
    tools_dir = str(ROOT / "tools")
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    import stage03_reserve
    with tempfile.TemporaryDirectory() as tmp:
        tmp_root = Path(tmp)
        frozen_dir = tmp_root / "frozen"
        work_dir = tmp_root / "work"
        work_dir.mkdir(parents=True)
        inputs.freeze(scene, frozen_dir)
        hours = json.loads((frozen_dir / "hours.json").read_text(encoding="utf-8"))
        receipt = json.loads((frozen_dir / "input_receipt.json").read_text(encoding="utf-8"))
        n_hours = len(hours)
        plans = np.zeros((13, n_hours), dtype=float)
        comp_map = [
            ("PV1", 0, "PV_profile", 0, True),
            ("PV2", 10, "PV_profile", 1, True),
            ("Hospital", 4, "Load_profile", 1, False),
            ("CommCenter", 12, "Load_profile", 3, False),
            ("ResArea1", 1, "Load_profile", 0, False),
            ("ResArea2", 8, "Load_profile", 2, False),
        ]
        cap = np.array([12000.0, 9000.0, 16000.0, 10000.0])
        initial_wh = 0.5 * cap
        for d_entry in receipt["days"]:
            d_idx = d_entry["day"] - 1
            prof = loadmat(frozen_dir / d_entry["file"])
            for hr in range(24):
                j = d_idx * 24 + hr
                s = hours[j]
                for cid, ag_idx, field, row_idx, is_pv in comp_map:
                    factor = float(s["renewable_factors"][cid]) if is_pv else float(bool(s["eligible"][cid]))
                    plans[ag_idx, j] = float(prof[field].reshape(-1, 24)[row_idx, hr]) * factor
                plans[3, j] = float(prof["WT_profile"].reshape(-1, 24)[0, hr]) * float(s["renewable_factors"]["WT1"])
                for k in range(4):
                    sid = f"DESD{k+1}"
                    ag_idx = [5, 6, 9, 11][k]
                    if sid in s["connected_storage"] and sid in s["storage_power_w"]:
                        plans[ag_idx, j] = float(s["storage_power_w"][sid])
                    if sid in s["arrivals"]:
                        initial_wh[k] = cap[k] * float(s["arrivals"][sid]) / 100.0
        write_json(work_dir / "compiled.json", {
            "storage_initialization": {
                "E_capacity_Wh": cap.tolist(),
                "E_init_Wh": (0.5 * cap).tolist(),
            }
        })
        savemat(work_dir / "reserve_input.mat", {"plans": plans, "initialWh": initial_wh})
        try:
            stage03_reserve.schedule(frozen_dir, work_dir)
        except ValueError as exc:
            raise ScenarioError(str(exc)) from exc


def _day_badge(state, d_scope):
    sessions = state.get("sessions", {})
    overrides = state["scene"].get("overrides", {})
    if d_scope in sessions:
        return "Pending" if inputs.session_status(sessions[d_scope]) == "pending_load" else "Editing"
    return "Custom" if d_scope in overrides else ""


def format_overview(state, schedule):
    scene = state["scene"]
    day, dev = state["day"], state["device"]
    field, row_idx = DEVICES[dev]
    c_shared = loadmat(inputs.source(scene, "shared"))[field].reshape(-1, 24)[row_idx]
    c_day = loadmat(inputs.source(scene, day))[field].reshape(-1, 24)[row_idx]
    out = [
        f"{template_label(state)}   {scene['days']} days   {scene['playback_ms']/1000:g} s",
        f"{day} Forecast   {dev}   {_day_badge(state,day) or 'Shared'}",
        "Time\tShared (W)\tDay (W)\tDiff (W)",
    ]
    for h_idx, (sv, dv) in enumerate(zip(c_shared, c_day)):
        diff = dv - sv
        mark = f"{diff:+g}" if abs(diff) > 1e-6 else "0"
        out.append(f"{h_idx:02d}:00\t{sv:g}\t{dv:g}\t{mark}")
    out.append("Timeline")
    out.extend(build_timeline_lines(scene, schedule))
    return "\n".join(out)


def _pending_labels(state):
    pending = []
    editing = []
    for scope, folder in state.get("sessions", {}).items():
        st = inputs.session_status(folder)
        if st == "pending_load":
            pending.append(f"{scope} Pending")
        elif st == "editing":
            editing.append(f"{scope} Editing")
    return pending, editing


def panel(action, request, runner):
    previous_scene = json.loads(DRAFT.read_text(encoding="utf-8"))["scene"] if DRAFT.exists() else None
    raw_action = canonical_action(action)
    parts = raw_action.split(maxsplit=1)
    cmd = parts[0]
    arg = parts[1].strip() if len(parts) == 2 else ""

    if cmd in ("gui", "md_gui", "workbench"):
        import subprocess
        subprocess.Popen([sys.executable, "-B", str(ROOT/"python/multiday_gui.py")], cwd=ROOT, creationflags=subprocess.CREATE_NO_WINDOW)
        return dict(status="Opening Workbench")

    if cmd == "md_formal_results":
        from native_playback import sources, measured_frame
        from results_view import show_native_multiday
        state = json.loads(DRAFT.read_text(encoding="utf-8"))
        if _pending_labels(state)[0]:
            raise ScenarioError("Load saved forecast first")
        if state["scene"]["days"] != 5:
            raise ScenarioError("Choose a five-day scene for 5-Day Demo")
        runs = ROOT / "runs"
        # Prefer the published event demo. Validate all candidates against the
        # current scene and forecasts using the same checks as TXT export.
        candidates = [runs / BUNDLED_EVENT_JOB / "run.json"]
        candidates += sorted(runs.glob("*_native/run.json"),
                             key=lambda path: path.stat().st_mtime, reverse=True)
        expected = [{**step, "connected_storage": sorted(step["connected_storage"])}
                    for step in inputs.validate(state["scene"])]
        for result in candidates:
            folder = result.parent
            job = folder.with_name(folder.name.removesuffix("_native"))
            try:
                if json.loads(result.read_text(encoding="utf-8")).get("dispatch") not in (
                    "Event-triggered CoDEMS", "Native daily CoDEMS"
                ):
                    continue
                frozen, _, _ = sources(job, folder, state["scene"])
            except (FileNotFoundError, ValueError):
                continue
            if frozen != expected:
                continue
            break
        else:
            folder = job = runs / "stage03_regulated_03"
            sources(job, folder, state["scene"])
        measured_frame(folder, state["scene"]["days"])
        show_native_multiday(folder)
        write_json(DRAFT.parent/"result.json",dict(job_id=job.name,native_directory=str(folder)))
        return dict(status="5-Day Demo ready",job_id=job.name)

    if cmd == "md_results":
        from results_view import show_native_multiday
        job = json.loads((DRAFT.parent / "result.json").read_text(encoding="utf-8"))
        scope = arg or "all"
        show_native_multiday(Path(job["native_directory"]), scope)
        return dict(status=f"Results  {scope}  Job {job['job_id'][:8]}", job_id=job["job_id"])

    if cmd in ("md_template", "md_new"):
        n_days = 5 if cmd == "md_template" else int(arg or "2")
        scene = inputs.new_scene(n_days, cmd == "md_template")
        scene["playback_ms"] = 120000
        state = dict(
            scene=scene,
            day="D1",
            device="Hospital",
            sessions={},
            template_name="5-Day Recovery" if cmd == "md_template" else "Custom",
            confirmed_shrink=None,
        )
    else:
        if not DRAFT.is_file():
            raise ScenarioError("Choose template or new 2 first")
        state = json.loads(DRAFT.read_text(encoding="utf-8"))
        scene, day = state["scene"], state["day"]
        if isinstance(request, dict) and "event_table" in request and cmd != "md_discard_table":
            normalized = []
            for r in request["event_table"]:
                nr = normalize_day_row(r, day)
                if nr is not None:
                    normalized.append(nr)
            other_rows = [r for r in scene["events"] if r not in day_rows(scene, day)]
            candidate_events = sorted(other_rows + normalized, key=_event_sort_key)
            scene["events"] = candidate_events
            inputs.validate(scene)

        if cmd == "md_export":
            from native_playback import stage
            from integrated_playback import invalidate
            try:
                if _pending_labels(state)[0]:
                    raise ScenarioError("Load saved forecast first")
                job = json.loads((DRAFT.parent/"result.json").read_text(encoding="utf-8"))
            except Exception as exc:
                invalidate(str(exc))
                raise
            return stage(ROOT/"runs"/job["job_id"], job["native_directory"], scene)
        if cmd == "md_day":
            target_day = arg.upper()
            if not re.fullmatch(r"D[1-9][0-9]*", target_day):
                raise ScenarioError("Select a valid day")
            inputs.check_scope(target_day, scene["days"])
            state["day"] = target_day
            state["confirmed_shrink"] = None
        elif cmd == "md_device":
            if arg not in DEVICES:
                raise ScenarioError("Devices: " + ", ".join(DEVICES))
            state["device"] = arg
        elif cmd == "md_plus":
            target_n = scene["days"] + (int(arg) if arg else 1)
            state["scene"] = scene = inputs.resize(scene, target_n, True)
            state["confirmed_shrink"] = None
        elif cmd in ("md_minus", "md_preview", "md_resize"):
            target_n = (scene["days"] - (int(arg) if arg else 1)) if cmd == "md_minus" else int(arg)
            changes = inputs.resize(scene, target_n, False)
            has_loss = bool(changes["removed_events"] or changes["removed_profiles"])
            if cmd == "md_preview":
                state["confirmed_shrink"] = target_n
                DRAFT.parent.mkdir(parents=True, exist_ok=True)
                write_json(DRAFT, state)
                warn = (f"Shorten to {target_n} days? Removed forecasts: {changes['removed_profiles']}, events: {len(changes['removed_events'])}. Confirm to shorten."
                        if has_loss else f"Shorten to {target_n} days? No events or forecasts removed.")
                overview_warn = f"{warn}\n" + format_overview(state, inputs.validate(scene))
                set_tables("Day_Control_Panel.vi", {"scenario JSON": overview_warn, EVENT_TABLE_LABEL: day_rows(scene, state["day"]) or [[""] * 5]})
                return dict(status=warn, **changes)
            if target_n < scene["days"] and has_loss and state.get("confirmed_shrink") != target_n and cmd == "md_minus":
                state["confirmed_shrink"] = target_n
                DRAFT.parent.mkdir(parents=True, exist_ok=True)
                write_json(DRAFT, state)
                warn_msg = f"Shorten scenario? Removed forecasts: {changes['removed_profiles']}, events: {len(changes['removed_events'])}. Repeat to confirm."
                overview_warn = f"{warn_msg}\n" + format_overview(state, inputs.validate(scene))
                set_tables("Day_Control_Panel.vi", {"scenario JSON": overview_warn, EVENT_TABLE_LABEL: day_rows(scene, state["day"]) or [[""] * 5]})
                return dict(status=warn_msg, **changes)
            state["scene"] = scene = inputs.resize(scene, target_n, True)
            state["confirmed_shrink"] = None
            for removed_scope in changes["removed_profiles"]:
                state.get("sessions", {}).pop(removed_scope, None)
            for k_sess in list(state.get("sessions", {})):
                if k_sess != "shared" and int(k_sess[1:]) > scene["days"]:
                    state["sessions"].pop(k_sess, None)
            if int(state["day"][1:]) > scene["days"]:
                state["day"] = f"D{scene['days']}"
        elif cmd == "md_seconds":
            scene["playback_ms"] = round(float(arg) * 1000)
        elif cmd == "md_add":
            cells = [c.strip() for c in (arg.split("|") if "|" in arg else arg.split(maxsplit=4))]
            new_row = normalize_day_row(cells, state["day"])
            if new_row is None:
                raise ScenarioError("Enter time, type, device, property and value")
            scene["events"] = sorted(scene["events"] + [new_row], key=_event_sort_key)
            inputs.validate(scene)
        elif cmd == "md_del":
            cur_rows = day_rows(scene, state["day"])
            if not cur_rows:
                raise ScenarioError(f"{state['day']} has no events")
            if re.fullmatch(r"[1-9][0-9]*", arg):
                idx = int(arg) - 1
                if not 0 <= idx < len(cur_rows):
                    raise ScenarioError(f"{state['day']} has {len(cur_rows)} rows. Select a valid row")
                target_row = cur_rows[idx]
                removed = False
                updated = []
                for r in scene["events"]:
                    if not removed and r == target_row:
                        removed = True
                        continue
                    updated.append(r)
                scene["events"] = updated
            else:
                norm_t = arg.upper()
                if re.fullmatch(r"[0-2]?[0-9]:00", norm_t):
                    norm_t = f"{state['day']} {norm_t.zfill(5)}"
                before_cnt = len(scene["events"])
                scene["events"] = [r for r in scene["events"] if r[0].strip().upper() != norm_t]
                if len(scene["events"]) == before_cnt:
                    raise ScenarioError(f"No event at {norm_t}")
            inputs.validate(scene)
        elif cmd in ("md_edit", "md_load", "md_inherit"):
            scope = arg or state["day"]
            if scope != "shared":
                scope = scope.upper()
            inputs.check_scope(scope, scene["days"])
            if cmd == "md_edit":
                state["sessions"][scope] = inputs.open_editor(scene, scope, runner)["session"]
            elif cmd == "md_load":
                if scope not in state.get("sessions", {}):
                    raise ScenarioError(f"{scope} forecast editor is closed")
                state["scene"] = scene = inputs.load_editor(scene, state["sessions"][scope], runner)
                del state["sessions"][scope]
            else:
                if scope == "shared":
                    state["scene"] = scene = inputs.set_profile(scene, "shared", None)
                else:
                    state["scene"] = scene = inputs.set_profile(scene, scope, None)
                state["sessions"].pop(scope, None)
        elif cmd in ("md_check", "md_run"):
            pending, _ = _pending_labels(state)
            if cmd == "md_run" and pending:
                raise ScenarioError("Pending forecast: " + ", ".join(pending) + ". Click Load or Reset")
            inputs.validate(scene)
        else:
            raise ScenarioError(f"Unknown action: {cmd}")

    schedule = inputs.validate(scene)
    day = state["day"]
    overview_text = format_overview(state, schedule)
    set_tables("Day_Control_Panel.vi", {
        "scenario JSON": overview_text,
        EVENT_TABLE_LABEL: day_rows(scene, day) or [[""] * 5],
    })
    DRAFT.parent.mkdir(parents=True, exist_ok=True)
    write_json(DRAFT, state)
    if previous_scene is not None and any(previous_scene.get(k)!=v for k,v in scene.items() if k!="playback_ms"):
        from integrated_playback import invalidate
        invalidate("Scenario changed. Stage matching results")

    pending, editing = _pending_labels(state)
    day_badge = _day_badge(state, day)
    status_parts = [
        "Simulink",
        f"{day}" + (f"({day_badge})" if day_badge else "") + f"/{scene['days']}D",
        f"{scene['playback_ms']/1000:g}s",
    ]
    if cmd == "md_check":
        status_parts.insert(1, "Check passed")
    if pending:
        status_parts.append("Pending: " + ", ".join(pending))
    elif editing:
        status_parts.append("Editing: " + ", ".join(editing))
    return dict(
        status="  ".join(status_parts),
        scene=scene,
        selected_day=day,
        selected_device=state["device"],
        pending_load=pending,
        editing_sessions=editing,
    )
