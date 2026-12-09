"""Check the local integration run and export its measured replay without staging hardware."""
import argparse
import json
import sys
import time
import xml.etree.ElementTree as ET
from zipfile import ZipFile
from pathlib import Path
import numpy as np
from scipy.io import loadmat

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "python"))
import native_playback
from scenario import write_json


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def scheduling_functions(model):
    functions = {}
    with ZipFile(model) as archive:
        for name in archive.namelist():
            if not (name.startswith("simulink/stateflow/chart_") and name.endswith(".xml")):
                continue
            chart = ET.fromstring(archive.read(name))
            path = chart.findtext("P[@Name='name']", "")
            if not path.endswith("/Intelligence/Chart") or not path.startswith(("GenAgent", "DESDAgent")):
                continue
            node = path.split("/")[0].replace("Agent", "")
            states = [s for s in chart.iter("state") if s.findtext("P[@Name='labelString']") == "schedule"]
            assert len(states) == 1, (model, node)
            functions[node] = states[0].findtext("eml/P[@Name='script']")
    assert set(functions) == {"Gen1", "Gen2", "DESD1", "DESD2", "DESD3", "DESD4"}, model
    return functions


def verify_event_day(folder, hours, minute, applied, receipt):
    order = ("PV1", "ResArea1", "Gen1", "WT1", "Hospital", "DESD1", "DESD2",
             "Gen2", "ResArea2", "DESD3", "PV2", "DESD4", "CommCenter")
    masks, ties = [], []
    for hour in hours:
        states = {**hour["eligible"], **hour["generators"], **hour["renewable_factors"]}
        masks.append([bool(states.get(k, k in hour["connected_storage"])) for k in order])
        ties.append(hour["grid_available"] and hour["grid_tie_closed"])
    masks = np.array(masks)
    batteries = [order.index(f"DESD{k}") for k in range(1, 5)]
    adjustable = [order.index("Gen1"), order.index("Gen2"), *batteries]
    starts = [0] + [i for i in range(1, 24) if (masks[i] != masks[i-1]).any()
                    or ties[i] != ties[i-1] or (i == 23 and masks[i, batteries].any())]
    assert np.array_equal(starts, np.atleast_1d(receipt["event_hours"])), folder
    capacities = np.asarray(read(folder / "initial_soc_receipt.json")["E_capacity_Wh"]).ravel()
    soc_cols = [f"DaySOCPercent_DESD{k}" for k in range(1, 5)]
    load_rows = [order.index(k) for k in ("ResArea1", "Hospital", "ResArea2", "CommCenter")]
    balance = applied.sum(axis=0) - 2 * applied[load_rows].sum(axis=0)
    assert (np.abs(balance) <= .1 * masks.sum(axis=1) + 1e-7).all(), folder
    assert (applied[~masks.T] == 0).all(), folder
    trim = minute.iloc[:1440][["DayTrimW_" + order[i] for i in adjustable]].to_numpy()
    np.testing.assert_allclose(trim.sum(axis=1), 0, atol=1e-6, rtol=0)
    connected = np.repeat(masks[:, adjustable], 60, axis=0)
    assert (trim[~connected] == 0).all()
    cfg = loadmat(folder / "event_config.mat", simplify_cells=True)["cfg"]
    command = np.repeat(applied[adjustable].T, 60, axis=0) + trim
    assert (command >= connected * np.r_[cfg["genMin"], cfg["batMin"]] - 1e-6).all()
    assert (command <= connected * np.r_[cfg["genMax"], cfg["batMax"]] + 1e-6).all()
    for start, end in zip(starts, starts[1:] + [24]):
        event = read(folder / f"event_{start:02d}.json")
        live = masks[start]
        assert event["hour"] == start and event["until_hour"] == end
        assert np.array_equal(event["online"], live) and event["grid_tie"] == ties[start]
        expected = np.outer(live, live) / max(1, live.sum())
        np.testing.assert_allclose(event["weights"], expected, rtol=0, atol=1e-12)
        actual_soc = minute.iloc[start*60][soc_cols].to_numpy(dtype=float)
        np.testing.assert_allclose(event["soc_percent"], actual_soc, atol=1e-6, rtol=0)
        dispatch = np.array(event["dispatch_W"]).reshape(13, end-start)
        np.testing.assert_allclose(dispatch[adjustable], applied[adjustable,start:end], atol=1e-7, rtol=0)
        end_wh = actual_soc*capacities/100 - dispatch[batteries].sum(axis=1)
        live_bat = live[batteries]
        np.testing.assert_allclose(end_wh[live_bat], np.array(event["boundary_target_Wh"])[live_bat],
                                   rtol=0, atol=.100001)


def check(job, wait):
    native = job.with_name(job.name + "_native")
    scene = read(job / "scenario.json")
    days = scene["days"]
    seen = set()
    while not (native / "run.json").is_file():
        if not wait:
            raise FileNotFoundError(f"Native run not complete: {native / 'run.json'}")
        for day in range(1, days + 1):
            receipt = native / f"D{day}" / "consensus.json"
            if day not in seen and receipt.is_file():
                result = read(receipt)
                print(f"D{day}: {result}", flush=True)
                seen.add(day)
        time.sleep(20)
    run = read(native / "run.json")
    if run["error"]:
        raise RuntimeError(run["error"])
    frame, _ = native_playback.measured_frame(native, days)
    hours = read(job / "hours.json")
    original = scheduling_functions(ROOT / "simulink/simulator_uncertainty.slx")
    for day in range(1, days + 1):
        result = read(native / f"D{day}" / "consensus.json")
        assert result["status"] == 1 and abs(result["end_seconds"] - 86400) < 1e-4
        if run["dispatch"] == "Event-triggered CoDEMS":
            first = (day-1)*24
            plans = loadmat(native / "applied_hours.mat")["plans"]
            verify_event_day(native / f"D{day}", hours[first:first+24], frame.iloc[first*60:],
                             plans[:, first:first+24], result)
            continue
        actual = scheduling_functions(native / f"D{day}" / "simulator_uncertainty.slx")
        schedule = hours[(day - 1) * 24:day * 24]
        for node, source in original.items():
            kind = node.rstrip("0123456789")
            flags = [h["generators"][node] if kind == "Gen" else node in h["connected_storage"]
                     for h in schedule]
            if any(flags) and not all(flags):
                for bound in ("min", "max"):
                    token = f"P_{kind}_{bound}(ID)"
                    assert source.count(token) == 1
                    source = source.replace(token, f"{token} * Available_{node}(j)")
            assert actual[node] == source, (day, node, "unexpected scheduling code")
    for t, hour in enumerate(hours):
        states = {**hour["eligible"], **hour["generators"]}
        states.update({n: factor > 0 for n, factor in hour["renewable_factors"].items()})
        states.update({f"DESD{k}": f"DESD{k}" in hour["connected_storage"] for k in range(1, 5)})
        settled = frame.iloc[t * 60 + 1:(t + 1) * 60]
        for node, connected in states.items():
            assert (settled["DaySwitch_" + node] == int(connected)).all(), (t, node)
        if not (hour["grid_available"] and hour["grid_tie_closed"]):
            assert settled.GridCurrent.abs().max() < 0.02, (t, "GridCurrent")
    # Direct MATLAB batch runs do not have the bridge's completion receipt.
    if not (job / "status.json").exists():
        write_json(job / "status.json", dict(job_id=job.name, status="completed",
                   native_directory=str(native), simulation_executed=True))
    manifest = native_playback.export(job, native, scene)
    timeline = read(job / "playback_timeline.json")
    for t, hour in enumerate(hours):
        records = timeline[t]["measured_nodes"]
        for node, connected in hour["eligible"].items():
            assert (records[node]["status"] == "NORMAL") == connected
    print(f"Verified {len(frame)} minute samples, {manifest['frame_count']} frames and "
          f"{manifest['command_count']} commands in {job}.", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("job", type=Path, help="Frozen input job under runs/")
    parser.add_argument("--wait", action="store_true", help="Wait for a running MATLAB job")
    args = parser.parse_args()
    check(args.job.resolve(), args.wait)
