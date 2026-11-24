"""Hourly power and energy balance for the D2–D4 island restoration trials."""
import json
import math

from day_results import ALL_POWER_NODES, _tsv
from project_config import ROOT
from scenario import COMPONENTS, STORAGE_IDS, STORAGE_MAX_WH


OUTAGE_HOUR = 24 + 6
ARRIVAL_HOUR = 48 + 7
BUS_READY_HOUR = 48 + 8
PICKUP_HOUR = 48 + 9
END_HOUR = 48 + 10
COMM_HOUR = 72 + 6
AREA1_HOUR = 72 + 10
AREA2_HOUR = 72 + 15
EXPANSION_END_HOUR = 96
LOADS = ("Hospital", "CommCenter", "ResArea1", "ResArea2")
LOAD_PICKUP = dict(zip(LOADS, (PICKUP_HOUR, COMM_HOUR, AREA1_HOUR, AREA2_HOUR)))
# Equipment ratings from simulink/initAgents_f.m.
GENERATORS = {"Gen1": (BUS_READY_HOUR, 4000.0), "Gen2": (COMM_HOUR, 6000.0)}
BATTERIES = {"DESD3": (ARRIVAL_HOUR, 4000.0), "DESD2": (COMM_HOUR, 1800.0), "DESD4": (AREA2_HOUR, 2000.0)}
CAPACITY_WH = dict(zip(STORAGE_IDS, STORAGE_MAX_WH))


def clock(hour):
    return f"D{hour // 24 + 1} {hour % 24:02}:00"


def hospital_island(load_matrix):
    return _restoration(load_matrix, END_HOUR, {})


def island_expansion(load_matrix, pv_matrix, wind_matrix):
    nodes = json.loads((ROOT / "config/sandbox.json").read_text(encoding="utf-8"))["nodes"]
    renewables = {
        "PV1": (AREA1_HOUR, nodes["PV1"]["rated_w"], pv_matrix[0]),
        "WT1": (AREA2_HOUR, nodes["WT1"]["rated_w"], wind_matrix[0]),
    }
    return _restoration(load_matrix, EXPANSION_END_HOUR, renewables)


def _restoration(load_matrix, end_hour, renewables):
    """Repeat the daily forecast and carry battery energy between hours."""
    profiles = {
        name: [float(watts) for watts in load_matrix[COMPONENTS[name][2] - 1]]
        for name in LOADS
    }
    forecasts = [*profiles.values(), *(values for _, _, values in renewables.values())]
    if any(len(values) != 24 or any(not math.isfinite(w) or w < 0 for w in values) for values in forecasts):
        raise ValueError("Recovery requires finite nonnegative 24-hour forecasts.")
    energy_wh = {}
    samples = []
    unserved_wh = dict.fromkeys(LOADS, 0.0)
    first_supply = dict.fromkeys(LOADS)
    first_full_supply = dict.fromkeys(LOADS)

    for hour in range(OUTAGE_HOUR, end_hour):
        for name, (arrival, _) in BATTERIES.items():
            if hour == arrival:
                energy_wh[name] = CAPACITY_WH[name] * 0.50
        soc_start = {name: energy / CAPACITY_WH[name] * 100 for name, energy in energy_wh.items()}
        demand = {name: values[hour % 24] for name, values in profiles.items()}
        eligible = {name: hour >= pickup for name, pickup in LOAD_PICKUP.items()}
        remaining_w = math.fsum(demand[name] for name in LOADS if eligible[name])
        caps = {
            name: min(float(values[hour % 24]), rated) if hour >= available_hour else 0.0
            for name, (available_hour, rated, values) in renewables.items()
        }
        caps.update({name: rated if hour >= available_hour else 0.0
                     for name, (available_hour, rated) in GENERATORS.items()})
        caps.update({name: min(rated, max(0.0, energy_wh[name] - 0.10 * CAPACITY_WH[name]))
                     if name in energy_wh else 0.0 for name, (_, rated) in BATTERIES.items()})
        dispatch = {}
        for name, cap_w in caps.items():
            dispatch[name] = min(remaining_w, cap_w)
            remaining_w -= dispatch[name]
        for name in energy_wh:
            energy_wh[name] -= dispatch[name]  # One-hour discharge at unity efficiency.
        soc_end = {name: energy / CAPACITY_WH[name] * 100 for name, energy in energy_wh.items()}
        power_w = math.fsum(dispatch.values())
        served = {}
        unserved_reason = {}
        for name in LOADS:
            served[name] = min(demand[name], power_w) if eligible[name] else 0.0
            power_w -= served[name]
            missing = max(0.0, demand[name] - served[name])
            unserved_wh[name] += missing
            unserved_reason[name] = None if missing <= 1e-6 else (
                "insufficient_supply" if eligible[name] else "path_unavailable"
            )
            if served[name] > 1e-6 and first_supply[name] is None:
                first_supply[name] = clock(hour)
            if demand[name] > 1e-6 and missing <= 1e-6 and first_full_supply[name] is None:
                first_full_supply[name] = clock(hour)
        samples.append(dict(hour=hour, time=clock(hour), demand_w=demand, served_w=served,
                            equipment_arrived="DESD3" in energy_wh, bus_ready=hour >= BUS_READY_HOUR,
                            hospital_pickup_allowed=eligible["Hospital"], grid_exchange_w=0.0,
                            load_eligible=eligible, unserved_reason=unserved_reason, source_w=dispatch,
                            gen1_w=dispatch["Gen1"], desd3_w=dispatch["DESD3"],
                            soc_start_percent=soc_start, soc_end_percent=soc_end,
                            desd3_soc_start_percent=soc_start.get("DESD3"),
                            desd3_soc_end_percent=soc_end.get("DESD3")))

    expansion = end_hour == EXPANSION_END_HOUR
    return dict(
        schema="island_expansion_hourly_v1" if expansion else "hospital_island_hourly_v1",
        start=clock(OUTAGE_HOUR), end=clock(end_hour),
        step_hours=1, samples=samples,
        first_hospital_supply=first_supply["Hospital"], first_supply=first_supply,
        first_full_supply=first_full_supply, unserved_wh=unserved_wh,
        load_priority=list(LOADS),
        assumptions=["Same daily forecast on each day.", "Grid tie open throughout.",
                     "Gen1 forms the bus at the planned ready time.", "Losses and conversion efficiency are omitted.",
                     "Each battery arrives at 50% SOC with a 10% discharge floor.",
                     "Renewables serve eligible demand first, then Gen1 and Gen2, then batteries. Surplus is curtailed.",
                     "Connected loads share one ideal bus. Feeder capacity limits are omitted."],
    )


def plot_fields(report):
    samples = report["samples"]

    def per_minute(values):
        return [value / 1000 for value in values for _ in range(60)]

    demand = per_minute([row["demand_w"]["Hospital"] for row in samples])
    supply = per_minute([row["served_w"]["Hospital"] for row in samples])
    def signed_power(row, name):
        return -row["served_w"][name] if name in LOADS else row["source_w"].get(name, 0.0)

    rows = [per_minute([signed_power(row, name) for row in samples]) for name in ALL_POWER_NODES]
    return dict(plot_load3_tsv=_tsv(demand, supply),
                plot_all_power_tsv=_tsv(*rows))
