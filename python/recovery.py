"""Hourly power and energy balance for the recovery storyline."""
import json
import math

from day_results import ALL_POWER_NODES, _tsv
from project_config import ROOT
from scenario import COMPONENTS, STORAGE_IDS, STORAGE_MAX_WH


STORM_HOUR = 8
DESD1_ISOLATION_HOUR = 16
OUTAGE_HOUR = 24 + 6
ARRIVAL_HOUR = 48 + 7
BUS_READY_HOUR = 48 + 8
PICKUP_HOUR = 48 + 9
END_HOUR = 48 + 10
COMM_HOUR = 72 + 6
AREA1_HOUR = 72 + 10
AREA2_HOUR = 72 + 15
EXPANSION_END_HOUR = 96
GRID_AVAILABLE_HOUR = 96 + 7
GRID_RECONNECT_HOUR = 96 + 9
REPAIRS_HOUR = 96 + 12
STORY_END_HOUR = 120
STORM_WIND_FACTOR = 1.25
LOADS = ("Hospital", "CommCenter", "ResArea1", "ResArea2")
LOAD_PICKUP = dict(zip(LOADS, (PICKUP_HOUR, COMM_HOUR, AREA1_HOUR, AREA2_HOUR)))
# Equipment ratings from simulink/initAgents_f.m.
GENERATORS = {"Gen1": (BUS_READY_HOUR, 4000.0), "Gen2": (COMM_HOUR, 6000.0)}
BATTERIES = {"DESD3": (ARRIVAL_HOUR, 4000.0), "DESD2": (COMM_HOUR, 1800.0), "DESD4": (AREA2_HOUR, 2000.0)}
CAPACITY_WH = dict(zip(STORAGE_IDS, STORAGE_MAX_WH))


def clock(hour):
    return f"D{hour // 24 + 1} {hour % 24:02}:00"


def hospital_island(load_matrix):
    return _restoration(load_matrix, OUTAGE_HOUR, END_HOUR, {})


def island_expansion(load_matrix, pv_matrix, wind_matrix):
    return _restoration(load_matrix, OUTAGE_HOUR, EXPANSION_END_HOUR,
                        {"PV1": pv_matrix[0], "WT1": wind_matrix[0]})


def five_day_recovery(load_matrix, pv_matrix, wind_matrix):
    return _restoration(load_matrix, 0, STORY_END_HOUR,
                        {"PV1": pv_matrix[0], "PV2": pv_matrix[1], "WT1": wind_matrix[0]})


def renewable_factors(hour):
    if hour < OUTAGE_HOUR:
        storm = hour >= STORM_HOUR
        return {"PV1": 0.50 if storm else 1.0, "PV2": 0.0 if storm else 1.0,
                "WT1": STORM_WIND_FACTOR if storm else 1.0}
    return {"PV1": float(hour >= AREA1_HOUR), "PV2": float(hour >= REPAIRS_HOUR),
            "WT1": float(hour >= AREA2_HOUR)}


def _restoration(load_matrix, start_hour, end_hour, renewables):
    """Repeat the daily forecast and carry battery energy between hours."""
    profiles = {
        name: [float(watts) for watts in load_matrix[COMPONENTS[name][2] - 1]]
        for name in LOADS
    }
    forecasts = [*profiles.values(), *renewables.values()]
    if any(len(values) != 24 or any(not math.isfinite(w) or w < 0 for w in values) for values in forecasts):
        raise ValueError("Recovery requires finite nonnegative 24-hour forecasts.")
    nodes = json.loads((ROOT / "config/sandbox.json").read_text(encoding="utf-8"))["nodes"]
    full_story = start_hour == 0
    batteries = dict(BATTERIES)
    if full_story:
        batteries["DESD1"] = (0, nodes["DESD1"]["rated_w"])
    energy_wh = {}
    samples = []
    unserved_wh = dict.fromkeys(LOADS, 0.0)
    first_supply = dict.fromkeys(LOADS)
    first_full_supply = dict.fromkeys(LOADS)

    for hour in range(start_hour, end_hour):
        for name, (arrival, _) in batteries.items():
            if hour == arrival:
                energy_wh[name] = CAPACITY_WH[name] * 0.50
        soc_start = {name: energy / CAPACITY_WH[name] * 100 for name, energy in energy_wh.items()}
        demand = {name: values[hour % 24] for name, values in profiles.items()}
        eligible = {name: hour < OUTAGE_HOUR or hour >= pickup for name, pickup in LOAD_PICKUP.items()}
        requested_w = math.fsum(demand[name] for name in LOADS if eligible[name])
        factors = renewable_factors(hour)
        caps = {
            name: min(float(values[hour % 24]) * factors[name], nodes[name]["rated_w"] * min(1, factors[name]))
            for name, values in renewables.items()
        }
        grid_available = hour < OUTAGE_HOUR or hour >= GRID_AVAILABLE_HOUR
        grid_tie_closed = hour < OUTAGE_HOUR or hour >= GRID_RECONNECT_HOUR
        if full_story:
            caps["GRID"] = nodes["GRID"]["rated_w"] if grid_tie_closed else 0.0
        gens_in_standby = hour >= REPAIRS_HOUR and math.fsum(caps.values()) >= requested_w
        caps.update({name: rated if hour >= available_hour and not gens_in_standby else 0.0
                     for name, (available_hour, rated) in GENERATORS.items()})
        connected_storage = {name for name in energy_wh
                             if name != "DESD1" or hour < DESD1_ISOLATION_HOUR or hour >= REPAIRS_HOUR}
        caps.update({name: min(rated, max(0.0, energy_wh[name] - 0.10 * CAPACITY_WH[name]))
                     if name in connected_storage else 0.0 for name, (_, rated) in batteries.items()})
        dispatch = {}
        remaining_w = requested_w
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
            if hour >= OUTAGE_HOUR and served[name] > 1e-6 and first_supply[name] is None:
                first_supply[name] = clock(hour)
            if hour >= OUTAGE_HOUR and demand[name] > 1e-6 and missing <= 1e-6 and first_full_supply[name] is None:
                first_full_supply[name] = clock(hour)
        samples.append(dict(hour=hour, time=clock(hour), demand_w=demand, served_w=served,
                            equipment_arrived="DESD3" in energy_wh, bus_ready=hour >= BUS_READY_HOUR,
                            hospital_pickup_allowed=eligible["Hospital"], grid_exchange_w=dispatch.get("GRID", 0.0),
                            grid_available=grid_available, grid_tie_closed=grid_tie_closed,
                            emergency_gens_in_standby=gens_in_standby,
                            load_eligible=eligible, unserved_reason=unserved_reason, source_w=dispatch,
                            source_capacity_w=caps, connected_storage=sorted(connected_storage),
                            gen1_w=dispatch["Gen1"], desd3_w=dispatch["DESD3"],
                            soc_start_percent=soc_start, soc_end_percent=soc_end,
                            desd3_soc_start_percent=soc_start.get("DESD3"),
                            desd3_soc_end_percent=soc_end.get("DESD3")))

    schemas = {END_HOUR: "hospital_island_hourly_v1", EXPANSION_END_HOUR: "island_expansion_hourly_v1",
               STORY_END_HOUR: "five_day_recovery_hourly_v1"}
    result = dict(
        schema=schemas[end_hour], start=clock(start_hour), end=clock(end_hour),
        step_hours=1, samples=samples,
        first_hospital_supply=first_supply["Hospital"], first_supply=first_supply,
        first_full_supply=first_full_supply, unserved_wh=unserved_wh,
        load_priority=list(LOADS),
        assumptions=["Same daily forecast on each day.",
                     "Gen1 forms the bus at the planned ready time.", "Losses and conversion efficiency are omitted.",
                     "Each battery arrives at 50% SOC with a 10% discharge floor.",
                     "Dispatch order is renewables, connected grid, emergency generators and batteries. Surplus is curtailed.",
                     "Connected loads share one ideal bus. Feeder capacity limits are omitted."],
    )
    if full_story:
        result["assumptions"].extend([
            "Storm wind availability is scaled by 1.25 before applying the rated power cap.",
            "Grid exchange is import-only. The scheduled D5 tie closure is assumed feasible.",
        ])
        result["restoration_summary"] = restoration_summary(samples)
    return result


def restoration_summary(samples):
    after_outage = samples[OUTAGE_HOUR:]
    last_shortage = max((row["hour"] for row in after_outage if any(row["unserved_reason"].values())),
                        default=OUTAGE_HOUR - 1)
    full_service = next((row["time"] for row in after_outage
                         if row["hour"] > last_shortage and any(row["demand_w"].values())), None)
    last = samples[-1]
    return dict(
        full_service_restored=full_service,
        grid_import_resumed=next((row["time"] for row in after_outage if row["grid_exchange_w"] > 1e-6), None),
        normal_operation_resumed=next((row["time"] for row in after_outage if row["emergency_gens_in_standby"]), None),
        normal_operation_at_end=last["emergency_gens_in_standby"],
        end_hour_unserved_wh=math.fsum(last["demand_w"][load] - last["served_w"][load] for load in LOADS),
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
