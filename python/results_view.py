"""Populate the native Results panel from the accepted response, including clears.

The panel owns the result indicators. No hardware control is accessed here.
"""
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
TABLE_LABEL='initial_table: object_type | object_id | property | value'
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
        if recovery and recovery['schema'] == 'island_expansion_hourly_v1':
            table = expansion_rows(recovery)
        elif recovery:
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
