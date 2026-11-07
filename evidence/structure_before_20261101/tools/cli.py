"""Week03 command line. All outputs remain under this version."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'python'))
from scenario import load_scenario
from bridge import submit
from project_config import matlab_root,labview_exe,settings
from sandbox import export_commands,read_commands


def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest='action',required=True)
    sub.add_parser('doctor');sub.add_parser('verify-source')
    req=sub.add_parser('submit');req.add_argument('scenario',type=Path);req.add_argument('--operation',choices=['validate','prepare','run','results'],default='validate');req.add_argument('--port',type=int)
    exp=sub.add_parser('export');exp.add_argument('job',type=Path);exp.add_argument('--demo-ms',type=int);exp.add_argument('--step-seconds',type=int,default=3600)
    args=p.parse_args()
    if args.action=='doctor':
        state=dict(python=sys.executable,python_version=sys.version,project=str(ROOT))
        for name,func in [('matlab_root',matlab_root),('labview_exe',labview_exe)]:
            try:state[name]=str(func())
            except Exception as exc:state[name]=dict(error=str(exc))
        print(json.dumps(state,ensure_ascii=False,indent=2));return
    if args.action=='verify-source':
        manifest=json.loads((ROOT/'docs/source_manifest.json').read_text(encoding='utf-8'))
        differences=[]
        for row in manifest['files']:
            path=Path(row['source'])
            if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=row['source_sha256']:differences.append(str(path))
        report=dict(source_count=len(manifest['files']),unchanged=not differences,differences=differences)
        (ROOT/'logs/source_preservation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps(report,ensure_ascii=False));return
    if args.action=='export':
        print(json.dumps(export_commands(args.job,demo_ms=args.demo_ms,step_seconds=args.step_seconds),ensure_ascii=False,indent=2));return
    last=None
    for value in submit(load_scenario(args.scenario),args.operation,args.port or settings()['tcp_port'],host=settings().get('tcp_host','127.0.0.2')):
        last=value
        summary={k:v for k,v in value.items() if not k.startswith(('plot_','result_')) and k!='checks'}
        print(json.dumps(summary,ensure_ascii=False),flush=True)
        if value.get('terminal'):
            (ROOT/'logs/last_cli_response.json').write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')
    if last and last['status'] in ('failed','rejected','busy'):raise SystemExit(1)


if __name__=='__main__':main()
