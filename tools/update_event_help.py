"""Update event-table help on the two idle VIs in this checkout."""
from pathlib import Path
from tempfile import TemporaryDirectory
import re

ROOT = Path(__file__).resolve().parents[1]
LABEL = 'event_table: hour | object_type | object_id | property | value'
HELP = ('Physical events: HH:00. Display events: HH:MM. Active battery feeders use measured SOC: '
        'above 30% green, 20-30% yellow, below 20% red. At 10% only charging is allowed. '
        'Idle and disconnected feeders are dark. Other active feeders are blue. '
        'Fault and capacity are event annotations; repair_complete does not reconnect.')


def update(vi, folder):
    vi._FlagAsMethod('ExportVIStringsUTF8', 'ImportVIStrings', 'GetControlValue',
                     'SetControlValue', 'MakeCurValueDefault', 'SaveInstrument')
    strings = folder / 'strings.xml'
    log = str(folder / 'strings.log')
    vi.ExportVIStringsUTF8(str(strings), False, log, True, True)
    source = strings.read_text(encoding='utf-8-sig')
    pattern = r'(<CONTROL [^>]*type="Table Control" name="event_table[^>]*>\s*<DESC>).*?(</DESC>\s*<TIP>).*?(</TIP>)'
    changed, count = re.subn(pattern, lambda m: m[1]+HELP+m[2]+HELP+m[3], source, flags=re.S)
    if count != 1:
        raise ValueError('Expected one event table')
    rows = [list(row) for row in vi.GetControlValue(LABEL)]
    old = 'Color indicates curtailment; brightness follows simulated power.'
    new = 'Battery feeder colour follows measured SOC.'
    revised = [[cell.replace(old,new) for cell in row] for row in rows]
    if rows == revised and changed == source:
        return
    strings.write_text(changed, encoding='utf-8')
    vi.ImportVIStrings(str(strings), False, log)
    if rows != revised:
        vi.SetControlValue(LABEL, tuple(map(tuple,revised)))
        vi.MakeCurValueDefault()
    vi.SaveInstrument()
    verify = folder / 'verified.xml'
    vi.ExportVIStringsUTF8(str(verify), False, log, True, True)
    assert HELP in verify.read_text(encoding='utf-8-sig')
    assert [list(row) for row in vi.GetControlValue(LABEL)] == revised


def main():
    import win32com.client.dynamic as com
    app = com.Dispatch('LabVIEW.Application')
    app._FlagAsMethod('GetVIReference')
    for name in ('Day_Control_Panel.vi', 'Day_Scenario_Table_Editor.vi'):
        path = ROOT / 'labview' / name
        vi = app.GetVIReference(str(path),'',False,0)
        if Path(vi.Path).resolve() != path or vi.ExecState == 2:
            raise RuntimeError(f'Expected idle checkout copy of {name}')
        with TemporaryDirectory() as temp:
            update(vi, Path(temp))
        print(name, 'verified')


if __name__ == '__main__':
    main()
