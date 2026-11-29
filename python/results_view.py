"""Populate the native Results panel from the accepted response, including clears.

The panel owns the result indicators. No hardware control is accessed here.
"""
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
TABLE_LABEL='initial_table: object_type | object_id | property | value'
EVENT_TABLE_LABEL = 'event_table: hour | object_type | object_id | property | value'
GRAPHS={
    'All node power (kW, signed) 2':'plot_soc_tsv',
    'All node power (kW, signed)':'plot_all_power_tsv',
    'PV1 power (kW)':'plot_pv1_tsv',
    'ResArea1 power (kW)':'plot_load3_tsv',
    'PV2 current magnitude (A)':'plot_pv2_current_tsv',
    'PV2 switch (0=open, 1=closed)':'plot_pv2_switch_tsv',
}

def expansion_rows(report):
    rows = [('D4 hourly model', 'Demand (kW)', 'Served (kW)', 'Supply state')]
    reasons = {None: 'Full supply', 'path_unavailable': 'Isolated',
               'insufficient_supply': 'Capacity limited'}
    for sample in report['samples']:
        if sample['time'] not in ('D4 06:00', 'D4 10:00', 'D4 15:00'):
            continue
        rows.append((sample['time'], '', '', 'Grid tie open'))
        for load in report['load_priority']:
            demand = sample['demand_w'][load]
            served = sample['served_w'][load]
            state = reasons[sample['unserved_reason'][load]] if demand > 1e-6 else 'No demand'
            rows.append((load, f'{demand / 1000:.3f}', f'{served / 1000:.3f}', state))
    return rows


def load_native_event_table(rows):
    import pythoncom
    import win32com.client.dynamic

    pythoncom.CoInitialize()
    try:
        app = win32com.client.dynamic.Dispatch('LabVIEW.Application')
        app._FlagAsMethod('GetVIReference')
        path = ROOT / 'labview/Day_Control_Panel.vi'
        vi = app.GetVIReference(str(path), '', False, 0)
        if Path(vi.Path).resolve() != path:
            raise RuntimeError('A different Day Simulation panel is loaded')
        vi._FlagAsMethod('SetControlValue')
        vi.SetControlValue(EVENT_TABLE_LABEL, tuple(map(tuple, rows)))
    finally:
        pythoncom.CoUninitialize()


def five_day_rows(report):
    rows = [('Five-day model', 'Grid (kW)', 'Unserved (kWh)', 'Operating state')]
    milestones = {
        'D1 00:00': 'Grid connected', 'D1 08:00': 'Storm', 'D1 16:00': 'DESD1 isolated',
        'D2 06:00': 'Regional outage', 'D3 09:00': 'Hospital pickup', 'D4 06:00': 'CommCenter eligible',
        'D4 10:00': 'Area 1 eligible', 'D4 15:00': 'Area 2 eligible', 'D5 07:00': 'Available / tie open',
        'D5 09:00': 'Tie closed', 'D5 12:00': 'PV2 / DESD1 restored', 'D5 23:00': 'Day-end check',
    }
    for sample in report['samples']:
        time = sample['time']
        label = sample.get('event_label', milestones.get(time, ''))
        if label:
            missing = sum(sample['demand_w'][load] - sample['served_w'][load] for load in report['load_priority'])
            rows.append((time, f"{sample['grid_exchange_w'] / 1000:.3f}",
                         f'{missing / 1000:.3f}', label))
    summary = report['restoration_summary']
    rows.extend([
        ('Sustained full service', summary['full_service_restored'] or '--', '', ''),
        ('Grid import resumed', summary['grid_import_resumed'] or '--', '', ''),
        ('Normal operation', summary['normal_operation_resumed'] or '--', '',
         'At day end' if summary['normal_operation_at_end'] else 'Pending at day end'),
        ('Total unserved', '', f"{sum(report['unserved_wh'].values()) / 1000:.3f}", 'Five days'),
    ])
    if report.get('daily_soc'):
        rows.append(('Daily storage SOC', 'Charge (kWh)', 'Discharge (kWh)', 'End SOC by device (%)'))
        for day in report['daily_soc']:
            storage = day['storage']
            charged = sum(entry['charge_kwh'] for entry in storage.values())
            discharged = sum(entry['discharge_kwh'] for entry in storage.values())
            ending = ', '.join(f"{name} {entry['end_soc_percent']:.2f}" for name, entry in sorted(storage.items()))
            rows.append((f"D{day['day']} end", f'{charged:.2f}', f'{discharged:.2f}', ending))
    return rows


def native_results(response):
    """Return presentation status; a missing VI must not alter a simulation result."""
    import subprocess
    try:
        running=subprocess.run(['tasklist','/FI','IMAGENAME eq LabVIEW.exe','/FO','CSV','/NH'],
                               capture_output=True,timeout=5)
        if b'labview.exe' not in running.stdout.lower():
            return dict(native_results_updated=False,native_results_error='LabVIEW is not open')
        import pythoncom,win32com.client.dynamic
    except (OSError,ImportError,subprocess.SubprocessError) as exc:
        return dict(native_results_updated=False,native_results_error=str(exc))
    pythoncom.CoInitialize()
    try:
        app=win32com.client.dynamic.Dispatch('LabVIEW.Application')
        app._FlagAsMethod('GetVIReference')
        vi=app.GetVIReference(str(ROOT/'labview/Results_Viewer.vi'),'',False,0)
        if Path(vi.Path).resolve()!=(ROOT/'labview/Results_Viewer.vi').resolve():
            raise RuntimeError('A different Results Viewer is loaded')
        vi._FlagAsMethod('SetControlValue')
        available=response.get('result_available') is True
        recovery=response.get('recovery') if response.get('status') == 'recovery_completed' else None
        for label,key in GRAPHS.items():
            raw=response.get(key,'') if available or recovery else ''
            rows=tuple(tuple(float(x) for x in line.split('\t')) for line in raw.splitlines())
            vi.SetControlValue(label,rows or ((),))
        summary=response.get('result_day_end',{}) if available else {}
        table=[]
        if recovery and recovery['schema'] == 'five_day_recovery_hourly_v1':
            table = [('Source', 'Python Hourly Estimate', f"Job {response.get('job_id','')[:8]}", 'Ideal Bus (Non-Simulink)'),
                     *five_day_rows(recovery)]
        elif recovery and recovery['schema'] == 'island_expansion_hourly_v1':
            table = [('Source', 'Python Hourly Estimate', f"Job {response.get('job_id','')[:8]}", 'Ideal Bus (Non-Simulink)'),
                     *expansion_rows(recovery)]
        elif recovery:
            table.append(('Source', 'Python Hourly Estimate', f"Job {response.get('job_id','')[:8]}", 'Ideal Bus (Non-Simulink)'))
            table.append(('D2-D3 hourly model', 'Demand (kW)', 'Served (kW)', 'DESD3 SOC (%)'))
            for sample in recovery['samples']:
                if sample['time'] not in ('D2 06:00', 'D3 07:00', 'D3 08:00', 'D3 09:00'):
                    continue
                soc = sample['desd3_soc_end_percent']
                table.append((sample['time'], f"{sample['demand_w']['Hospital'] / 1000:.3f}",
                              f"{sample['served_w']['Hospital'] / 1000:.3f}",
                              '--' if soc is None else f'{soc:.2f}'))
            table.append(('Hospital unserved', f"{recovery['unserved_wh']['Hospital'] / 1000:.3f} kWh",
                          'Grid: 0 kW', 'Tie open'))
        elif response.get('status') == 'storyline_preview':
            table.append(('Five-day preview', 'Planned event', 'Planned state', 'Expected check'))
            table.extend(tuple(row) for row in response['storyline_rows'])
        elif summary:
            table.append(('Day / storage', 'Actual SOC (%)', 'Target SOC (%)', 'Difference (pp)'))
            for row in summary['storage']:
                fmt=lambda v:'--' if v is None else f'{v:.3f}'
                table.append((f"Day {summary['day']} / {row['id']}",fmt(row['final_soc_percent']),
                              fmt(row['target_soc_percent']),fmt(row['deviation_pp'])))
        else:
            table.append(('No completed result','--','--','--'))
        vi.SetControlValue(TABLE_LABEL,tuple(table))
        return dict(native_results_updated=True,native_soc_updated=True)
    except Exception as exc:
        return dict(native_results_updated=False,native_results_error=str(exc))
    finally:
        pythoncom.CoUninitialize()

def show_native_multiday(folder, scope="all"):
    """Draw aligned minute samples and dynamic timeline/SOC summary from a completed native job."""
    import json
    import numpy as np
    import pandas as pd
    from scipy.io import loadmat
    from multiday_panel import set_tables

    folder = Path(folder)
    frozen = folder / "frozen_input"
    run = json.loads((folder/"run.json").read_text(encoding="utf8"))
    if run["error"]:
        raise ValueError(run["error"])
    receipt = json.loads((frozen/"input_receipt.json").read_text(encoding="utf8"))
    days = receipt["days"]
    hours_cfg = json.loads((frozen/"hours.json").read_text(encoding="utf8"))
    scene = json.loads((frozen/"scenario.json").read_text(encoding="utf8"))
    from native_playback import measured_frame
    frame, measured_hash = measured_frame(folder,len(days))
    manifest = (folder if (folder/"verification.json").exists() else Path(run["job"]))/"commands_manifest.json"
    if manifest.exists() and json.loads(manifest.read_text(encoding="utf-8")).get("measured_sha256") != measured_hash:
        raise ValueError("Results and TXT use different measurements")
    minute = np.arange(len(frame))
    if len(frame) != len(days)*1440+1 or not np.allclose(frame.seconds, minute*60, rtol=0, atol=1e-4):
        raise ValueError("Incomplete native minute series")
    cfg = json.loads((folder/"compiled.json").read_text(encoding="utf8"))
    hospital = next(c for c in cfg["components"] if c["id"] == "Hospital")
    pv1_comp = next(c for c in cfg["components"] if c["id"] == "PV1")
    applied_plans = loadmat(folder/"applied_hours.mat")["plans"]
    base = np.concatenate([loadmat(frozen/day["file"])[hospital["forecast_field"]].reshape(-1, 24)[hospital["forecast_row"]-1]
                           for day in days])
    effective = applied_plans[cfg["agent_order"].index(hospital["agent"])]
    eff_pv1 = applied_plans[cfg["agent_order"].index(pv1_comp["agent"])]
    if scope != "all":
        from multiday_inputs import check_scope
        check_scope(scope, len(days))
        d_idx = int(scope[1:]) - 1
        first = d_idx * 1440
        minute = minute[first:first+1441]
        hour_range = range(d_idx * 24, (d_idx + 1) * 24)
        day_indices = [d_idx + 1]
    else:
        hour_range = range(len(hours_cfg))
        day_indices = [d["day"] for d in days]
    hours = np.minimum(minute // 60, len(base) - 1)
    sub = frame.iloc[minute]
    values = lambda col: sub[col].to_numpy().tolist()
    series = {
        "plot_load3_tsv": [(base[hours]/1000).tolist(), (effective[hours]/1000).tolist(),
                           (sub.DayPowerW_Hospital/1000).tolist()],
        "plot_soc_tsv": [values(f"DaySOCPercent_DESD{k}") for k in range(1, 5)],
        "plot_all_power_tsv": [(sub[c]/1000).tolist() for c in sub if c.startswith("DayPowerW_")],
        "plot_pv1_tsv": [(eff_pv1[hours]/1000).tolist(), (sub.DayPowerW_PV1/1000).tolist()],
        "plot_pv2_current_tsv": [sub.DayCurrentA_PV2.abs().tolist()],
        "plot_pv2_switch_tsv": [values("DaySwitch_Hospital")],
    }
    tables = {label: series[key] for label, key in GRAPHS.items()}

    job_id = folder.name.removesuffix("_native")
    summary_rows = [
        ("Source", "Native Simulink", f"Job {job_id[:12]}", f"{'All' if scope=='all' else scope} ({len(sub)} pts)"),
        ("Legend", "Hospital kW: base, applied, actual", "Hospital switch: 0 off, 1 on", "Battery SOC (%)"),
    ]
    for h_i in hour_range:
        h_info = hours_cfg[h_i]
        if h_info.get("event_label") or h_i == hour_range.start:
            sample_idx = min(h_i * 60 + 30, len(frame) - 1)
            s_row = frame.iloc[sample_idx]
            t_str = f"D{h_i // 24 + 1} {h_i % 24:02d}:00"
            hosp_kw = float(s_row["DayPowerW_Hospital"]) / 1000.0
            sw_val = int(round(float(s_row["DaySwitch_Hospital"])))
            lbl = h_info.get("event_label") or "Initial state"
            summary_rows.append((t_str, lbl, f"{hosp_kw:.3f} kW", f"Switch {'ON' if sw_val else 'OFF'}, Grid {float(s_row['GridCurrent']):.2f} A"))

    target_pct = scene.get("terminal_soc_percent")
    summary_rows.append(("End SOC (%)", "Actual", "Target", "Diff (pp)"))
    for d_num in day_indices:
        end_idx = d_num * 1440
        e_row = frame.iloc[end_idx]
        for k in range(1, 5):
            actual_soc = float(e_row[f"DaySOCPercent_DESD{k}"])
            t_txt = "--" if target_pct is None else f"{float(target_pct):.2f}"
            d_txt = "--" if target_pct is None else f"{actual_soc - float(target_pct):+.3f}"
            summary_rows.append((f"D{d_num} DESD{k}", f"{actual_soc:.3f}", t_txt, d_txt))

    tables[TABLE_LABEL] = summary_rows
    set_tables("Results_Viewer.vi", tables)
