"""Install the published five-day native measurements and optionally stage the TXT."""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "python")]
from integrated_playback import atomic, publish
from launch import install_event_demo
from native_playback import export


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", action="store_true", help="Stage the 120-second TXT in the idle controller")
    args = parser.parse_args()
    demo = ROOT / "demo/five_day_event_dispatch"
    job = install_event_demo()
    scene = json.loads((job / "frozen_input/scenario.json").read_text(encoding="utf-8"))
    manifest = export(job, job, scene)
    if (job / "commands.txt").read_bytes() != (demo / "commands.txt").read_bytes():
        raise RuntimeError("Generated playback differs from the published TXT")
    print(f"Verified {manifest['frame_count']} frames and {manifest['command_count']} commands in {job}")
    if args.stage:
        atomic(ROOT / "runtime/multiday/result.json", json.dumps(
            dict(job_id=job.name, native_directory=str(job))).encode())
        status = publish(dict(output_dir=str(job), job_id=job.name, scenario_sha256=manifest["scenario_sha256"]))
        if not status.get("integrated_commands_file"):
            raise SystemExit("TXT saved. Stop LabVIEW playback and run the installer again with --stage.")
        print("TXT ready in the LabVIEW controller.")


if __name__ == "__main__":
    main()
