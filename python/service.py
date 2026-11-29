"""Production TCP protocol -> latest native model initialization and simulation.

prepare is explicitly parameter-only. run never falls back to the older model.
"""
import argparse
import hashlib
import io
import json
import os
import socket
import sys
import threading
import time
from datetime import datetime,timezone
from pathlib import Path

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
sys.path.insert(0,str(HERE))
from bridge import (BackendUnavailable, MatlabRunner, ScenarioServer, receive_frame, send_frame)
from scenario import compile_scenario, write_json
from day_results import attach_result_payload, load_saved_result, display_response
from project_config import matlab_root, settings, version
from sandbox import export_commands
from integrated_playback import publish, invalidate


def enable_frame_journal(path):
    """Keep the actual local wire messages for native-client acceptance."""
    import bridge
    path.parent.mkdir(parents=True,exist_ok=True)
    lock=threading.Lock()
    original_receive,original_send=bridge.receive_frame,bridge.send_frame
    def record(direction,sock,value):
        entry=dict(timestamp_utc=datetime.now(timezone.utc).isoformat(),direction=direction,
                   peer=list(sock.getpeername()),frame=value)
        with lock:
            with path.open('a',encoding='utf-8') as stream:
                stream.write(json.dumps(entry,ensure_ascii=False,allow_nan=False)+'\n')
    def received(sock):
        value=original_receive(sock)
        record('request',sock,value)
        return value
    def sent(sock,value):
        original_send(sock,value)
        record('response',sock,value)
    bridge.receive_frame,bridge.send_frame=received,sent


class LatestRunner(MatlabRunner):
    @staticmethod
    def results(compiled, output_root):
        return load_project_result(compiled, output_root)

    def _ensure_engine(self,progress):
        super()._ensure_engine(progress)
        self.engine.addpath(str(ROOT/'matlab'),nargout=0)
        source=Path(settings().get('model_source') or ROOT/'simulink')
        self.engine.setenv('ENGR4903_MODEL_SOURCE',str(source),nargout=0)
        self.engine.addpath(str(source),nargout=0)
        self.engine.cd(str(source),nargout=0)

    def run_multiday(self, job, progress):
        from multiday_panel import check_reserve_feasibility
        job = job.resolve()
        scene = json.loads((job / "scenario.json").read_text(encoding="utf-8"))
        check_reserve_feasibility(scene)
        self._ensure_engine(progress)
        output = job.parent / (job.name + "_native")
        progress("running", {"native_directory": str(output)})
        future = self.engine.run_stage03_template(str(job), str(output), nargout=0, background=True)
        started = time.monotonic()
        while not future.done():
            time.sleep(10)
            progress("running", {
                "native_directory": str(output),
                "elapsed_seconds": round(time.monotonic() - started, 1),
            })
        future.result()
        run = json.loads((output/"run.json").read_text(encoding="utf-8"))
        receipt = json.loads((job/"input_receipt.json").read_text(encoding="utf-8"))
        if run["error"] or abs(run["end_seconds"] - receipt["hours"]*3600) > 1e-4:
            raise RuntimeError(run["error"] or "Incomplete native simulation")
        from multiday_panel import DRAFT
        from results_view import show_native_multiday
        write_json(DRAFT.parent/"result.json",dict(job_id=job.name,native_directory=str(output)))
        try:
            show_native_multiday(output)
            view = dict(native_results_updated=True)
        except Exception as exc:
            view = dict(native_results_updated=False,native_results_error=str(exc))
        return dict(**view, simulation_executed=True, native_directory=str(output),
                    measured_csv=str(output/"measured.csv"))

    def run_recovery(self, output_dir, progress, *, operation="run_recovery", event_table=None):
        from forecast_editor import selected_digest, snapshot
        from recovery import five_day_recovery, hospital_island, island_expansion, plot_fields

        calculate = {"run_recovery": hospital_island, "run_expansion": island_expansion,
                     "run_five_days": five_day_recovery}[operation]

        progress("recovery_loading_forecast", {})
        self._ensure_engine(progress)
        digest = selected_digest()
        model_source = Path(settings().get("model_source") or ROOT / "simulink")
        forecast = snapshot(digest) if digest else model_source / "Output" / "forecasted_data_1h.mat"
        data = forecast.read_bytes()
        forecast_digest = hashlib.sha256(data).hexdigest()
        if digest and forecast_digest != digest:
            raise ValueError("The selected forecast changed. Load it again.")
        output_dir.mkdir(parents=True, exist_ok=False)
        frozen_forecast = output_dir / "forecast_input.mat"
        frozen_forecast.write_bytes(data)
        fields = ("Load_profile",) if operation == "run_recovery" else ("Load_profile", "PV_profile", "WT_profile")
        matrices = self.engine.load(str(frozen_forecast), *fields, nargout=1)
        options = {"event_table": event_table} if operation == "run_five_days" else {}
        report = calculate(*(matrices[field] for field in fields), **options)
        plots = plot_fields(report)
        report["forecast_sha256"] = forecast_digest
        report["forecast_source"] = "selected_profile" if digest else "project_baseline"
        report_path = output_dir / "recovery_result.json"
        write_json(report_path, report)
        playback = {}
        if operation == "run_five_days":
            from recovery_playback import stage_five_day_result

            playback = stage_five_day_result(report_path)
            playback.pop("job_id")
            playback["commands_available"] = True
        return dict(simulation_executed=True, physical_simulation_executed=False,
                    recovery=report, recovery_file=str(report_path), **plots, **playback)

    def prepare(self,compiled_file,output_dir,progress):
        self._ensure_engine(progress)
        output=io.StringIO()
        source=Path(settings().get('model_source') or ROOT/'simulink')
        self.engine.load_system(str(source/'simulator_uncertainty.slx'),nargout=0,stdout=output,stderr=output)
        result=json.loads(self.engine.verify_latest_v2_parameters(str(compiled_file),str(output_dir),nargout=1,stdout=output,stderr=output))
        (Path(output_dir)/'matlab_messages.txt').write_text(output.getvalue(),encoding='utf-8')
        assert result['status']=='passed'
        return dict(status='prepared', simulation_executed=False,
                    matlab_release=self.engine.version('-release'),
                    scenario_sha256=result['scenario_sha256'],
                    model=str(source/'simulator_uncertainty.slx'),
                    verification_level='native_model_parameters_and_initialization',
                    timed_events_executed=False, check_count=len(result['checks']),
                    output_dir=str(output_dir))

    def __call__(self,compiled_file,output_dir,progress):
        self._ensure_engine(progress)
        requirements=self.engine.check_day_requirements(False,nargout=1)
        if not requirements['physical_model_available']:
            missing=requirements['missing']
            raise BackendUnavailable([missing] if isinstance(missing,str) else missing)
        progress('running',dict(model_source=str(Path(settings().get('model_source') or ROOT/'simulink')/'simulator_uncertainty.slx'),
                                matlab_release=self.engine.version('-release')))
        output=io.StringIO()
        try:
            future=self.engine.run_latest_v2_day(str(compiled_file),str(output_dir),nargout=1,
                                                 stdout=output,stderr=output,background=True)
            started=time.monotonic()
            while not future.done():
                # A real build/run can exceed the VI's next-frame timeout.
                # Keep the same job alive without claiming simulation success.
                time.sleep(15)
                details=dict(elapsed_seconds=round(time.monotonic()-started,1))
                for name in ('build_progress.json','run_progress.json'):
                    file=Path(output_dir)/name
                    if file.exists():
                        try:
                            details[name.removesuffix('.json')]=json.loads(file.read_text(encoding='utf-8'))
                        except (OSError,ValueError):
                            pass
                progress('running',details)
            response=future.result()
            result = attach_result_payload(json.loads(response), output_dir)
            export = export_commands(Path(output_dir))
            return {**result, 'commands_available': True, 'commands_file': export['commands_file'],
                    'commands_manifest': str(Path(output_dir)/'commands_manifest.json')}
        finally:
            (Path(output_dir)/'matlab_messages.txt').write_text(output.getvalue(),encoding='utf-8')


class SavedResultsRunner:
    """UI development using completed real runs; cannot start a simulation."""
    results = staticmethod(lambda compiled, root: load_project_result(compiled, root))

    def __call__(self, *_):
        raise RuntimeError("This server is saved-results-only; restart without --saved-results-only to run MATLAB")

    prepare = __call__

    def close(self):
        pass


def version_response(value):
    if value.get("backend") == "Simulink":
        return {**value, "server_version": version(), "server_root": str(ROOT), "server_pid": os.getpid()}
    if value.get("recovery_operation"):
        response = dict(value, result_available=False, backend="Python hourly model")
        response.setdefault("commands_available", False)
        if response.get("status") == "five_day_events_loaded":
            from results_view import load_native_event_table
            try:
                load_native_event_table(response["event_table"])
            except Exception as exc:
                response.update(status="failed", error=f"Could not load the native event table: {exc}")
        if response.get("status") == "recovery_completed":
            from results_view import native_results
            response.update(native_results(response))
            # Results are sent to the VI controls locally. The five-day plots
            # can exceed the TCP frame limit when packed as text.
            if response["recovery"]["schema"] == "five_day_recovery_hourly_v1":
                response = {key: value for key, value in response.items() if not key.startswith("plot_")}
        return {**response, "server_version": version(), "server_root": str(ROOT), "server_pid": os.getpid()}
    if value.get('profile_operation'):
        return {**value, 'server_version': version(), 'server_root': str(ROOT), 'server_pid': os.getpid()}
    if value.get('status')=='ready':
        return {**value, 'server_version': version(), 'server_root': str(ROOT), 'server_pid': os.getpid()}
    response=display_response(value)
    if response.get('terminal'):
        from results_view import native_results
        response.update(native_results(response))
    if response.get('status') == 'storyline_preview':
        return {**response, 'server_version': version(), 'server_root': str(ROOT), 'server_pid': os.getpid()}
    if response.get('terminal') and response.get('status') in ('completed','results'):
        response.update(publish(response))
    elif response.get('status') not in ('ready',):
        invalidate(response.get('status'))
    if response.get('terminal') and response.get('status') not in ('completed','results'):
        response.update(commands_available=False,commands_file='')
        write_json(ROOT/'runs/latest_commands.json',dict(available=False,status=response.get('status'),
            reason='Current request did not produce simulation commands; earlier command files are retained in their jobs.'))
    return {**response, 'server_version': version(), 'server_root': str(ROOT), 'server_pid': os.getpid()}


def load_project_result(compiled, root):
    response=load_saved_result(compiled,root)
    export=export_commands(Path(response['output_dir']))
    return {**response,'commands_available':True,'commands_file':export['commands_file']}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--port',type=int,default=54322)
    parser.add_argument('--host',default=settings().get('tcp_host','127.0.0.2'))
    parser.add_argument('--saved-results-only',action='store_true',
                        help='Return completed real result files; refuse new MATLAB runs')
    args=parser.parse_args()
    enable_frame_journal(ROOT/'logs/frames.jsonl')
    runner=SavedResultsRunner() if args.saved_results_only else LatestRunner(matlab_root())
    try:
        with ScenarioServer((args.host,args.port),ROOT/'runs',runner,
                            response_adapter=version_response) as server:
            mode='SAVED REAL RESULTS ONLY' if args.saved_results_only else 'MATLAB RUN + RESULT RETURN'
            print(f'READY v5 integrated scenario bridge {args.host}:{args.port} [{mode}]',flush=True)
            server.serve_forever()
    finally:
        runner.close()


if __name__=='__main__':
    main()
