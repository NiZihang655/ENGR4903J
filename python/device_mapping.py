"""Visual-only mapping arithmetic adapted from legacy mapping.py. P and rated_w use W.
SOC uses percentage points; voltages use V. Feeder flow is an injection-difference proxy.
"""
from __future__ import annotations
from dataclasses import dataclass
import math
from typing import Optional


ON_STATUSES = {"NORMAL", "WARNING"}
LED_SPEED_MIN, LED_SPEED_MAX = 3, 45     # calibrated against a reference demo script
                                          # (rainstorm_flood_1min_commands.txt): confirmed
                                          # observed speed range on-wire was exactly 3-45,
                                          # not the earlier 1-35 -- see map_feeder's docstring
LED_LENGTH_FIXED = 35    # confirmed constant: every ON line in the reference script had
                         # length == 35 regardless of feeder rated_w/led_length_max --
                         # length is no longer loading-driven, it's just this fixed value
LED_BRIGHTNESS_MIN = 80  # floor brightness when on, confirmed as the observed minimum
                         # brightness across the reference script's ON lines (range 80-255)

# Discrete color set per txt指令.md -- NOT a continuous hue gradient.
COLOR_RED = 0
COLOR_GREEN = 128
COLOR_BLUE = 160
COLOR_OFF = 0


@dataclass
class LedParams:
    direction: int      # 1 = forward, 0 = reverse (per txt指令.md)
    color: int           # 0=red, 128=green, 160=blue, 0=off (see brightness)
    brightness: int      # 0-255
    length: int          # 0-255, how much of the strip is lit
    speed: int           # 1-35ish, lower = faster (per txt指令.md)


@dataclass
class OledParams:
    battery_pct: int     # 0-100
    voltage1: int        # 0-255
    voltage2: int        # 0-255 (voltage1 + voltage2 = total pack voltage)


@dataclass
class MotorParams:
    speed: int           # configured display PWM; zero means stopped


def _is_on(status: str) -> bool:
    return status in ON_STATUSES


def _clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))


# ---------------------------------------------------------------------------
# Feeder LEDs
# ---------------------------------------------------------------------------

def _node_injection(node_type: str, power_w: float) -> float:
    """
    Signed 'injection into the network' for a single node, used only as a
    fallback approximation when no direct branch-flow measurement is
    available from Simulink. Sources are positive, sinks are negative.

    Placeholder heuristic, not a real power-flow solution -- ask the
    Simulink teammate whether a per-branch wattmeter signal can be exposed
    instead, which would make this function unnecessary.
    """
    if node_type in ("PV", "WT", "Gen"):
        return power_w
    if node_type == "Load":
        return -power_w
    if node_type in ("DESD", "Grid"):
        return power_w          # already signed per the EMS paper convention
    return 0.0


def feeder_display(from_record, from_type, to_record, to_type, flow_w, display):
    """Return a discrete appearance from the same raw values used for the TXT."""
    deadband = display['deadband_w']
    if not _is_on(from_record['status']) or not _is_on(to_record['status']):
        return 'off'
    if abs(flow_w) <= deadband:
        return 'off'
    batteries = [r for r, t in ((from_record, from_type), (to_record, to_type)) if t == 'DESD']
    if batteries:
        active = [r for r in batteries if abs(r['P']) > deadband
                  and not (r['P'] > 0 and r['soc_pct'] <= 10 + 1e-6)]
        if not active:
            return 'off'
        soc = min(r['soc_pct'] for r in active)
    elif display.get('version') in {'supply_soc_v2', 'soc_only_v3'}:
        # No local battery: show system reserve, not an invented branch SOC.
        soc = min(from_record['system_reserve_soc_pct'], to_record['system_reserve_soc_pct'])
    else:
        return 'line'
    if soc < 20:
        return 'critical'
    # Colour encodes SOC only; forecast scaling cannot override it.
    return 'warning' if soc <= 30 else 'normal'


def map_feeder(feeder_cfg: dict, from_record: dict, from_type: str,
                to_record: Optional[dict] = None, to_type: Optional[str] = None,
                branch_flow_w: Optional[float] = None, *, display=None) -> LedParams:
    """
    feeder_cfg: topology.json["feeders"][feeder_id]
    from_record / from_type: canonical record entry + type for feeder_cfg["from"]
    to_record / to_type: canonical record entry + type for feeder_cfg["to"].
        Optional for backward compatibility, but should always be supplied --
        without it this falls back to the old one-sided behavior (see below).
    branch_flow_w: signed W measured directly on this branch, if Simulink
        can provide one. Preferred over the fallback heuristic.

    A feeder connects two nodes symmetrically -- physically, neither end is
    privileged. "from"/"to" in topology.json exist only to define what
    direction=1 ("forward") MEANS, not to decide whose power counts. An
    earlier version of this function read only from_record's power, which
    made the displayed flow depend on an arbitrary authoring choice (which
    node happened to be written as "from") rather than on anything physical
    -- most visible when both endpoints are the same type (e.g. two
    generators), where the one-sided version could never show flow from
    the "to" side no matter how much it was producing.

    Fixed via an injection-difference model: each endpoint's net injection
    is computed the same way (_node_injection), and the feeder's flow is
    their DIFFERENCE (from's injection minus to's). Swapping from/to in
    config flips the sign of that difference exactly, so the displayed
    result reflects the real gap between the two nodes, not the label.

    Power (W) vs. current (A): considered using current instead, since
    current is the more electrically rigorous quantity for real branch
    flow (P = V x I, and if node voltages differ, power and current
    rankings can disagree). Kept power deliberately: every other
    quantity in this system (rated_w, loading, SOC/capacity) is already
    in W, current alone is ambiguous to compare across nodes at
    different effective voltages without also tracking voltage, and this
    is a human-facing sandbox display where "how many W" is the
    operationally meaningful question, not "how many amps." Current
    would matter more for a rigorous per-branch analysis, but the LED
    graph already doesn't correspond to real branches (see the decision
    above to keep this heuristic instead of instrumenting real branch
    sensors), so the extra rigor wouldn't be preserved downstream anyway.
    """
    from_status = from_record.get("status", "NORMAL")
    to_status = (to_record or {}).get("status", "NORMAL")

    # NOTE: length_max/led_length_max is INTENTIONALLY UNUSED now -- see
    # LED_LENGTH_FIXED above. topology.json's led_length_max field is kept
    # for now (not deleted from config) but no longer drives this
    # computation. Left in place in case a future revision reintroduces
    # per-feeder physical strip lengths.

    # Off if EITHER endpoint is down -- a feeder can't meaningfully carry
    # power with one side disconnected/faulted, regardless of which side
    # is labeled "from".
    if not (_is_on(from_status) and _is_on(to_status)):
        return LedParams(direction=1, color=COLOR_OFF, brightness=0,
                          length=0, speed=LED_SPEED_MAX)

    if branch_flow_w is not None:
        flow_w = branch_flow_w
    elif to_record is not None and to_type is not None:
        injection_from = _node_injection(from_type, from_record.get("P", 0.0))
        injection_to = _node_injection(to_type, to_record.get("P", 0.0))
        flow_w = injection_from - injection_to
    else:
        # Backward-compatible fallback when no `to` info is supplied.
        flow_w = _node_injection(from_type, from_record.get("P", 0.0))

    rated_w = feeder_cfg["rated_w"]
    loading = _clamp(abs(flow_w) / rated_w, 0.0, 1.0) if rated_w else 0.0

    direction = 1 if flow_w >= 0 else 0

    if display is not None:
        state = feeder_display(from_record, from_type, to_record, to_type, flow_w, display)
        if state == 'off':
            return LedParams(direction, COLOR_OFF, 0, 0, 0)
        color = display['hue'][state]
    elif from_status == "WARNING" or to_status == "WARNING":
        color = COLOR_BLUE
    else:
        color = COLOR_GREEN

    # speed: lower byte = faster per txt指令.md's own quick-reference table.
    # Higher loading -> faster-looking flow -> lower byte.
    speed = int(round(LED_SPEED_MAX - loading * (LED_SPEED_MAX - LED_SPEED_MIN)))

    # brightness: NOW carries the loading-driven value (previously length
    # did). Floored so it never looks fully dark while still nominally on.
    brightness = int(round(LED_BRIGHTNESS_MIN + loading * (255 - LED_BRIGHTNESS_MIN)))

    # length: NOW a fixed constant whenever the feeder is on -- confirmed
    # against real reference data to no longer vary with loading or
    # per-feeder led_length_max.
    length = LED_LENGTH_FIXED

    return LedParams(direction=direction, color=color, brightness=brightness,
                      length=length, speed=speed)


# ---------------------------------------------------------------------------
# DESD OLEDs
# ---------------------------------------------------------------------------

def map_desd_oled(record: dict) -> Optional[OledParams]:
    """Returns None when the OLED should go dark (offline/isolated/faulted)."""
    status = record.get("status", "NORMAL")
    if not _is_on(status):
        return None

    soc = int(round(_clamp(record.get("soc_pct", 0), 0, 100)))

    # Voltage split: v1 + v2 = total pack voltage, v1 capped at 255.
    # Total voltage isn't in the canonical record by default -- if the
    # Simulink model exposes a real pack voltage, wire it through here
    # instead of this placeholder nominal value.
    total_voltage = int(record.get("voltage_v", 380))
    v1 = max(0, min(255, total_voltage))
    v2 = max(0, min(255, total_voltage - v1))

    return OledParams(battery_pct=soc, voltage1=v1, voltage2=v2)


# ---------------------------------------------------------------------------
# Wind turbine motor
# ---------------------------------------------------------------------------

def map_wind_turbine(record: dict, node_cfg: dict) -> MotorParams:
    """
    Map relative wind to a configurable display PWM range, not physical RPM.
    Without measured wind, use the cube root of actual power/rated power as
    a visual proxy. The display minimum is a candidate for site calibration,
    not a measured motor starting threshold. This never changes model power.
    """
    pwm_min = node_cfg.get('motor_pwm_min', 120)
    pwm_max = node_cfg.get('motor_pwm_max', 200)
    deadband = node_cfg.get('motor_deadband_w', 1.0)
    rated_wind = node_cfg.get('rated_wind_speed_ms', 12)
    if (type(pwm_min) is not int or type(pwm_max) is not int
            or not 1 <= pwm_min <= pwm_max <= 255):
        raise ValueError('Wind motor PWM requires 1 <= min <= max <= 255')
    if not math.isfinite(deadband) or deadband < 0:
        raise ValueError('Wind motor power deadband must be finite and nonnegative')
    if not math.isfinite(rated_wind) or rated_wind <= 0:
        raise ValueError('Rated wind speed must be finite and positive')
    status = record.get("status", "NORMAL")
    if not _is_on(status):
        return MotorParams(speed=0)

    wind_speed_ms = record.get("wind_speed_ms")
    if wind_speed_ms is None:
        rated_w = node_cfg.get("rated_w", 0)
        power = record.get("P", 0.0)
        if not math.isfinite(power) or not math.isfinite(rated_w) or rated_w <= 0:
            raise ValueError('Wind power must be finite and rated power positive')
        if power <= deadband:
            return MotorParams(speed=0)
        relative_wind = _clamp(power / rated_w, 0.0, 1.0) ** (1 / 3)
    else:
        if not math.isfinite(wind_speed_ms):
            raise ValueError('Wind speed must be finite')
        relative_wind = _clamp(wind_speed_ms / rated_wind, 0.0, 1.0)
        if relative_wind == 0:
            return MotorParams(speed=0)
    speed_byte = int(round(pwm_min + (pwm_max - pwm_min) * relative_wind))
    return MotorParams(speed=speed_byte)


# ---------------------------------------------------------------------------
# IO / buildings bitmask (single IO91 device, two bytes per txt指令.md)
# ---------------------------------------------------------------------------

def map_io_bitmask(records: dict, topology: dict) -> tuple[int, int]:
    """
    records: full canonical record dict, keyed by node name
    topology: parsed topology.json

    Returns (arg3, arg4): buildings 1-8 bitmask, buildings 9-16 bitmask.
    """
    arg3, arg4 = 0, 0

    for node_name, node_cfg in topology["nodes"].items():
        bit = node_cfg.get("io_bit")
        if bit is None:
            continue

        record = records.get(node_name, {})
        status = record.get("status", "NORMAL")
        if not _is_on(status):
            continue

        if bit < 8:
            arg3 |= (1 << bit)
        else:
            arg4 |= (1 << (bit - 8))

    return arg3, arg4
