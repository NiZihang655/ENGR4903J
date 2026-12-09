"""Check the 101–115 strip commands against the IP plan and hourly native data."""
import argparse
import csv
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "python"))
from sandbox import read_commands

ENDPOINTS = [
    ("DESD1", "ResArea1"), ("ResArea1", "WT1"), ("WT1", "CommCenterJunction"),
    ("Gen2", "CommCenterJunction"), ("PV2", "CommCenterJunction"),
    ("DESD3", "CommCenterJunction"), ("Hospital", "DESD3"), ("DESD2", "Hospital"),
    ("Gen1", "Hospital"), ("DESD2", "PV1"), ("PV1", "DESD4"), ("DESD4", "ResArea2"),
    ("ResArea2", "PV2"), ("Transformer", "LowVoltageBranches"), ("GRID", "Transformer"),
]
LOAD_TAPS = {102: "ResArea1", 113: "ResArea2"}


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def expected(edge, ends, records, deadband, rating, cue):
    """Reference model for documented display proxies and byte encoding."""
    a, b = ends
    batteries = [node for node in ends if node.startswith("DESD")]
    active = all(records.get(n, {}).get("status", "NORMAL") == "NORMAL" for n in ends)
    if edge in LOAD_TAPS:
        load = records[LOAD_TAPS[edge]]
        flow = -max(0, load["P"])
        active = load["status"] == "NORMAL"
    elif edge in (114, 115):
        flow = records["GRID"]["P"]
        if records["GRID"]["status"] != "NORMAL":
            flow = 0
    else:
        def injection(node):
            p = records.get(node, {}).get("P", 0)
            return -p if node.startswith(("ResArea", "Hospital")) else p
        flow = injection(a) - injection(b)
        for battery in batteries:
            p = records[battery]["P"]
            if p < -deadband:
                flow = p if battery == a else -p
    direction = int(flow < 0) if active else 0
    delivering = [records[n] for n in batteries if abs(records[n]["P"]) > deadband
                  and not (records[n]["P"] > 0 and records[n]["soc_pct"] <= 10 + 1e-6)]
    if not active or abs(flow) <= deadband or (batteries and not delivering):
        if cue:
            return (0, 160, 80, 12, 45), flow, "Notice"
        return (direction, 0, 0, 0, 0 if active else 45), flow, "Off"
    soc = min((r["soc_pct"] for r in delivering), default=100)
    color = 0 if soc < 20 else 64 if soc <= 30 else 96
    ratio = min(1, abs(flow) / rating)
    return (direction, color, round(80 + 175*ratio), 35, round(45 - 42*ratio)), flow, {
        96: "Green", 64: "Yellow", 0: "Red"}[color]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("job", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    cfg = read(ROOT / "config/sandbox.json")
    manifest = read(args.job / "commands_manifest.json")
    timeline = read(args.job / "playback_timeline.json")
    txt = args.job / "commands.txt"
    assert hashlib.sha256(txt.read_bytes()).hexdigest() == manifest["command_sha256"]
    assert len(timeline) == manifest["frame_count"] == 120
    commands = read_commands(txt)
    assert len(commands) == 2520 and sum(row[-1] for row in commands) == manifest["total_wait_ms"]
    raw = txt.read_text(encoding="ascii").splitlines()
    args.output.mkdir(parents=True, exist_ok=True)
    stats = []
    with (args.output / "strip_frame_audit.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["time", "device", "from", "to", "proxy_W", "state", "direction",
                         "color", "brightness", "length", "speed"])
        for edge, ends in enumerate(ENDPOINTS, 101):
            key = str(edge)
            feeder = cfg["feeders"][key]
            assert (feeder["from"], feeder["to"]) == ends and int(feeder["device_id"]) == edge
            counts = Counter()
            rows = (row for row in commands if row[0] == edge)
            for frame, row in zip(timeline, rows, strict=True):
                assert raw[frame["lines"][key]-1].split()[0] == key
                actual = row[1:6]
                wanted, flow, state = expected(edge, ends, frame["measured_nodes"],
                                               manifest["deadband_w"], feeder["rated_w"],
                                               key in frame["planned_blue"])
                assert actual == wanted, (frame["time"], edge, actual, wanted)
                counts[state] += 1
                writer.writerow([frame["time"], edge, *ends, round(flow, 5), state, *actual])
            stats.append([edge, *ends, *(counts[s] for s in ("Off", "Notice", "Green", "Yellow", "Red"))])
    with (args.output / "strip_summary.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["device", "from", "to", "off_frames", "notice_frames", "green_frames",
                         "yellow_frames", "red_frames"])
        writer.writerows(stats)
    print("Verified all 15 endpoints and 1,800 strip commands.")


if __name__ == "__main__":
    main()
