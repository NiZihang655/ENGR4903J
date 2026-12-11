"""Plot the hourly Stateflow results and audited sand-table commands."""
import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.colors import ListedColormap
from matplotlib.patches import Patch
from matplotlib.ticker import FormatStrFormatter
import numpy as np
import pandas as pd
from scipy.io import loadmat

LOADS = ["Hospital", "CommCenter", "ResArea1", "ResArea2"]
LABELS = ["Hospital", "Communication center", "Residential area 1", "Residential area 2"]
BATTERIES = [f"DESD{i}" for i in range(1, 5)]
COLORS = ["#0D6E6E", "#4C79A2", "#B76A46", "#73568B"]
TEAL, RED = "#0D6E6E", "#C65750"
DAYS = [f"D{i}" for i in range(1, 6)]
EVENTS = [(24, "Blackout"), (56, "Island online"), (57, "Hospital"), (78, "Comm. center"),
          (82, "Area 1"), (87, "Area 2"), (103, "Grid available"), (105, "Tie closed")]


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def new_figure(title, subtitle, shape):
    fig, axes = plt.subplots(*shape, figsize=(12.5, 7.7), layout="constrained")
    fig.suptitle(title + "\n" + subtitle, fontsize=18, color="#17313C", weight="bold")
    for ax in np.ravel(axes):
        ax.grid(axis="y", alpha=.25)
        ax.set_axisbelow(True)
        ax.spines[["top", "right"]].set_visible(False)
    return fig, axes


def time_axis(ax):
    ax.set_xlim(0, 120)
    ax.set_xticks(list(range(0, 120, 24)), DAYS)
    ax.set_xlabel("Day at 00:00")
    for hour in range(24, 120, 24):
        ax.axvline(hour, color="#D2DCE1", linewidth=.7, zorder=0)


def panel(ax, letter, name, unit=None):
    ax.set_title(f"{letter}   {name}", loc="left", fontsize=11, weight="bold")
    if unit:
        ax.set_ylabel(unit)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("job", type=Path)
    parser.add_argument("output", type=Path, help="Directory containing strip_frame_audit.csv")
    args = parser.parse_args()
    job, out = args.job, args.output
    f = pd.read_csv(job / "measured.csv").iloc[:-1].copy()
    assert np.array_equal(f.seconds, np.arange(7200)*60) and np.isfinite(f).all().all()
    f["day"] = np.repeat(DAYS, 1440)
    t = f.seconds / 3600
    loads = f[["DayPowerW_" + n for n in LOADS]].to_numpy()
    daily = loads.reshape(5, 1440, 4).sum(axis=1) / 60000
    plans = loadmat(job / "applied_hours.mat")["plans"]
    planned = plans[[4, 12, 1, 8]].T.reshape(5, 24, 4).sum(axis=1) / 1000
    receipts = [read(job / d / "consensus.json") for d in DAYS]
    assert all(r["status"]==1 and abs(r["end_seconds"]-86400)<1e-4 for r in receipts)
    end_soc=np.array([read(job / d / "schedule_audit.json")["end_soc_pct"] for d in DAYS])
    connected = f[["DaySwitch_" + n for n in BATTERIES]].to_numpy() == 1
    connected_by_day = connected.reshape(5, 1440, len(BATTERIES)).any(axis=1)
    soc_errors = np.where(connected_by_day, abs(end_soc - 50), 0).max(axis=1)
    soc_errors[~connected_by_day.any(axis=1)] = np.nan
    v = f[["DayVoltageV_" + n for n in LOADS]].to_numpy()
    mask = (f[["DaySwitch_" + n for n in LOADS]].to_numpy() == 1) & ((np.arange(7200)%60 >= 5)[:, None])
    stable_voltage = np.where(mask, v, np.nan)
    rows = []
    for i, day in enumerate(DAYS):
        samples = f.iloc[i*1440:(i+1)*1440]
        vv = stable_voltage[i*1440:(i+1)*1440]
        row = {"day": day, "load_kWh": daily[i].sum(), "scheduled_load_kWh": planned[i].sum(),
               "gen1_kWh": samples.DayPowerW_Gen1.sum()/60000,
               "gen2_kWh": samples.DayPowerW_Gen2.sum()/60000,
               "renewables_kWh": samples[["DayPowerW_" + n for n in ("PV1", "PV2", "WT1")]].sum().sum()/60000,
               "min_online_voltage_min05_59_V": np.nanmin(vv) if np.isfinite(vv).any() else np.nan,
               "max_online_voltage_min05_59_V": np.nanmax(vv) if np.isfinite(vv).any() else np.nan,
               "active_storage_count": int(connected_by_day[i].sum()),
               "max_soc_error_pp": soc_errors[i],
               "schedule_status": receipts[i]["status"]}
        row.update({n + "_kWh": daily[i, j] for j, n in enumerate(LOADS)})
        row.update({n + "_end_soc_pct": (end_soc[i,j] if connected_by_day[i,j] else np.nan) for j, n in enumerate(BATTERIES)})
        rows.append(row)
    pd.DataFrame(rows).to_csv(out / "five_day_statistics.csv", index=False)

    print(pd.DataFrame(rows).round(5).to_string(index=False))
    print("total",daily.sum(),planned.sum(),"by load",daily.sum(axis=0))
    print("island CommCenter min/mean/max",np.nanmin(stable_voltage[5760:6300,1]),np.nanmean(stable_voltage[5760:6300,1]),np.nanmax(stable_voltage[5760:6300,1]))
    print("online ranges",np.nanmin(np.where(connected,f[["DaySOCPercent_"+n for n in BATTERIES]],np.nan),axis=0),np.nanmax(np.where(connected,f[["DaySOCPercent_"+n for n in BATTERIES]],np.nan),axis=0))
    fig1, ax = new_figure("Five-day service restoration",
                          "Stateflow CoDEMS  |  1 min  |  A and C omit the midnight initialization samples", (2, 2))
    show_power = f.seconds % 86400 != 0
    for j, name in enumerate(LABELS):
        ax[0, 0].plot(t, np.where(show_power, loads[:, j]/1000, np.nan), lw=1.3, label=name, color=COLORS[j])
        ax[0, 1].bar(DAYS, daily[:, j], bottom=daily[:, :j].sum(axis=1), color=COLORS[j], label=name)
    ax[0, 0].legend(ncol=2, frameon=False, fontsize=8)
    panel(ax[0, 0], "A", "Load power", "Power (kW)")
    panel(ax[0, 1], "B", "Daily delivered energy", "Energy (kWh)")
    ax[0, 1].scatter(DAYS, planned.sum(axis=1), color=RED, marker="_", s=160,
                     linewidths=2, label="Scheduled energy", zorder=4)
    ax[0, 1].legend(ncol=2, frameon=False, fontsize=8, loc="upper center",
                    bbox_to_anchor=(.5, -.075))
    for j, name in enumerate(("Gen1", "Gen2")):
        ax[1, 0].plot(t, f["DayPowerW_" + name].where(show_power)/1000, color=COLORS[j], label=name)
    ax[1, 0].plot(t, f[["DayPowerW_" + n for n in ("PV1", "PV2", "WT1")]].sum(axis=1).where(show_power)/1000,
                  color=COLORS[2], label="Wind and solar")
    ax[1, 0].legend(frameon=False, fontsize=8)
    panel(ax[1, 0], "C", "Generator and renewable power", "Power (kW)")
    ax[1, 1].scatter([hour for hour, _ in EVENTS], np.arange(len(EVENTS)), color=TEAL, s=28)
    for i, (hour, _) in enumerate(EVENTS):
        ax[1, 1].annotate(f"D{hour//24+1} {hour%24:02d}:00", (hour, i), xytext=(-7, 0),
                          textcoords="offset points", ha="right", va="center", fontsize=8)
    ax[1, 1].set_yticks(np.arange(len(EVENTS)), [name for _, name in EVENTS])
    ax[1, 1].invert_yaxis()
    panel(ax[1, 1], "D", "Restoration milestones")
    for a in (ax[0, 0], ax[1, 0], ax[1, 1]):
        time_axis(a)

    fig2, ax = new_figure("Storage and voltage performance", "SOC at each day boundary  |  Voltage from online nodes, minutes 05–59 of each hour", (2, 2))
    for j, name in enumerate(BATTERIES):
        online = f["DaySwitch_" + name] == 1
        s = f["DaySOCPercent_" + name]
        ax[0, 0].plot(t, s.where(online), label=name, color=COLORS[j], lw=1.35)
        first = np.flatnonzero(online)[0]
        ax[0, 0].scatter(t.iloc[first], s.iloc[first], color=COLORS[j], s=14)
    time_axis(ax[0, 0])
    panel(ax[0, 0], "A", "Storage SOC while connected", "SOC (%)")
    ax[0, 0].axhline(50, ls="--", lw=.9, color="#899AA4")
    ax[0, 0].legend(ncol=2, frameon=False, fontsize=8)
    ax[0, 1].bar(DAYS, soc_errors, color=TEAL)
    ax[0, 1].set_ylim(0, np.nanmax(soc_errors)*1.28)
    ax[0, 1].yaxis.set_major_formatter(FormatStrFormatter("%.3f"))
    for i, error in enumerate(soc_errors):
        text = f"{error:.4f} pp" if np.isfinite(error) else "No active\nstorage"
        ax[0, 1].annotate(text, (i, error if np.isfinite(error) else 0),
                          xytext=(0, 4), textcoords="offset points", ha="center", fontsize=8)
    panel(ax[0, 1], "B", "Midnight SOC error for batteries used that day", "Maximum deviation (percentage points)")
    for j, name in enumerate(LABELS):
        ax[1, 0].plot(t, stable_voltage[:, j], color=COLORS[j], label=name, lw=.8)
    for bound in (450, 550):
        ax[1, 0].axhline(bound, ls=":", color=RED, lw=.85)
    panel(ax[1, 0], "C", "Five-day terminal voltage", "Voltage (V)")
    ax[1, 0].legend(ncol=2, frameon=False, fontsize=8)
    time_axis(ax[1, 0])
    d5 = f.iloc[5761:]
    for j, name in enumerate(LABELS):
        ax[1, 1].plot(d5.seconds/3600-96, d5["DayVoltageV_" + LOADS[j]], color=COLORS[j], lw=1, label=name)
    ax[1, 1].axhline(475, color=RED, ls="--", lw=.85, label="475 V reference")
    ax[1, 1].axvspan(0, 9, color="#DBE6EB", alpha=.55, zorder=0, label="Island operation")
    ax[1, 1].set(xlim=(0,24), xlabel="D5 local time (h)")
    panel(ax[1, 1], "D", "D5 voltage after startup and grid reconnection", "Voltage (V)")
    ax[1, 1].legend(ncol=2, frameon=False, fontsize=8)

    fig3, axis = new_figure("Sand-table feeder states", "Final 120-second playback  |  15 strips  |  One frame per simulated hour", (1, 1))
    audited = pd.read_csv(out / "strip_frame_audit.csv")
    states = ["Off", "Notice", "Green", "Yellow", "Red"]
    palette = ["#E8EDF0", "#477ACC", "#2B8A60", "#D69D37", "#BB4843"]
    values = audited.state.map(dict(zip(states, range(len(states))))).to_numpy().reshape(15, 120)
    axis.imshow(values, aspect="auto", extent=(0,120,115.5,100.5), cmap=ListedColormap(palette), vmin=-.5, vmax=4.5)
    axis.set_yticks(np.arange(101, 116))
    axis.set_ylabel("Strip ID")
    time_axis(axis)
    axis.legend(handles=[Patch(color=c, label=s) for c,s in zip(palette,states)],
                frameon=False, ncol=5, bbox_to_anchor=(.5, -.10), loc="upper center")
    with PdfPages(out / "five_day_results.pdf") as pdf:
        for fig, name in zip((fig1, fig2, fig3), ("01_service_restoration", "02_storage_and_voltage", "03_feeder_states")):
            pdf.savefig(fig, facecolor="white")
            fig.savefig(out / (name + ".png"), dpi=170, facecolor="white")


if __name__ == "__main__":
    main()
