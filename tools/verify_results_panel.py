"""Read-only acceptance of the current Controller result panel; never starts playback."""
from pathlib import Path
import argparse,json,re,sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'python'))
from results_view import GRAPHS,TABLE_LABEL


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=ROOT/'evidence/native_results_current.json')
    args=parser.parse_args()
    import pywintypes
    import win32com.client.dynamic as d
    app=d.Dispatch('LabVIEW.Application');app._FlagAsMethod('GetVIReference')
    panels=[]
    for name in ('Day_Control_Panel.vi','Results_Viewer.vi'):
        path=ROOT/'labview'/name
        panel=app.GetVIReference(str(path),'',False,0)
        assert Path(panel.Path).resolve()==path.resolve(),'Different VI is loaded'
        panel._FlagAsMethod('GetControlValue')
        panels.append(panel)
    day,results=panels
    for label in [TABLE_LABEL,*GRAPHS]:
        try:day.GetControlValue(label)
        except pywintypes.com_error:continue
        raise AssertionError('Result/initial control remains on Day Simulation: '+label)
    events=day.GetControlValue('event_table: hour | object_type | object_id | property | value')
    assert all(re.fullmatch(r'(?:[01][0-9]|2[0-3]):[0-5][0-9]',row[0]) for row in events)
    response=json.loads(day.GetControlValue('response JSON (UTF-8 bytes)'))
    assert response.get('status') in ('completed','results')
    assert response.get('server_root')==str(ROOT)
    graphs=[]
    for label,key in GRAPHS.items():
        actual=[list(row) for row in results.GetControlValue(label)]
        expected=[[float(x) for x in row.split('\t')] for row in response[key].splitlines()]
        assert actual==expected,label
        assert expected and all(len(row)==1441 for row in expected),label
        graphs.append(dict(name=label,series=len(expected),samples=1441))
    assert response.get('result_day_end_available')
    summary=response['result_day_end']
    fmt=lambda value:'--' if value is None else f'{value:.3f}'
    expected_table=[['Day / storage','Actual SOC (%)','Target SOC (%)','Difference (pp)']]+[
        [f"Day {summary['day']} / {row['id']}",fmt(row['final_soc_percent']),
         fmt(row['target_soc_percent']),fmt(row['deviation_pp'])]
        for row in summary['storage']]
    assert [list(row) for row in results.GetControlValue(TABLE_LABEL)]==expected_table
    assert response.get('native_results_updated'),response.get('native_results_error')
    report=dict(job_id=response['job_id'],day_has_no_initial_or_graphs=True,
                event_time_format='HH:MM',event_rows=len(events),graphs=graphs,day_end=summary)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report,indent=2))


if __name__=='__main__':main()
