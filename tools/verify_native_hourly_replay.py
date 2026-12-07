"""Check the local integration run and export its measured replay without staging hardware."""
import argparse
import json
import sys
import time
import xml.etree.ElementTree as ET
from zipfile import ZipFile
from pathlib import Path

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
