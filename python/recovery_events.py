"""Validate and compile the five-column LabVIEW event table for a five-day run."""
import math
import re

from project_config import ROOT
from scenario import STORAGE_IDS, ScenarioError, strict_json


LOADS = ("Hospital", "CommCenter", "ResArea1", "ResArea2")
STORY_END_HOUR = 120
FIRST_SOC_PERCENT = 50


def default_event_table():
    return strict_json((ROOT / "config/recovery_event_table.json").read_text(encoding="utf-8"))


def daily_soc_event_table():
    """Hourly scripted dispatch for the legacy LabVIEW five-day action."""
    return strict_json((ROOT / "config/recovery_hourly_soc_events.json").read_text(encoding="utf-8"))


def daily_consensus_event_table():
    return strict_json((ROOT / "config/recovery_daily_soc_events.json").read_text(encoding="utf-8"))


def compile_event_table(rows, *, days=5, allow_empty=False):
    if type(days) is not int or days < 1:
        raise ScenarioError("Scenario days must be a positive integer.")
    if not isinstance(rows, list) or len(rows) > 4096 or (not rows and not allow_empty):
        raise ScenarioError("Load the five-day template with load_five_day_events, then edit the event table.")
    permitted = {
        ("grid", "available"): ("GRID",),
        ("grid", "tie_closed"): ("GRID",),
        ("renewable", "scale"): ("PV1", "PV2", "WT1"),
        ("load", "eligible"): LOADS,
        ("generator", "available"): ("Gen1", "Gen2"),
        ("generator", "standby_allowed"): ("Emergency",),
        ("storage", "connected"): STORAGE_IDS,
        ("storage", "arrival_soc"): STORAGE_IDS[1:],
        ("storage", "power_w"): STORAGE_IDS,
        ("note", "label"): ("Scenario",),
    }
    events = {}
    for number, row in enumerate(rows, 1):
        if not isinstance(row, list) or len(row) != 5 or any(not isinstance(cell, str) for cell in row):
            raise ScenarioError(f"Event row {number}: expected five text cells.")
        cells = [cell.strip() for cell in row]
        if not any(cells):
            continue
        time, kind, name, prop, text = cells
        match = re.fullmatch(r"D([1-9][0-9]*)\s+([0-2][0-9]):00", time, flags=re.I)
        if not match or int(match[1]) > days or int(match[2]) >= 24:
            raise ScenarioError(f"Event row {number}: use D1 00:00 through D{days} 23:00 at whole hours.")
        hour = (int(match[1]) - 1) * 24 + int(match[2])
        key = (kind, name, prop)
        if name not in permitted.get((kind, prop), ()):
            raise ScenarioError(f"Event row {number}: unsupported {kind} {name}.{prop}.")
        if kind == "note":
            if not text or len(text) > 100:
                raise ScenarioError(f"Event row {number}: enter a note of 1 to 100 characters.")
            value = text
        else:
            value = strict_json(text)
            if prop == "arrival_soc":
                if type(value) not in (int, float) or value != FIRST_SOC_PERCENT:
                    raise ScenarioError(f"Event row {number}: first battery connection requires {FIRST_SOC_PERCENT}% SOC.")
            elif prop == "scale":
                if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= 10:
                    raise ScenarioError(f"Event row {number}: scale must be between 0 and 10.")
            elif prop == "power_w":
                if type(value) not in (int, float) or not math.isfinite(value):
                    raise ScenarioError(f"Event row {number}: power_w must be finite (positive discharge, negative charge).")
            elif type(value) is not bool:
                raise ScenarioError(f"Event row {number}: expected true or false.")
        group = events.setdefault(hour, {})
        if key in group:
            raise ScenarioError(f"Event row {number}: duplicate setting for {name}.{prop} at {time}.")
        group[key] = value

    if not events and not allow_empty:
        raise ScenarioError("The five-day event table is empty.")

    state = {("grid", "GRID", "available"): True, ("grid", "GRID", "tie_closed"): True,
             ("storage", "DESD1", "connected"): True}
    state.update({("renewable", name, "scale"): 1.0 for name in ("PV1", "PV2", "WT1")})
    state.update({("load", name, "eligible"): True for name in LOADS})
    installed = {"DESD1"}
    schedule = []
    for hour in range(days * 24):
        changes = events.get(hour, {})
        state.update({key: value for key, value in changes.items() if key[2] != "power_w"})
        arrivals = {name: value for (kind, name, prop), value in changes.items() if prop == "arrival_soc"}
        if installed.intersection(arrivals):
            raise ScenarioError(f"Hour {hour}: a battery can arrive only once.")
        installed.update(arrivals)
        connected = {name for name in STORAGE_IDS if state.get(("storage", name, "connected"), False)}
        available = state["grid", "GRID", "available"]
        tie_closed = state["grid", "GRID", "tie_closed"]
        time = f"D{hour // 24 + 1} {hour % 24:02}:00"
        if not connected <= installed:
            raise ScenarioError(f"{time}: a battery cannot connect before its arrival.")
        if tie_closed and not available:
            raise ScenarioError(f"{time}: the grid tie cannot be closed while the grid is unavailable.")
        schedule.append(dict(
            arrivals={**({"DESD1": FIRST_SOC_PERCENT} if hour == 0 else {}), **arrivals}, connected_storage=connected,
            storage_power_w={name: value for (kind, name, prop), value in changes.items() if prop == "power_w"},
            grid_available=available, grid_tie_closed=tie_closed,
            renewable_factors={name: state["renewable", name, "scale"] for name in ("PV1", "PV2", "WT1")},
            eligible={name: state["load", name, "eligible"] for name in LOADS},
            generators={name: state.get(("generator", name, "available"), False) for name in ("Gen1", "Gen2")},
            standby_allowed=state.get(("generator", "Emergency", "standby_allowed"), False),
            event_label=changes.get(("note", "Scenario", "label"), "Event settings changed" if changes else ""),
        ))
    return schedule
