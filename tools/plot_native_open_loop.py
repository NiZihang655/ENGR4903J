"""Compare two completed native CoDEMS runs produced from the same scenario."""
import argparse
from pathlib import Path
import json
import zipfile

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("previous", type=Path, help="Daily fixed-availability native run directory")
parser.add_argument("current", type=Path, help="Hourly availability native run directory")
parser.add_argument("--output", type=Path, default=ROOT / "docs/images/native_open_loop")
args = parser.parse_args()
RUNS = [args.previous, args.current]
OUT = args.output
OUT.mkdir(parents=True, exist_ok=True)

def read(path):
    return json.loads(path.read_text(encoding="utf-8"))

def measurements(run):
    info = read(run / "run.json")
    assert info["dispatch"] == "Native daily CoDEMS" and not info["error"]
    for day in range(1, 6):
        folder = run / f"D{day}"
        assert read(folder / "consensus.json")["status"] == 1
        with zipfile.ZipFile(folder / "simulator_uncertainty.slx") as model:
            for file in model.namelist():
                if file.startswith("simulink/") and file.endswith(".xml"):
                    xml = model.read(file)
                    assert b"SIL_Bridge" not in xml and b"sil_step_client" not in xml
    df = pd.read_csv(run / "measured.csv")
    assert np.array_equal(df.seconds, np.arange(7201) * 60) and np.isfinite(df).all().all()
    return df

old, new = map(measurements, RUNS)
scenes = [read(run / "frozen_input/scenario.json") for run in RUNS]
assert scenes[0]["events"] == scenes[1]["events"]
profiles = [[d["sha256"] for d in read(run / "frozen_input/input_receipt.json")["days"]]
            for run in RUNS]
assert profiles[0] == profiles[1]
loads = ["Hospital", "CommCenter", "ResArea1", "ResArea2"]
load_cols = ["DayPowerW_" + n for n in loads]
plt.rcParams.update({"font.family": "sans-serif", "font.sans-serif": ["Arial", "DejaVu Sans"],
                     "svg.fonttype": "none", "ps.fonttype": 42, "font.size": 10,
                     "pdf.fonttype": 42, "axes.unicode_minus": False,
                     "axes.spines.top": False, "axes.spines.right": False,
                     "axes.edgecolor": "#B9C3CB", "axes.labelcolor": "#475869",
                     "xtick.color": "#465765", "ytick.color": "#465765",
                     "axes.titlecolor": "#142D3B", "axes.titleweight": "bold"})
RED, TEAL = "#C65750", "#0D6E6E"
STYLE = [dict(color=RED, lw=1.6, ls=(0,(4,2)), zorder=4),
         dict(color=TEAL, lw=2.1, zorder=3)]
VERSIONS = ["Previous: availability fixed for each day", "Current: availability specified by hour"]

def template(title, subtitle, captions, titles):
    fig, axes = plt.subplots(2, 2, figsize=(12.7, 7.7))
    fig.subplots_adjust(left=.085, right=.97, bottom=.14, top=.775, wspace=.24, hspace=.65)
    fig.text(.052, .948, title, fontsize=22, fontweight="bold", color="#172F3C")
    fig.text(.053, .901, subtitle, fontsize=11, color="#4F616C")
    fig.legend([Line2D([], [], **s) for s in STYLE], VERSIONS, ncol=2, frameon=False,
               loc="upper left", bbox_to_anchor=(.048,.879), borderaxespad=0, handlelength=3.0)
    for letter, ax, t in zip("ABCD", axes.flat, titles):
        ax.set_title(letter+"   "+t, loc="left", fontsize=13, pad=11)
        ax.grid(axis="y", color="#DDE5E8", lw=.65)
        ax.tick_params(length=3)
    fig.text(.053, .035, captions, fontsize=9, color="#52636D", linespacing=1.6)
    return fig, list(axes.flat)

def export(fig, axes, name):
    fig.canvas.draw()
    fig.savefig(OUT / (name + ".png"), dpi=300, facecolor="white")
    fig.savefig(OUT / (name + ".svg"), facecolor="white")
    fig.savefig(OUT / (name + ".pdf"), facecolor="white")
    plt.close(fig)

def day_axis(ax, day, ylabel, ticks):
    ax.set(xlim=(0,24), xticks=ticks, ylabel=ylabel, xlabel=f"Hour of day {day}")

def mark(ax, hours):
    for h in hours:
        ax.axvline(h, color="#9DAEB7", ls=":", lw=1, zorder=1)

fig, ax = template("Staged reconnection changes when loads receive power",
    "Native open-loop CoDEMS  |  One solve per day in both runs  |  Identical event table and forecast profiles",
    "A–C show hourly means of 60 one-minute samples. D integrates measured power for all four loads.\n"
    "Day 4 markers: communications center (06:00), residential area 1 (10:00), area 2 (15:00). On day 5 the grid is available at 07:00; the tie closes at 09:00.",
    ["Hospital load on day 3", "Total power delivered to loads on day 4", "Grid-tie current on day 5", "Energy delivered to all four loads"])
for k, df in enumerate([old, new]):
    minute = df.iloc[:-1]
    total = minute[load_cols].sum(axis=1)
    for a, day, series in [(ax[0],3,minute.DayPowerW_Hospital/1000),
                           (ax[1],4,total/1000),(ax[2],5,minute.GridCurrent)]:
        hourly = series.iloc[(day-1)*1440:day*1440].to_numpy().reshape(24,60).mean(axis=1)
        a.stairs(hourly, np.arange(25), baseline=None, **STYLE[k])
    energy = total.to_numpy().reshape(5,1440).sum(axis=1)/60000
    ax[3].bar(np.arange(5)+(k-.5)*.34,energy,.33,color=[RED,TEAL][k],alpha=.9,zorder=2)
    ax[3].text(3+(k-.5)*.34, energy[3]+5, f"{energy[3]:.1f}", ha="center", fontsize=8.5)
day_axis(ax[0],3,"Power (kW)",[0,6,9,12,18,24])
day_axis(ax[1],4,"Power (kW)",[0,6,10,15,18,24])
day_axis(ax[2],5,"Current (A)",[0,6,9,12,18,24])
mark(ax[0],[9]); mark(ax[1],[6,10,15]);mark(ax[2],[9])
ax[3].set(xticks=np.arange(5),xticklabels=["D1","D2","D3","D4","D5"],ylim=(0,240),
          ylabel="Energy delivered (kWh)",xlabel="Simulation day")
export(fig,ax,"01_reconnection_and_loads")

fig, ax = template("Storage discharge rises and Gen1 briefly exceeds 4 kW",
    "Native open-loop CoDEMS  |  One solve per day in both runs  |  Simulated electrical measurements",
    "A–B show one-minute samples. C integrates positive measured power separately for each of the four batteries before summing.\n"
    "D shows the lowest online voltage in minutes 05–59 of each hour. Gaps indicate disconnection. The dotted line marks 475 V (95% of nominal).",
    ["Measured Gen1 output on day 4", "Battery DESD2 state of charge on day 4", "Cumulative discharge from all four batteries", "Communications center: hourly voltage minimum"])
for k, df in enumerate([old, new]):
    minute = df.iloc[:-1]; d4=minute.iloc[4320:5760]
    ax[0].plot(np.arange(1440)/60,d4.DayPowerW_Gen1/1000,**STYLE[k])
    ax[1].plot(np.arange(1440)/60,d4.DaySOCPercent_DESD2,**STYLE[k])
    discharge=minute.filter(regex=r"^DayPowerW_DESD[1-4]$").clip(lower=0).sum(axis=1)/60000
    ax[2].plot(np.arange(7201)/60,np.r_[0,discharge.cumsum()],**STYLE[k])
    voltage=minute.DayVoltageV_CommCenter.where((minute.DaySwitch_CommCenter==1)&(minute.index%60>=5))
    hourly=voltage.groupby(minute.index//60).min()
    ax[3].stairs(hourly,np.arange(121),baseline=None,**STYLE[k])
day_axis(ax[0],4,"Power (kW)",[0,6,10,15,18,24])
day_axis(ax[1],4,"State of charge (%)",[0,6,12,18,24])
ax[0].axhline(4,color="#9B702C",lw=1,ls=":",zorder=1)
ax[0].scatter([10],[new.DayPowerW_Gen1.max()/1000],s=25,color=TEAL,zorder=5)
ax[0].annotate("4.32 kW",xy=(10,new.DayPowerW_Gen1.max()/1000),xytext=(13,4.6),
               arrowprops=dict(arrowstyle="-",color=TEAL,lw=.8),color=TEAL,fontsize=9)
ax[0].set_ylim(-.65,5.2)
mark(ax[1],[6])
for a,label in [(ax[2],"Discharge energy (kWh)"),(ax[3],"Voltage (V)")]:
    a.set(xlim=(0,120),xticks=[0,24,48,72,96,120],xticklabels=["D1","D2","D3","D4","D5","End"],
          ylabel=label,xlabel="Simulation day (ticks at midnight)")
ax[3].axhline(475,color="#9B702C",lw=1,ls=":",zorder=1)
ax[3].set_ylim(447,487)
export(fig,ax,"02_generation_storage_and_voltage")
