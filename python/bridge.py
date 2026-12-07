"""Local batch-scenario TCP bridge. A validation acknowledgement is not a simulation result."""
from __future__ import annotations

import argparse
import json
import socket
import socketserver
import struct
import sys
import threading
import time
import uuid
from pathlib import Path

from scenario import ScenarioError, compile_scenario, load_scenario, strict_json, write_json

ROOT = Path(__file__).resolve().parents[1]
MAX_FRAME = 1024 * 1024


class BackendUnavailable(RuntimeError):
    error_code = "MISSING_PRODUCTS"

    def __init__(self, missing):
        self.missing_products = list(missing)
        super().__init__("Physical model requires uninstalled products: " + ", ".join(self.missing_products))


def receive_exact(sock, length):
    result = bytearray()
    while len(result) < length:
        part = sock.recv(length - len(result))
        if not part:
            raise ConnectionError("connection closed before complete frame")
        result.extend(part)
    return bytes(result)


def receive_frame(sock):
    length, = struct.unpack(">I", receive_exact(sock, 4))
    if not 1 <= length <= MAX_FRAME:
        raise ScenarioError(f"frame length must be 1..{MAX_FRAME}")
    try:
        return strict_json(receive_exact(sock, length).decode("utf-8"))
    except UnicodeError as exc:
        raise ScenarioError("frame must be UTF-8 JSON") from exc


def send_frame(sock, value):
    ascii_only = isinstance(value, dict) and value.get("backend") == "Simulink"
    encoded = json.dumps(value, ensure_ascii=ascii_only, allow_nan=False, separators=(",", ":")).encode("utf-8")
    if not 1 <= len(encoded) <= MAX_FRAME:
        raise ScenarioError("response exceeds frame limit")
    sock.sendall(struct.pack(">I", len(encoded)) + encoded)


class MatlabRunner:
    def __init__(self, matlab_root=None, session=None):
        self.matlab_root, self.session = matlab_root, session
        self.engine = None

    def _ensure_engine(self, progress):
        if self.engine is None:
            if self.matlab_root:
                distribution = Path(self.matlab_root) / "extern/engines/python/dist"
                if not distribution.is_dir():
                    raise RuntimeError(f"MATLAB Engine not found: {distribution}")
                sys.path.insert(0, str(distribution))
            try:
                import matlab.engine
            except (ImportError, RuntimeError, EnvironmentError) as exc:
                raise RuntimeError(f"MATLAB Engine unavailable for Python {sys.version.split()[0]}; "
                                   "select an installed MATLAB 2026 root and a supported 64-bit Python. " + str(exc)) from exc
            if self.session:
                self.engine = matlab.engine.connect_matlab(self.session)
            else:
                from project_config import settings
                pending=matlab.engine.start_matlab(background=True)
                started=last_notice=time.monotonic()
                timeout=settings().get('matlab_startup_timeout_seconds',120)
                while not pending.done():
                    elapsed=time.monotonic()-started
                    if elapsed>timeout:
                        pending.cancel()
                        raise RuntimeError('MATLAB_STARTUP_TIMEOUT: finish MathWorks sign-in/license activation in MATLAB, then retry a new job. No physical simulation has completed.')
                    if time.monotonic()-last_notice>=15:
                        progress('starting',dict(elapsed_seconds=round(elapsed,1),
                            detail='Waiting for MATLAB Engine startup; check MathWorks sign-in/license window if present.'))
                        last_notice=time.monotonic()
                    time.sleep(.5)
                self.engine=pending.result()
            self.engine.addpath(str(ROOT / "matlab/common"), nargout=0)
        release = self.engine.version("-release")
        if release not in ("2026a", "2026b"):
            raise RuntimeError(f"This delivery targets MATLAB R2026a/b; connected release is R{release}")
        progress("matlab_ready", {"matlab_release": release})

    def prepare(self, compiled_file, output_dir, progress):
        self._ensure_engine(progress)
        response = self.engine.prepare_day_scenario(str(compiled_file), str(output_dir), nargout=1)
        return strict_json(str(response))

    def __call__(self, compiled_file, output_dir, progress):
        self._ensure_engine(progress)
        requirements = self.engine.check_day_requirements(False, nargout=1)
        if not requirements["physical_model_available"]:
            missing = requirements["missing"]
            raise BackendUnavailable([missing] if isinstance(missing, str) else missing)
        progress("running", {"matlab_release": self.engine.version("-release")})
        response = self.engine.run_day_scenario(str(compiled_file), str(output_dir), nargout=1)
        return strict_json(str(response))

    def close(self):
        if self.engine is not None and self.session is None:
            self.engine.quit()
        self.engine = None


class ScenarioServer(socketserver.ThreadingTCPServer):
    # SO_REUSEADDR on Windows can bind over an already-running older bridge.
    # Use exclusive binding there so a client never reaches an arbitrary version.
    allow_reuse_address = not hasattr(socket, "SO_EXCLUSIVEADDRUSE")
    daemon_threads = True

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def __init__(self, address, output_root, runner, response_adapter=None):
        if address[0] not in ("127.0.0.1","127.0.0.2","127.0.0.3"):
            raise ValueError("scenario bridge is loopback-only")
        self.output_root = Path(output_root)
        self.runner = runner
        self.response_adapter = response_adapter
        self.run_lock = threading.Lock()
        super().__init__(address, ScenarioHandler)


class ScenarioHandler(socketserver.BaseRequestHandler):
    def send_response(self, value):
        if getattr(self, 'profile_operation', False):
            value = {**value, 'profile_operation': True}
        if getattr(self, 'recovery_operation', False):
            value = {**value, 'recovery_operation': True}
        if self.server.response_adapter is not None:
            value = self.server.response_adapter(value)
        send_frame(self.request, value)

    def handle(self):
        self.request.settimeout(15)
        acquired = False
        job_dir = None
        job_id = None
        try:
            message = receive_frame(self.request)
            if message == {"operation": "ping"}:
                self.send_response({"status": "ready", "terminal": True,
                                    "simulation_executed": False})
                return
            if not isinstance(message, dict) or set(message) != {"operation", "scenario"}:
                raise ScenarioError("request requires exactly operation and scenario")
            operation = message["operation"]
            from multiday_panel import canonical_action
            operation = canonical_action(operation)
            if operation.startswith("md_") or operation in ("gui","workbench"):
                from multiday_panel import panel
                acquired = self.server.run_lock.acquire(blocking=False)
                if not acquired:
                    self.send_response(dict(status="busy", terminal=True, backend="Simulink"))
                    return
                response = panel(operation, message["scenario"], self.server.runner)
                if operation != "md_run":
                    self.send_response(dict(**response, terminal=True, backend="Simulink"))
                    return
                message["scenario"] = response["scene"]
                operation = "run_multiday"
            if operation in ("check_multiday", "run_multiday"):
                from multiday_inputs import freeze, validate
                scene = message["scenario"]
                validate(scene)
                if operation == "check_multiday":
                    self.send_response(dict(status="validated", terminal=True,
                                            backend="Simulink", days=scene["days"]))
                    return
                acquired = acquired or self.server.run_lock.acquire(blocking=False)
                if not acquired:
                    self.send_response(dict(status="busy", terminal=True))
                    return
                job_id = uuid.uuid4().hex
                job_dir = self.server.output_root / job_id
                from integrated_playback import invalidate
                invalidate("Multiday simulation pending")
                from multiday_panel import DRAFT
                (DRAFT.parent/"result.json").unlink(missing_ok=True)
                # Preserve the event hour for both the daily solve and physical switches.
                freeze(scene, job_dir)

                def native_progress(status, details):
                    frame = dict(status=status, job_id=job_id, backend="Simulink",
                                 terminal=status=="completed", **details)
                    write_json(job_dir/"status.json", frame)
                    try:
                        self.send_response(frame)
                    except OSError:
                        pass

                native_progress("frozen", {})
                result = self.server.runner.run_multiday(job_dir, native_progress)
                if result.get("measured_csv"):
                    from native_playback import stage
                    from multiday_panel import DRAFT, _pending_labels
                    write_json(job_dir/"status.json", dict(status="completed",job_id=job_id,**result))
                    try:
                        current = json.loads(DRAFT.read_text(encoding="utf-8")) if DRAFT.exists() else {"scene":scene,"sessions":{}}
                        if _pending_labels(current)[0]:
                            raise ScenarioError("Load pending forecast first")
                        staged = stage(job_dir,result["native_directory"],current["scene"])
                        result.update(txt_status=staged["status"],commands_published=staged["commands_published"])
                    except Exception as exc:
                        invalidate(str(exc))
                        result.update(txt_status=f"TXT unavailable: {exc}", commands_published=False)
                native_progress("completed", result)
                return
            if operation == "load_five_day_events":
                from recovery_events import daily_soc_event_table

                self.recovery_operation = True
                self.send_response(dict(status="five_day_events_loaded", terminal=True,
                                        simulation_executed=False, event_table=daily_soc_event_table()))
                return
            if operation == "stage_five_day":
                from recovery_playback import stage_latest_five_day

                self.recovery_operation = True
                acquired = self.server.run_lock.acquire(blocking=False)
                if not acquired:
                    self.send_response(dict(status="busy", terminal=True, simulation_executed=False))
                    return
                result = stage_latest_five_day(self.server.output_root)
                staged = "integrated_commands_file" in result
                self.send_response(dict(status="five_day_staged" if staged else "five_day_playback_busy",
                                        terminal=True, simulation_executed=False, commands_available=staged, **result))
                return
            if operation in ("run_recovery", "run_expansion", "run_five_days"):
                self.recovery_operation = True
                event_table = None
                if operation == "run_five_days":
                    from recovery_events import compile_event_table

                    request = message["scenario"]
                    event_table = request.get("event_table") if isinstance(request, dict) else None
                    compile_event_table(event_table)
                run_recovery = getattr(self.server.runner, "run_recovery", None)
                if run_recovery is None:
                    raise ScenarioError("The recovery calculation is unavailable on this bridge.")
                acquired = self.server.run_lock.acquire(blocking=False)
                if not acquired:
                    self.send_response(dict(status="busy", terminal=True, simulation_executed=False))
                    return
                recovery_id = uuid.uuid4().hex
                recovery_folder = self.server.output_root / recovery_id

                def recovery_progress(status, details):
                    try:
                        self.send_response(dict(status=status, terminal=False, job_id=recovery_id, **details))
                    except OSError:
                        pass

                result = run_recovery(recovery_folder, recovery_progress, operation=operation, event_table=event_table)
                self.send_response(dict(status="recovery_completed", terminal=True, job_id=recovery_id, **result))
                return
            if operation == "storyline":
                from project_config import ROOT

                rows = strict_json((ROOT / "config/recovery_storyline.json").read_text(encoding="utf-8"))
                self.send_response({
                    "status": "storyline_preview", "terminal": True, "simulation_executed": False,
                    "storyline_rows": rows,
                })
                return
            if operation in ("edit_profile", "load_profile", "default_profile"):
                self.profile_operation = True
                acquired = self.server.run_lock.acquire(blocking=False)
                if not acquired:
                    self.send_response({"status": "busy", "terminal": True, "simulation_executed": False})
                    return
                from forecast_editor import edit, load, use_default
                def editor_progress(status, details=None):
                    self.send_response({"status": status, "terminal": False, **(details or {})})
                actions = {"edit_profile": lambda: edit(self.server.runner, editor_progress),
                           "load_profile": lambda: load(self.server.runner, editor_progress),
                           "default_profile": use_default}
                self.send_response(actions[operation]())
                return
            if operation not in ("validate", "prepare", "run", "results"):
                raise ScenarioError("Unknown operation. Use load_five_day_events and run_five_days, or validate and run.")
            scenario = message["scenario"]
            if isinstance(scenario, dict) and scenario.get('input_format') == 'table_v1':
                from scenario import normalize
                from forecast_editor import selected_digest
                scenario = normalize(scenario)
                digest = selected_digest()
                if digest:
                    scenario['forecast_sha256'] = digest
            compiled = compile_scenario(scenario)
            if compiled['scenario'].get('forecast_sha256'):
                from forecast_editor import snapshot
                forecast = snapshot(compiled['scenario']['forecast_sha256'])
            if operation == "results":
                loader = getattr(self.server.runner, "results", None)
                if loader is None:
                    raise ScenarioError("Saved results are unavailable on this bridge")
                result = loader(compiled, self.server.output_root)
                if (result.get("status") != "results" or result.get("terminal") is not True
                        or result.get("simulation_executed") is not False
                        or result.get("result_from_saved_run") is not True
                        or result.get("scenario_sha256") != compiled["scenario_sha256"]):
                    raise RuntimeError("Saved result identity or provenance is invalid")
                self.send_response(result)
                return
            if operation == "validate":
                self.send_response({"status": "validated", "terminal": True, "simulation_executed": False,
                           "scenario_sha256": compiled["scenario_sha256"],
                           "forecast_sha256": compiled['scenario'].get('forecast_sha256'),
                           "storage_initialization":compiled['storage_initialization']})
                return
            acquired = self.server.run_lock.acquire(blocking=False)
            if not acquired:
                self.send_response({"status": "busy", "terminal": True, "simulation_executed": False})
                return
            job_id = uuid.uuid4().hex
            job_dir = self.server.output_root / job_id
            if compiled['scenario'].get('forecast_sha256'):
                import shutil
                import hashlib
                job_dir.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(forecast, job_dir / 'forecast_input.mat')
                if hashlib.sha256((job_dir / 'forecast_input.mat').read_bytes()).hexdigest() != compiled['scenario']['forecast_sha256']:
                    raise ScenarioError('Selected forecast changed while creating the job.')
            write_json(job_dir / "compiled.json", compiled)
            write_json(job_dir / "scenario.json", compiled["scenario"])

            def progress(status, details=None):
                record = {"job_id": job_id, "status": status, **(details or {})}
                record["terminal"] = status in {"prepared", "completed", "failed", "rejected", "busy"}
                write_json(job_dir / "status.json", record)
                # A client disconnect must not abort an already accepted batch simulation.
                try:
                    self.send_response(record)
                except OSError:
                    pass

            progress("validated", {"simulation_executed": False, "scenario_sha256": compiled["scenario_sha256"]})
            progress("starting")
            runner = self.server.runner.prepare if operation == "prepare" else self.server.runner
            result = runner(job_dir / "compiled.json", job_dir, progress)
            expected = "prepared" if operation == "prepare" else "completed"
            executed = operation == "run"
            if not isinstance(result, dict) or result.get("status") != expected or result.get("simulation_executed") is not executed:
                raise RuntimeError(f"MATLAB did not confirm {expected}: {result!r}")
            if result.get("scenario_sha256") != compiled["scenario_sha256"]:
                raise RuntimeError("MATLAB scenario receipt hash differs from accepted request")
            progress(expected, result)
        except Exception as exc:
            failure = {"status": "rejected" if isinstance(exc, ScenarioError) else "failed",
                       "terminal": True,
                       "job_id": job_id, "error_type": type(exc).__name__, "error": str(exc),
                       "simulation_completed": False}
            if isinstance(exc, BackendUnavailable):
                failure.update(error_code=exc.error_code, missing_products=exc.missing_products)
            if job_dir:
                write_json(job_dir / "status.json", failure)
            try:
                self.send_response(failure)
            except OSError:
                pass
        finally:
            if acquired:
                self.server.run_lock.release()


def submit(scenario, operation="validate", port=54322, timeout=7200, host='127.0.0.1'):
    with socket.create_connection((host, port), timeout=15) as sock:
        sock.settimeout(timeout)
        send_frame(sock, {"operation": operation, "scenario": scenario})
        while True:
            response = receive_frame(sock)
            yield response
            if response.get("terminal") is True:
                return



if __name__ == '__main__':
    raise SystemExit('Use start.cmd or tools/cli.py; bridge.py is the shared transport library.')
