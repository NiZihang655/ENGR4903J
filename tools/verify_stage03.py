"""Audit readiness-aligned measured data from the stage 03 default template."""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

folder = Path(sys.argv[1])
run = json.loads((folder / "run.json").read_text(encoding="utf-8"))
df = pd.read_csv(folder / "measured.csv")
seconds = df.seconds.to_numpy()
assert len(seconds) and np.isfinite(seconds).all()
assert np.allclose(seconds, np.arange(len(seconds))*60, atol=1e-4, rtol=0)
midnights = []
for day in range(1, 5):
    idx = 1440*day
    if idx+1 >= len(df):
        break
    states = {}
    for k, capacity in enumerate((12000, 9000, 16000, 10000), 1):
        soc = df[f"DaySOCPercent_DESD{k}"].iloc[idx-1:idx+2].to_numpy()
        power = df[f"DayPowerW_DESD{k}"].iloc[idx-1:idx+1].to_numpy()
        states[f"DESD{k}"] = dict(soc_percent=soc.tolist(),
                                   residual_Wh=(np.diff(soc)*capacity/100+power/60).tolist())
    switches = {col: df[col].iloc[idx-1:idx+2].tolist() for col in df if col.startswith("DaySwitch_")}
    midnights.append(dict(day_end=day, storage=states, switches=switches))
events = {}
for label, hour in (("D2_grid_loss",30),("D3_hospital",57),("D4_comm",78),
                    ("D4_area1",82),("D4_area2",87),("D5_available",103),("D5_tie",105)):
    for suffix, offset in (("before",-0.5),("after",0.5)):
        idx = int((hour+offset)*60)
        if idx<len(df):
            events[label+"_"+suffix]=df.iloc[idx].to_dict()
report=dict(native_error=run["error"], samples=len(df), full_duration=len(df)==7201,
            finite=bool(np.isfinite(df.to_numpy()).all()), midnights=midnights, events=events)
report["midnight_energy_pass"]=len(midnights)==4 and all(
    max(map(abs,entry["residual_Wh"]))<0.1 for day in midnights for entry in day["storage"].values())
report["daily_end_soc_percent"]=[df.loc[j*1440,[f"DaySOCPercent_DESD{k}" for k in range(1,5)]].tolist()
                                 for j in range(1,6) if j*1440<len(df)]

# Frozen default event hours and measured responses in the same job.
job = Path(run["job"])
hours = json.loads((job / "hours.json").read_text(encoding="utf-8"))
scene = json.loads((job / "scenario.json").read_text(encoding="utf-8"))
checks = {}
audit = []
load_ids = ("Hospital","CommCenter","ResArea1","ResArea2")
for i, h in enumerate(hours):
    # Exclude the boundary transient; retain extrema for the final 55 min.
    segment = df.iloc[60*i+5:60*(i+1)]
    if len(segment) != 55:
        break
    grid = h["grid_available"] and h["grid_tie_closed"]
    row = dict(hour=i,grid_closed=grid,grid_current_max_A=segment.GridCurrent.abs().max())
    if not grid:
        checks[f"hour_{i}_tie_open"] = row["grid_current_max_A"] < 0.02
    for node in load_ids:
        v = segment["DayVoltageV_"+node]
        p = segment["DayPowerW_"+node]
        expected = bool(h["eligible"][node])
        actual = segment["DaySwitch_"+node]
        ok = bool((actual==expected).all())
        if expected:
            ok = ok and v.min()>=450 and v.max()<=550 and p.min()>0
        else:
            ok = ok and p.abs().max()<1 and segment["DayCurrentA_"+node].abs().max()<0.02
        checks[f"hour_{i}_{node}"] = ok
        row[node] = dict(closed=expected,min_V=v.min(),max_V=v.max(),mean_W=p.mean())
    for node in ("WT1","Gen1","Gen2","DESD1","DESD2","DESD3","DESD4"):
        expected = (node in h["connected_storage"] if node.startswith("DESD") else
                    h["generators"][node] if node.startswith("Gen") else h["renewable_factors"][node]>0)
        if "DaySwitch_"+node in segment:
            checks[f"hour_{i}_{node}_switch"] = bool((segment["DaySwitch_"+node]==expected).all())
        if not expected:
            checks[f"hour_{i}_{node}_off"] = segment["DayPowerW_"+node].abs().max()<1
    audit.append(row)
for k,cap in enumerate((12000,9000,16000,10000),1):
    soc=df[f"DaySOCPercent_DESD{k}"].to_numpy()
    watts=df[f"DayPowerW_DESD{k}"].to_numpy()
    err=np.max(np.abs(cap*(soc-soc[0])/100+np.r_[0,np.cumsum(watts[:-1])/60]))
    checks[f"DESD{k}_whole_run_energy"] = err<0.2
    checks[f"DESD{k}_bounds"] = min(soc)>=10 and max(soc)<=80
    report[f"DESD{k}_energy_error_Wh"]=err
    report[f"DESD{k}_SOC_range"]=[min(soc),max(soc)]
    if scene["terminal_soc_percent"] is not None:
        report[f"DESD{k}_max_terminal_deviation_pp"]=max(abs(soc[1440::1440]-scene["terminal_soc_percent"]))
report["hourly"]=audit
report["failed_physical_checks"]=[key for key,ok in checks.items() if not ok]

# Jointly verify the applied settings and measured feedback.
from scipy.io import loadmat
import hashlib
applied = loadmat(folder/"applied_hours.mat",simplify_cells=True)
plans = applied["plans"]
power_cols = [f"DayPowerW_DESD{k}" for k in range(1,5)]
storage_power = df[power_cols].to_numpy()
report["measured_daily_discharge_kWh"] = [
    np.maximum(storage_power[i:i+1440],0).sum()/60000
    for i in range(0,len(df)-1,1440)]
profile_receipt = json.loads((job/"input_receipt.json").read_text())
report["profile_hashes_match"] = all(hashlib.sha256((job/entry["file"]).read_bytes()).hexdigest()==entry["sha256"]
                                     for entry in profile_receipt["days"])
report["specified_storage_setpoint_errors"] = [
    [i,node,req,plans[[5,6,9,11][int(node[-1])-1],i]] for i,h in enumerate(hours)
    for node,req in h["storage_power_w"].items()
    if abs(plans[[5,6,9,11][int(node[-1])-1],i]-req)>1e-6]
report["all_daily_scheduled_net_Wh"] = plans[[5,6,9,11]].reshape(4,-1,24).sum(axis=2).T.tolist()
report["arrival_measured_soc_percent"] = [[i,node,v,df[f"DaySOCPercent_{node}"].iloc[60*i]]
                                          for i,h in enumerate(hours) if 60*i<len(df)
                                          for node,v in h["arrivals"].items()]
if len(df)==7201:
    report["blackout_max_abs_load_W"]=df.iloc[30*60+1:56*60][["DayPowerW_"+n for n in load_ids]].abs().max().to_dict()
    report["island_max_abs_grid_A"]=df.GridCurrent.iloc[30*60:105*60].abs().max()
    report["eligible_load_voltage_min_V"]={
        n:min(item[n]["min_V"] for item in audit if item[n]["closed"]) for n in load_ids}


order=json.loads((folder/"compiled.json").read_text())["agent_order"]
days=[]
for i,h in enumerate(hours):
    if i%24==0:
        days.append(dict(day=i//24+1,profile_sha256=profile_receipt["days"][i//24]["sha256"],hours=[]))
    entry=dict(hour=i%24,events=h,lookup_W=dict(zip(order,plans[:,i])),
               tie=bool(applied["tie"][i]))
    if "island" in applied:
        entry["Gen1_voltage_control"]=bool(applied["island"][i])
    days[-1]["hours"].append(entry)
(folder/"daily_applied.json").write_text(json.dumps(days,indent=2,allow_nan=False),encoding="utf-8")
(folder/"verification.json").write_text(json.dumps(report,indent=2,allow_nan=False),encoding="utf-8")
