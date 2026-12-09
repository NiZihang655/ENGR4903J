"""Export measured multiday Results to the native sand-table protocol."""
import hashlib
import json
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

import integrated_playback as player
import multiday_inputs as inputs
from device_mapping import COLOR_BLUE, LED_BRIGHTNESS_MIN, LED_SPEED_MAX
from project_config import ROOT
from recovery_playback import _schedule_notices, NOTICE_LENGTH
from sandbox import DEVICE_IDS, _parameters, read_commands, sha


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def digest(data):
    return hashlib.sha256(data).hexdigest()


def measured_frame(native, days):
    run = read(native / "run.json")
    if run["error"] or not np.isclose(run["end_seconds"], days*86400, rtol=0, atol=1e-4):
        raise ValueError("Incomplete native simulation")
    data = (native / "measured.csv").read_bytes()
    from io import BytesIO
    frame = pd.read_csv(BytesIO(data))
    if (len(frame) != days*1440+1 or not np.isfinite(frame.to_numpy()).all()
            or not np.allclose(frame.seconds, np.arange(len(frame))*60, rtol=0, atol=1e-4)):
        raise ValueError("Incomplete or invalid native minute samples")
    return frame, digest(data)


def sources(job, native, scene):
    frozen = native / "frozen_input"
    original = Path(read(native / "run.json")["job"]).resolve()
    receipt = read(frozen / "input_receipt.json")
    # A packaged formal run may be checked out under a different project root.
    if job == native and original.name == receipt["job_id"]:
        original = job.parent / original.name
    if original.parent != (ROOT/"runs").resolve() or original.name != receipt["job_id"]:
        raise ValueError("Frozen job identity mismatch")
    if job == native:
        verification = read(native / "verification.json")
        if not all(verification[k] for k in ("full_duration","finite","profile_hashes_match")) or verification["native_error"]:
            raise ValueError("Native verification incomplete")
    else:
        status = read(job / "status.json")
        if (original != job or native != job.with_name(job.name+"_native")
                or status.get("status") != "completed" or status.get("job_id") != job.name
                or not status.get("simulation_executed") or Path(status["native_directory"]).resolve() != native):
            raise ValueError("No matching completed native job")
        verification = {}
    for filename in ("hours.json","scenario.json","input_receipt.json"):
        if sha(original/filename) != sha(frozen/filename):
            raise ValueError("Frozen input mismatch: "+filename)
    saved = read(frozen/"scenario.json")
    physical = lambda value: {k:v for k,v in value.items() if k!="playback_ms"}
    if physical(scene) != physical(saved):
        raise ValueError("Scenario mismatch. Run the current scenario")
    hours = read(frozen/"hours.json")
    days = scene["days"]
    if len(hours)!=24*days or receipt["hours"]!=len(hours) or len(receipt["days"])!=days:
        raise ValueError("Incomplete frozen schedule")
    for i,day in enumerate(receipt["days"],1):
        token = day["sha256"]
        if (day["day"]!=i or day["file"]!=f"profiles/{token}.mat" or
                sha(frozen/day["file"])!=token or sha(inputs.source(scene,f"D{i}"))!=token):
            raise ValueError(f"D{i} forecast mismatch")
    return hours, receipt, verification


def export(job, native, scene):
    job, native = Path(job).resolve(), Path(native).resolve()
    if job.parent != ROOT/"runs" or native.parent != job.parent:
        raise ValueError("Invalid native job directory")
    hours, receipt, verification = sources(job,native,scene)
    frame, model_hash = measured_frame(native,scene["days"])
    manifest_path = job/"commands_manifest.json"
    if manifest_path.exists():
        old = read(manifest_path)
        if old.get("measured_sha256") != model_hash or old.get("simulation_output_sha256") not in (None,sha(native/"simulation_output.mat")):
            raise ValueError("Existing export has a different measurement identity")
    duration = scene["playback_ms"]
    if type(duration)!=int or duration<len(hours):
        raise ValueError("Invalid duration")
    config = ROOT/"config/sandbox.json"
    topology = read(config)
    deadband = topology["feeder_display"]["deadband_w"]
    notices = _schedule_notices(hours, topology["notice_feeders"], hospital_pickup_cue=True)
    lines = [f"# Native Simulink | {job.name} | measured_sha256={model_hash}"]
    timeline = []
    means = frame.iloc[:-1].groupby(np.arange(len(frame)-1)//60).mean()
    for hour, step in enumerate(hours):
        mean, start, settled = means.iloc[hour], frame.iloc[hour*60], frame.iloc[hour*60+1]
        commands_at = {}
        records = {}
        for name, cfg in topology["nodes"].items():
            kind = cfg["type"]
            if kind=="Grid":
                closed = step["grid_available"] and step["grid_tie_closed"]
                power = mean.GridCurrent*500  # nominal DC bus; display estimate
            else:
                sw = frame["DaySwitch_"+name].iloc[hour*60+1:(hour+1)*60]
                if not sw.isin([0,1]).all() or sw.nunique()!=1:
                    raise ValueError(f"Unstable hourly switch {name} at hour {hour}")
                closed = bool(settled["DaySwitch_"+name])
                power = mean["DayPowerW_"+name]
            rec = dict(P=float(power),status="NORMAL" if closed else "ISOLATED")
            if kind=="DESD":
                rec.update(soc_pct=float(start["DaySOCPercent_"+name]),voltage_v=float(start["DayVoltageV_"+name]))
            records[name]=rec
        if records["GRID"]["status"] != "NORMAL" and frame.GridCurrent.iloc[hour*60+1:(hour+1)*60].abs().max() >= 0.02:
            raise ValueError(f"Open grid tie has measured current at hour {hour}")
        flows={}
        for edge, cfg in topology["feeders"].items():
            for end,sign in (("from",1),("to",-1)):
                name=cfg[end]
                if name.startswith("DESD") and records[name]["P"] < -deadband:
                    flows[edge]=sign*records[name]["P"]
        commands=_parameters(records,topology,branch_flows=flows)
        if set(commands)!=DEVICE_IDS:
            raise ValueError("Incomplete device map")
        cues={}
        for device, targets in notices[hour].items():
            if not commands[device][2]:
                commands[device]=(topology["direction_forward"],COLOR_BLUE,LED_BRIGHTNESS_MIN,NOTICE_LENGTH,LED_SPEED_MAX)
                cues[device]=targets
        time=f"D{hour//24+1} {hour%24:02}:00"
        at=round(hour*duration/len(hours))
        wait=round((hour+1)*duration/len(hours))-at
        lines.append(f"# {time} | {at} ms")
        for index,(dev,args) in enumerate(commands.items(),1):
            lines.append(" ".join(map(str,(dev,*args)))+f" | {wait if index==len(commands) else 0}")
            commands_at[dev]=len(lines)
        timeline.append(dict(time=time,playback_ms=at,lines=commands_at,planned_blue=cues,
                             measured_nodes=records,grid_current_mean_A=float(mean.GridCurrent),
                             hospital_current_mean_A=float(mean.DayCurrentA_Hospital),
                             hospital_supplied=records["Hospital"]["status"]=="NORMAL" and records["Hospital"]["P"]>deadband))
    with tempfile.TemporaryDirectory(dir=job) as tmp:
        txt=Path(tmp)/"commands.txt"
        txt.write_bytes(("\n".join(lines)+"\n").encode("ascii"))
        rows=read_commands(txt)
        if sum(r[-1] for r in rows)!=duration or len(rows)!=len(hours)*len(DEVICE_IDS):
            raise ValueError("Invalid playback timing")
        identity=dict(scene=sha(native/"frozen_input/scenario.json"),hours=sha(native/"frozen_input/hours.json"),
                      profiles=[d["sha256"] for d in receipt["days"]])
        feeder_sources = {}
        for edge, feeder in topology["feeders"].items():
            endpoints = [feeder["from"], feeder["to"]]
            if feeder.get("series_with", edge) == "115":
                method = "signed mean GridCurrent A x nominal 500 V; zero when tie is open"
            elif "load_terminal" in feeder:
                method = "online load terminal demand: " + feeder["load_terminal"]
            elif feeder["to"] in topology.get("junctions", ()):
                method = "device signed power at the common junction"
            else:
                method = "endpoint injection difference; charging storage overrides direction"
            feeder_sources[edge] = dict(endpoints=endpoints, method=method, direct_branch_wattmeter=False)
        manifest=dict(schema="sandbox_commands_v1",playback_kind="native_multiday",available=True,
                      job_id=job.name,input_job_id=receipt["job_id"],scenario_sha256=digest(json.dumps(identity,sort_keys=True).encode()),
                      inputs=identity,physical_simulation_executed=True,measured_csv=str(native/"measured.csv"),
                      simulation_output_sha256=sha(native/"simulation_output.mat"),measured_sha256=model_hash,command_sha256=sha(txt),commands_file=str(job/"commands.txt"),
                      frame_count=len(hours),command_count=len(rows),total_wait_ms=duration,
                      deadband_w=deadband,mapping_config_sha256=sha(config),mapping_profile=topology["mapping_profile"],
                      sampling="Signed W and A: arithmetic mean of 60 minute samples [hour,next hour). OLED: hour start SOC % and V. Relay 91: measured switch at +1 min, stable through +59. Grid bit: frozen tie command.",
                      direction="Positive from configured from to to; positive storage W discharges. Blue is planned connection only.",
                      feeder_sources=feeder_sources,
                      physical_check_exceptions=verification.get("failed_physical_checks",[]))
        player.atomic(job/"commands.txt",txt.read_bytes())
        player.atomic(job/"playback_timeline.json",json.dumps(timeline,indent=2).encode())
        player.atomic(manifest_path,json.dumps(manifest,indent=2).encode())
    return manifest


def stage(job,native,scene):
    try:
        m=export(job,native,scene)
        result=player.publish(dict(output_dir=str(job),job_id=m["job_id"],scenario_sha256=m["scenario_sha256"]))
    except Exception as exc:
        player.invalidate(str(exc))
        raise
    loaded="integrated_commands_file" in result
    label="TXT Ready" if loaded else "TXT saved. Stop playback to stage"
    if m.get("physical_check_exceptions"):
        label += f"  {len(m['physical_check_exceptions'])} model warnings"
    return dict(status=f"{label}  {m['total_wait_ms']//1000} s  {m['command_count']} cmds  Job {m['job_id'][:8]}",
                commands_published=loaded,job_id=m["job_id"],command_sha256=m["command_sha256"])
