"""Single entry: reuse this version's bridge and open its native LabVIEW UI."""
from pathlib import Path
import argparse
import json
import socket
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'python'))
from project_config import settings,labview_exe,version
from bridge import send_frame,receive_frame
from scenario import load_scenario


def probe(port):
    try:sock=socket.create_connection((settings().get('tcp_host','127.0.0.2'),port),timeout=1)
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


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--check',action='store_true');args=p.parse_args()
    (ROOT/'logs').mkdir(exist_ok=True)
    (ROOT/'runs').mkdir(exist_ok=True)
    (ROOT/'runtime').mkdir(exist_ok=True)
    if not (ROOT/'runtime/current_commands.txt').exists():
        (ROOT/'runtime/current_commands.txt').write_text('# No completed current task.\n',encoding='utf-8')
    port=settings()['tcp_port']
    if not probe(port):
        with (ROOT/'logs/bridge.log').open('ab') as log:
            process=subprocess.Popen([sys.executable,'-B',str(ROOT/'python/service.py'),'--port',str(port)],
                cwd=ROOT,stdout=log,stderr=log,stdin=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        for _ in range(60):
            if process.poll() is not None:raise RuntimeError('Bridge exited; inspect logs/bridge.log')
            if probe(port):break
            time.sleep(.5)
        else:raise TimeoutError('Bridge did not start; inspect logs/bridge.log')
    print(f'READY v5_integrated 127.0.0.3:{port}')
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
            # Reuse the caller-owned VI reference during the guard check.
            invalidate('New UI session; run or retrieve matching results before playback.',notify=False,vi=refs[0])
            refs[0]._FlagAsMethod('SetControlValue')
            refs[0].SetControlValue(' script Status','No current completed task. Use Day Simulation: validate -> run/results.')
            refs[1].FPWinOpen=False
        refs[0].FPWinOpen=True
        app.BringToFront()


if __name__=='__main__':main()
