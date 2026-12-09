"""Compare the D5 island interval of two five-day native event-dispatch runs."""
import argparse
import hashlib
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
import numpy as np
import pandas as pd
from scipy.io import loadmat


LOADS = ["ResArea1", "Hospital", "ResArea2", "CommCenter"]
POWER = ["DayPowerW_" + name for name in LOADS]
VOLTAGE = ["DayVoltageV_" + name for name in LOADS]
SWITCH = ["DaySwitch_" + name for name in LOADS]
STYLES = [dict(color="#C65750", ls="--", lw=1.65, zorder=3),
          dict(color="#0D6E6E", ls="-", lw=1.9, zorder=2)]


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def inputs(run):
    frozen = run / "frozen_input"
    receipt = read(frozen / "input_receipt.json")
    for day in receipt["days"]:
        assert hashlib.sha256((frozen / day["file"]).read_bytes()).hexdigest() == day["sha256"]
    return receipt, read(frozen / "hours.json")


def measurements(run):
    status = read(run / "run.json")
    assert status["error"] == "" and status["dispatch"] == "Event-triggered CoDEMS"
    frame = pd.read_csv(run / "measured.csv")
    assert np.array_equal(frame.seconds, np.arange(7201) * 60) and np.isfinite(frame).all().all()
    return frame


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("baseline", "revised", "output"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("--voltage-feedback", action="store_true",
                        help="Compare synchronized profiles with and without remote voltage feedback")
    args = parser.parse_args()
    runs = [args.baseline, args.revised]
    receipt, hours = inputs(runs[0])
    assert inputs(runs[1]) == (receipt, hours)
    day = hours[96:120]
    tie = [h["grid_available"] and h["grid_tie_closed"] for h in day]
    assert tie == [False] * 9 + [True] * 15
    args.output.mkdir(parents=True, exist_ok=True)
    fig, grid = plt.subplots(3, 2, figsize=(12.4, 10.2))
    axes = grid.ravel()
    titles = ["Communication center startup load", "Communication center startup voltage",
              "Hospital terminal voltage", "Communication center terminal voltage",
              "Gen2 output through reconnection", "Energy delivered to four loads"]
    units = ["Load power (kW)", "Voltage (V)", "Voltage (V)", "Voltage (V)",
             "Terminal power (kW)", "Cumulative energy (kWh)"]
    generator = 1 if args.voltage_feedback else 2
    rating_kw = 4 if generator == 1 else 6
    references = (475,) if args.voltage_feedback else (450, 550)
    labels = (["Synchronized profiles", "With remote voltage feedback"] if args.voltage_feedback
              else ["Baseline", "Synchronized profiles"])
    titles[4] = f"Gen{generator} output through reconnection"
    for i, ax in enumerate(axes):
        ax.set_title(f"{'ABCDEF'[i]}   {titles[i]}", loc="left", weight="bold", fontsize=12)
        ax.set_xlabel("Minutes after midnight" if i < 2 else "D5 local time (h)")
        ax.set_ylabel(units[i])
        ax.grid(axis="y", color="#DFE6E9", lw=.75)
        ax.spines[["top", "right"]].set_visible(False)
        ax.spines[["bottom", "left"]].set_color("#B9C3CB")
        if i in (2, 3, 4):
            ax.axvspan(0, 9, color="#EAF0F2", zorder=0)
            ax.axvline(9, color="#667780", ls=":", lw=1)
            ax.set_xlim(0, 12)
            ax.set_xticks([0, 3, 6, 9, 12])
        if i in (1, 2, 3):
            for bound in references:
                ax.axhline(bound, color="#886C39", lw=.85, ls=":")
    axes[4].axhline(rating_kw, color="#886C39", lw=.9, ls=":")
    rows, daily = [], []
    for run, label, style in zip(runs, ["Baseline", "Revised"], STYLES):
        full = measurements(run)
        for d in range(1, 6):
            stats = read(run / f"D{d}" / "consensus.json")
            end = np.array(stats["measured_end_soc_percent"])
            frame = full.iloc[(d-1)*1440:d*1440]
            volts = frame[VOLTAGE].to_numpy()
            online = frame[SWITCH].to_numpy() > .5
            valid = online & ((np.arange(1440) % 60 >= 5)[:, None])
            daily.append(dict(run=label, day=d, end_soc_max_error_pp=max(abs(end-50)),
                              plan_residual_max_W=stats["max_plan_imbalance_W"],
                              min_online_V=volts[valid].min() if valid.any() else np.nan,
                              max_online_V=volts[valid].max() if valid.any() else np.nan))
        f = full.iloc[5760:7200].reset_index(drop=True)
        island = f.iloc[:540]
        v = island[VOLTAGE].to_numpy()
        online = island[SWITCH].to_numpy() > .5
        eligible = online & ((np.arange(540) % 60 >= 5)[:, None])
        def node_hours(mask):
            return mask.reshape(9, 60, 4).any(axis=1).sum()
        p = island[POWER].sum(axis=1).to_numpy()
        plans = loadmat(run / "applied_hours.mat")["plans"]
        planned = plans[[1, 4, 8, 12], 96:105].sum() / 1000
        cumulative = np.r_[0, np.cumsum(p) / 60000]
        row = dict(run=label, eligible_node_hours=node_hours(eligible),
                   above_550_node_hours=node_hours(eligible & (v > 550)),
                   below_450_node_hours=node_hours(eligible & (v < 450)),
                   below_475_node_hours=node_hours(eligible & (v < 475)),
                   comm_minutes_below_475=(island.DayVoltageV_CommCenter < 475).sum(),
                   min_all_online_V=v[online].min(), max_all_online_V=v[online].max(),
                   min_steady_online_V=v[eligible].min(), max_steady_online_V=v[eligible].max(),
                   planned_load_kWh=planned, measured_load_kWh=cumulative[-1],
                   max_abs_grid_current_A=island.GridCurrent.abs().max(),
                   startup_1min_comm_W=f.DayPowerW_CommCenter[1],
                   end_soc_max_error_pp=max(abs(end-50)))
        for k, rating in [(1, 4000), (2, 6000)]:
            g = f[f"DayPowerW_Gen{k}"]
            row[f"gen{k}_island_peak_kW"] = g.iloc[:540].max()/1000
            row[f"gen{k}_island_min_kW"] = g.iloc[:540].min()/1000
            row[f"gen{k}_island_points_above_rating"] = (g.iloc[:540] > rating).sum()
            row[f"gen{k}_day_peak_kW"] = g.max()/1000
            row[f"gen{k}_day_points_above_rating"] = (g > rating).sum()
        rows.append(row)
        axes[0].plot(f.index[:16], f.DayPowerW_CommCenter[:16]/1000, **style)
        axes[1].plot(f.index[:16], f.DayVoltageV_CommCenter[:16], **style)
        for ax, name in zip(axes[2:4], ["Hospital", "CommCenter"]):
            ax.plot(f.index[:721]/60, f["DayVoltageV_"+name][:721], **style)
        axes[4].plot(f.index[:721]/60, f[f"DayPowerW_Gen{generator}"][:721]/1000, **style)
        axes[5].plot(np.arange(541)/60, cumulative, **style)
    plan_line = np.r_[0, np.cumsum(plans[[1, 4, 8, 12], 96:105].sum(axis=0))/1000]
    axes[5].plot(np.arange(10), plan_line, color="#43515A", lw=1.1, ls=":", label="Load plan")
    axes[5].legend(frameon=False, loc="upper left")
    axes[2].sharey(axes[3])
    fig.subplots_adjust(left=.085, right=.98, top=.855, bottom=.085, wspace=.22, hspace=.54)
    fig.text(.065, .96, "D5 island operation and grid reconnection", fontsize=21, weight="bold", color="#172F3C")
    fig.text(.066, .93, "Native Simulink  |  Same five-day inputs  |  Grid available at 07:00, tie closed at 09:00", color="#52636E")
    fig.legend([Line2D([], [], **s) for s in STYLES], labels,
               loc="upper left", bbox_to_anchor=(.06,.921), frameon=False, ncol=2)
    voltage_label = " / ".join(str(v) for v in references)
    fig.text(.085,.023,f"Shading in C–E marks island operation. Dotted references show {voltage_label} V in B–D and the {rating_kw} kW Gen{generator} rating in E.")
    for ext in ("png", "pdf"):
        fig.savefig(args.output / ("d5_island." + ext), dpi=170, facecolor="white")
    pd.DataFrame(rows).to_csv(args.output / "d5_metrics.csv", index=False)
    pd.DataFrame(daily).to_csv(args.output / "five_day_checks.csv", index=False)


if __name__ == "__main__":
    main()
