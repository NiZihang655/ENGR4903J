"""Stop only this version's verified bridge process (Windows)."""
from pathlib import Path
import json
import os
import signal
import socket
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'python'))
from bridge import send_frame,receive_frame
from scenario import load_scenario
from project_config import settings,version


def main():
    try:sock=socket.create_connection((settings().get('tcp_host','127.0.0.2'),settings()['tcp_port']),timeout=3)
    except OSError:
        print('No bridge is listening.');return
    with sock:
        send_frame(sock,dict(operation='validate',scenario=load_scenario(ROOT/'scenarios/baseline.json')))
        response=receive_frame(sock)
    if response.get('server_root')!=str(ROOT) or response.get('server_version')!=version():
        raise RuntimeError('Refusing to stop a different project/version.')
    pid=response.get('server_pid')
    if type(pid) is not int or pid<=0:raise RuntimeError('Server PID unavailable; stop its terminal manually.')
    query=f"Get-CimInstance Win32_Process -Filter 'ProcessId = {pid}' | Select-Object CommandLine | ConvertTo-Json -Compress"
    value=subprocess.run(['powershell.exe','-NoProfile','-Command',query],capture_output=True,check=True)
    process=json.loads(value.stdout)
    command=process.get('CommandLine','').replace('\\','/').lower()
    if str(ROOT/'python/service.py').replace('\\','/').lower() not in command:
        raise RuntimeError('Process command line does not match this version; refusing to stop.')
    os.kill(pid,signal.SIGTERM)
    print(f'Stopped this version bridge PID {pid}. Accepted tasks are interrupted; stop only after tasks finish.')


if __name__=='__main__':main()
