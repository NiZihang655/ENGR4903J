"""Single entry: reuse this version's bridge and open its native LabVIEW UI."""
from pathlib import Path
import argparse
import json
import re
import socket
import subprocess
import sys
import tempfile
import time
from xml.sax.saxutils import escape

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'python'))
from project_config import BUNDLED_EVENT_INPUT, BUNDLED_EVENT_JOB, settings, labview_exe, matlab_root, version
from bridge import send_frame,receive_frame
from scenario import load_scenario

NATIVE_ENDPOINT = ("127.0.0.3", 18022)


def checked_endpoint():
    config = settings()
    endpoint = (config.get('tcp_host', '127.0.0.3'), config['tcp_port'])
    if endpoint != NATIVE_ENDPOINT:
        raise ValueError(
            f"Day_Control_Panel.vi uses {NATIVE_ENDPOINT[0]}:{NATIVE_ENDPOINT[1]}, "
            f"but configuration specifies {endpoint[0]}:{endpoint[1]}. "
            "Set tcp_host and tcp_port to the native endpoint in config/environment.local.json."
        )
    return endpoint


def bind_current_commands(vi, allow_update=True):
    """Check the playback binding and update it only while the controller is idle."""
    commands = (ROOT/'runtime/current_commands.txt').resolve()
    if not commands.drive or str(commands).startswith('\\\\'):
        raise ValueError("The native playback path requires a local drive; move the project to a local drive.")
    components = (commands.drive.rstrip(':'), *commands.parts[1:])
    xml_path = escape('<SEP>'.join(components)).replace('&lt;SEP&gt;', '<SEP>')
    expected = f'<PATH type="absolute">{xml_path}</PATH>'
    vi._FlagAsMethod('ExportVIStringsUTF8', 'ImportVIStrings', 'SaveInstrument')
    with tempfile.TemporaryDirectory(prefix='controller_binding_', dir=ROOT/'runtime') as temp:
        folder = Path(temp)
        before, patched, after = (folder/'before.xml', folder/'patched.xml', folder/'after.xml')
        vi.ExportVIStringsUTF8(str(before), False, str(folder/'export.log'), True, True)
        source = before.read_text(encoding='utf-8-sig')
        count = 0

        def bind(match):
            nonlocal count
            block, changed = re.subn(r'<PATH type="absolute">.*?</PATH>',
                                     lambda _: expected, match.group(0), flags=re.S)
            count += changed
            return block

        target = r'<CONTROL\b[^>]*type="Path Constant" name="file \(use dialog\)"[^>]*>.*?</CONTROL>'
        updated = re.sub(target, bind, source, flags=re.S)
        if count != 2:
            raise RuntimeError(f"Controller playback path has {count} entries, expected 2; check the VI before launching.")
        if source != updated:
            if not allow_update:
                raise RuntimeError("The running controller points to a different playback file. Stop it normally and restart.")
            patched.write_text(updated, encoding='utf-8')
            vi.ImportVIStrings(str(patched), False, str(folder/'import.log'))
            vi.ExportVIStringsUTF8(str(after), False, str(folder/'verify.log'), True, True)
            if after.read_text(encoding='utf-8-sig').count(expected) != 2:
                raise RuntimeError("Controller playback path could not be verified; the VI was not saved.")
            vi.SaveInstrument()
    return commands


def probe(port):
    try:sock=socket.create_connection((checked_endpoint()[0],port),timeout=1)
    except OSError:return False
    with sock:
        sock.settimeout(3)
        send_frame(sock,dict(operation='ping'))
        response=receive_frame(sock)
    if response.get('server_version')!=version() or response.get('server_root')!=str(ROOT):
        raise RuntimeError(f'Port {port} belongs to another project/version; close it or update config and VI port together.')
    if response.get('status')!='ready':
        raise RuntimeError('This bridge predates the read-only startup check. Finish active jobs, then restart this version bridge.')
    return True


def guide_day_panel(vi):
    """Change only the visible stage-04 label, and only save an idle panel."""
    reopen='Workbench opens with start.cmd. Type gui and click Submit to reopen.'
    if vi.ExecState != 1:
        vi._FlagAsMethod('SetControlValue')
        vi.SetControlValue('status',reopen)
        return
    vi._FlagAsMethod('ExportVIStringsUTF8','ImportVIStrings','SaveInstrument')
    with tempfile.TemporaryDirectory(dir=ROOT/'runtime') as tmp:
        path=Path(tmp)/'panel.xml'
        log=str(Path(tmp)/'strings.log')
        vi.ExportVIStringsUTF8(str(path),False,log,True,True)
        source=path.read_text(encoding='utf-8-sig')
        guide=reopen+'<LF>Single-day actions: validate, prepare, run, results'
        updated=re.sub(r'<STEXT>(?:SIMULINK \| md_template|多日 Simulink：)[^<]*(?:<LF>[^<]*)*</STEXT>',
                          '<STEXT>'+guide+'</STEXT>',source,count=1)
        updated=updated.replace('<STEXT>Event table | HH:MM or D1 HH:MM</STEXT>', '<STEXT>Events (HH:MM or D1 HH:MM)</STEXT>')
        if updated != source:
            path.write_text(updated,encoding='utf-8')
            vi.ImportVIStrings(str(path),False,log)
            path=Path(tmp)/'readback.xml'
            vi.ExportVIStringsUTF8(str(path),False,log,True,True)
            if not all(line in path.read_text(encoding='utf-8-sig') for line in guide.split('<LF>')):
                raise RuntimeError('Day panel guide failed LabVIEW readback.')
            vi.SaveInstrument()


def install_saved_demo():
    """Install missing bundled jobs without replacing local run records."""
    runs = ROOT / 'runs'
    names = ('6a515f98082d4201861430d7f8a2b118', 'stage03_regulated_03')
    install_demo_archive(ROOT / 'demo/five_day_native.zip', runs, names)
    job = '91a78d425c1f4acf9a9f818246c2b907'
    install_demo_archive(ROOT / 'demo/native_hourly_recovery/results.zip', runs,
                         (job, job + '_native'), portable_job=job)
    install_event_demo()


def install_event_demo():
    runs = ROOT / 'runs'
    install_demo_archive(ROOT / 'demo/five_day_event_dispatch/native_results.zip', runs,
                         (BUNDLED_EVENT_INPUT, BUNDLED_EVENT_JOB))
    return runs / BUNDLED_EVENT_JOB


def install_demo_archive(archive_path, runs, names, portable_job=None):
    from zipfile import ZipFile
    runs.mkdir(parents=True, exist_ok=True)
    missing = [name for name in names if not (runs / name).exists()]
    if not missing:
        return
    with tempfile.TemporaryDirectory(dir=runs) as work, ZipFile(archive_path) as archive:
        staging = Path(work)
        for item in archive.infolist():
            relative = Path(item.filename)
            if relative.parts[0] not in missing:
                continue
            target = (staging / relative).resolve()
            target.relative_to(staging / relative.parts[0])
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(archive.read(item))
        if portable_job:
            job = runs / portable_job
            native = runs / (portable_job + '_native')
            paths = {
                native.name + '/run.json': dict(job=str(job)),
                job.name + '/status.json': dict(native_directory=str(native), measured_csv=str(native/'measured.csv')),
                job.name + '/commands_manifest.json': dict(commands_file=str(job/'commands.txt'), measured_csv=str(native/'measured.csv')),
            }
            for name, values in paths.items():
                target = staging / name
                if target.is_file():
                    record = json.loads(target.read_text(encoding='utf-8'))
                    record.update(values)
                    target.write_text(json.dumps(record, indent=2), encoding='utf-8')
        for name in missing:
            try:
                (staging / name).rename(runs / name)
            except FileExistsError:
                pass  # Another launcher installed the same job.


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--check',action='store_true');args=p.parse_args()
    host, port = checked_endpoint()
    print(f'Project: {ROOT}', flush=True)
    print(f'Native UI / bridge: {host}:{port}', flush=True)
    print(f'Playback file: {ROOT / "runtime/current_commands.txt"}', flush=True)
    print('Mode: local simulation; hardware playback is controlled in the VI.', flush=True)
    if not args.check:
        labview_exe()
        try:
            import win32com.client.dynamic
        except ImportError as exc:
            raise RuntimeError('pywin32 is required. Install requirements.txt using Python 3.11.') from exc
    matlab_root()
    (ROOT/'logs').mkdir(exist_ok=True)
    (ROOT/'runs').mkdir(exist_ok=True)
    if not args.check:
        install_saved_demo()
    (ROOT/'runtime').mkdir(exist_ok=True)
    if not (ROOT/'runtime/current_commands.txt').exists():
        (ROOT/'runtime/current_commands.txt').write_text('# No completed current task.\n',encoding='utf-8')
    if not probe(port):
        with (ROOT/'logs/bridge.log').open('ab') as log:
            process=subprocess.Popen([sys.executable,'-B',str(ROOT/'python/service.py'),'--port',str(port)],
                cwd=ROOT,stdout=log,stderr=log,stdin=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        for _ in range(60):
            if process.poll() is not None:raise RuntimeError('Bridge exited; inspect logs/bridge.log')
            if probe(port):break
            time.sleep(.5)
        else:raise TimeoutError('Bridge did not start; inspect logs/bridge.log')
    print(f'READY {version()} {host}:{port}')
    if not args.check:
        labview_exe()
        import win32com.client.dynamic
        app=win32com.client.dynamic.Dispatch('LabVIEW.Application')
        app._FlagAsMethod('GetVIReference','BringToFront')
        refs=[]
        for name in ('Controller.vi','Day_Control_Panel.vi'):
            expected=ROOT/'labview'/name
            vi=app.GetVIReference(str(expected),'',False,0)
            if Path(vi.Path).resolve()!=expected.resolve():
                raise RuntimeError('LabVIEW has another SOC extension loaded; close that saved project first: '+vi.Path)
            refs.append(vi)
        if refs[0].ExecState==1 and refs[1].ExecState==1:
            from integrated_playback import invalidate
            commands = bind_current_commands(refs[0])
            print(f'Verified native playback binding: {commands}', flush=True)
            cleared = invalidate('New UI session; run or retrieve matching results before playback.',
                                 notify=False, vi=refs[0])
            if cleared is False:
                raise RuntimeError('Playback state is unknown. Close the controller normally and retry.')
            refs[0]._FlagAsMethod('SetControlValue')
            refs[0].SetControlValue(' script Status','No current completed task. Use Day Simulation: validate -> run/results.')
            refs[1].FPWinOpen=False
        else:
            try:
                commands = bind_current_commands(refs[0], allow_update=False)
                print(f'Running controller playback binding: {commands}', flush=True)
            except Exception as exc:
                if '0x431' not in str(exc):
                    raise
                print('Controller is running; LabVIEW permits binding inspection only in edit mode. '
                      'Opening the simulation workbench. Playback binding has not been rechecked.',flush=True)
        if not refs[0].FPWinOpen:
            refs[0].FPWinOpen=True
        guide_day_panel(refs[1])
        app.BringToFront()
        subprocess.Popen([sys.executable, '-B', str(ROOT/'python/multiday_gui.py')],
                         cwd=ROOT, creationflags=subprocess.CREATE_NO_WINDOW)
        print('Click the Run arrow in Controller.vi. Keep playback off until the correct task is published.', flush=True)


if __name__=='__main__':
    try:
        main()
    except Exception as exc:
        print(f'\nStartup failed: {exc}', file=sys.stderr)
        print(f'Check {ROOT / "logs/bridge.log"} for service errors.', file=sys.stderr)
        raise SystemExit(1) from exc
