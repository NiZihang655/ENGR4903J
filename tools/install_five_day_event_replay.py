"""Install the published five-day native measurements and optionally stage the TXT."""
import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "python"))
from integrated_playback import atomic, publish
from native_playback import export


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", action="store_true", help="Stage the 120-second TXT in the idle controller")
    args = parser.parse_args()
    runs = ROOT / "runs"
    runs.mkdir(exist_ok=True)
    demo = ROOT / "demo/five_day_event_dispatch"
    with ZipFile(demo / "native_results.zip") as archive, tempfile.TemporaryDirectory(dir=runs) as tmp:
        temp = Path(tmp)
        for entry in archive.infolist():
            path = (temp / entry.filename).resolve()
            path.relative_to(temp.resolve())
            if entry.is_dir():
                path.mkdir(parents=True, exist_ok=True)
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(entry) as source, path.open("wb") as target:
                    shutil.copyfileobj(source, target)
        for folder in temp.iterdir():
            dest = runs / folder.name
            if not dest.exists():
                folder.rename(dest)
    job = runs / "d5_island_feedback_20261209_final"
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
