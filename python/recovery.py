"""Hourly power and energy balance for the D2–D3 hospital island trial."""
import math

from day_results import ALL_POWER_NODES, _tsv
from scenario import COMPONENTS, STORAGE_MAX_WH


OUTAGE_HOUR = 24 + 6
ARRIVAL_HOUR = 48 + 7
BUS_READY_HOUR = 48 + 8
PICKUP_HOUR = 48 + 9
END_HOUR = 48 + 10
LOADS = ("Hospital", "CommCenter", "ResArea1", "ResArea2")
# Equipment ratings from simulink/initAgents_f.m.
GEN1_MAX_W = 4_000.0
DESD3_MAX_W = 4_000.0


def clock(hour):
    return f"D{hour // 24 + 1} {hour % 24:02}:00"


def hospital_island(load_matrix):
    """The same daily forecast is used on both days. Each row is one hour."""
    profiles = {
        name: [float(watts) for watts in load_matrix[COMPONENTS[name][2] - 1]]
        for name in LOADS
    }
    if any(len(values) != 24 or any(not math.isfinite(w) or w < 0 for w in values)
           for values in profiles.values()):
        raise ValueError("Recovery requires a finite nonnegative 24-hour forecast for each load.")
    capacity_wh = STORAGE_MAX_WH[2]
    reserve_wh = 0.10 * capacity_wh
    energy_wh = None
    samples = []
    unserved_wh = dict.fromkeys(LOADS, 0.0)

    for hour in range(OUTAGE_HOUR, END_HOUR):
        if hour == ARRIVAL_HOUR:
            energy_wh = capacity_wh * 0.50
        bus_ready = hour >= BUS_READY_HOUR
        pickup_allowed = hour >= PICKUP_HOUR
        demand = {name: values[hour % 24] for name, values in profiles.items()}
        requested_w = demand["Hospital"] if pickup_allowed else 0.0
        # The grid tie stays open. Gen1 supplies the hospital first and
        # DESD3 discharges only to cover the deficit, with a one-hour step.
        gen_w = min(requested_w, GEN1_MAX_W)
        battery_w = min(requested_w - gen_w, DESD3_MAX_W, energy_wh - reserve_wh) if pickup_allowed else 0.0
        served = dict.fromkeys(LOADS, 0.0)
        served["Hospital"] = gen_w + battery_w
        soc_start = None if energy_wh is None else energy_wh / capacity_wh * 100
        if energy_wh is not None:
            energy_wh -= battery_w
        soc_end = None if energy_wh is None else energy_wh / capacity_wh * 100
        for name in LOADS:
            unserved_wh[name] += max(0.0, demand[name] - served[name])
        samples.append(dict(hour=hour, time=clock(hour), demand_w=demand, served_w=served,
                            equipment_arrived=energy_wh is not None, bus_ready=bus_ready,
                            hospital_pickup_allowed=pickup_allowed, grid_exchange_w=0.0,
                            gen1_w=gen_w, desd3_w=battery_w,
                            desd3_soc_start_percent=soc_start, desd3_soc_end_percent=soc_end))

    first_supply = next((row["time"] for row in samples if row["served_w"]["Hospital"] > 0), None)
    return dict(
        schema="hospital_island_hourly_v1", start=clock(OUTAGE_HOUR), end=clock(END_HOUR),
        step_hours=1, samples=samples,
        first_hospital_supply=first_supply, unserved_wh=unserved_wh,
        assumptions=["Same daily load forecast on D2 and D3.", "Grid tie open throughout.",
                     "Gen1 forms the bus at the planned ready time.", "Losses and conversion efficiency are omitted.",
                     "DESD3 arrives at 50% SOC with a 10% discharge floor."],
    )


def plot_fields(report):
    samples = report["samples"]

    def per_minute(values):
        return [value / 1000 for value in values for _ in range(60)]

    demand = per_minute([row["demand_w"]["Hospital"] for row in samples])
    supply = per_minute([row["served_w"]["Hospital"] for row in samples])
    zero = [0.0] * len(demand)
    active = {
        "Hospital": [-value for value in supply],
        "Gen1": per_minute([row["gen1_w"] for row in samples]),
        "DESD3": per_minute([row["desd3_w"] for row in samples]),
    }
    return dict(plot_load3_tsv=_tsv(demand, supply),
                plot_all_power_tsv=_tsv(*(active.get(name, zero) for name in ALL_POWER_NODES)))
