import json
import socket
import struct
import tempfile
import threading
import unittest
from pathlib import Path

from bridge import ScenarioServer, receive_frame, send_frame, submit
from scenario import load_scenario


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1]/'runs')
        self.calls = []
        self.fail = False
        self.block = False
        self.entered, self.release = threading.Event(), threading.Event()
        def test_runner(path, output, progress):
            self.calls.append(json.loads(path.read_text(encoding="utf-8")))
            self.entered.set()
            if self.block:
                self.release.wait(4)
            if self.fail:
                raise RuntimeError("injected MATLAB startup failure")
            progress("running", {"test_double": True})
            return {"status": "completed", "simulation_executed": True, "test_double": True,
                    "scenario_sha256": self.calls[-1]["scenario_sha256"]}
        def prepare_runner(path, output, progress):
            self.calls.append(json.loads(path.read_text(encoding="utf-8")))
            return {"status": "prepared", "simulation_executed": False, "test_double": True,
                    "scenario_sha256": self.calls[-1]["scenario_sha256"]}
        test_runner.prepare = prepare_runner
        self.server = ScenarioServer(("127.0.0.1", 0), self.temp.name, test_runner)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.scenario = load_scenario(Path(__file__).resolve().parents[1] / "scenarios/demo_day.json")

    def tearDown(self):
        self.release.set()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.temp.cleanup()

    def test_validation_does_not_start_matlab(self):
        result = list(submit(self.scenario, port=self.port))
        self.assertEqual(result[0]["status"], "validated")
        self.assertTrue(result[0]["terminal"])
        self.assertFalse(result[0]["simulation_executed"])
        self.assertEqual(self.calls, [])

    def test_storyline_preview_does_not_create_jobs_or_change_playback(self):
        from unittest.mock import patch
        from service import version_response

        # Preview is available while the operator is editing an incomplete table.
        response, = submit({}, "storyline", self.port)
        self.assertEqual(response["status"], "storyline_preview")
        self.assertFalse(response["simulation_executed"])
        from recovery_events import daily_soc_event_table
        event_times = [row[0] for row in daily_soc_event_table() if row[1] == "note"]
        self.assertEqual(
            [row[0].split("-")[0] for row in response["storyline_rows"]],
            event_times,
        )
        with (
            patch("results_view.native_results", return_value={"native_results_updated": True}),
            patch("service.invalidate") as invalidate,
            patch("service.publish") as publish,
        ):
            adapted = version_response(response)
        self.assertFalse(adapted["result_available"])
        invalidate.assert_not_called()
        publish.assert_not_called()
        self.assertEqual(self.calls, [])
        self.assertEqual(list(Path(self.temp.name).iterdir()), [])

    def test_health_check_does_not_create_jobs_or_change_current_commands(self):
        from unittest.mock import patch
        from service import version_response
        root=Path(self.temp.name)
        (root/'runs').mkdir()
        pointer=root/'runs/latest_commands.json'
        pointer.write_text('{"available":true,"job_id":"retained"}',encoding='utf-8')
        original=pointer.read_bytes()
        with socket.create_connection(('127.0.0.1',self.port)) as sock:
            send_frame(sock,{'operation':'ping'})
            response=receive_frame(sock)
        self.assertEqual(response['status'],'ready')
        self.assertEqual(self.calls,[])
        with patch('service.ROOT',root):
            adapted=version_response(response)
        self.assertEqual(adapted['status'],'ready')
        self.assertEqual(pointer.read_bytes(),original)
        self.assertEqual(sorted(p.name for p in root.iterdir()),['runs'])

    def test_second_bridge_cannot_shadow_running_listener(self):
        with self.assertRaises(OSError):
            with ScenarioServer(("127.0.0.1", self.port), self.temp.name, self.server.runner):
                pass

    def test_fragmented_request_is_reassembled(self):
        data = json.dumps({"operation": "validate", "scenario": self.scenario}).encode()
        frame = struct.pack(">I", len(data)) + data
        with socket.create_connection(("127.0.0.1", self.port)) as sock:
            for i in range(0, len(frame), 7):
                sock.sendall(frame[i:i+7])
            self.assertEqual(receive_frame(sock)["status"], "validated")

    def test_prepare_is_distinct_from_simulation(self):
        result = list(submit(self.scenario, "prepare", self.port))
        self.assertEqual(result[-1]["status"], "prepared")
        self.assertFalse(result[-1]["simulation_executed"])
        self.assertEqual([r["terminal"] for r in result], [False, False, True])

    def test_run_has_ordered_status_and_unique_jobs(self):
        one = list(submit(self.scenario, "run", self.port))
        two = list(submit(self.scenario, "run", self.port))
        self.assertEqual([r["status"] for r in one], ["validated", "starting", "running", "completed"])
        self.assertEqual([r["terminal"] for r in one], [False, False, False, True])
        self.assertNotEqual(one[-1]["job_id"], two[-1]["job_id"])
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(self.calls[0], self.calls[1])

    def test_native_run_freezes_selected_forecast(self):
        from hashlib import sha256
        from unittest.mock import patch
        data = b'example forecast'
        digest = sha256(data).hexdigest()
        source = Path(self.temp.name) / 'selected.mat'
        source.write_bytes(data)
        native = dict(schema_version=1, scenario_id='profile_test', horizon_hours=24,
                      input_format='table_v1', initial_table=[], event_table=[])
        with patch('forecast_editor.selected_digest', return_value=digest), \
             patch('forecast_editor.snapshot', return_value=source):
            result = list(submit(native, 'run', self.port))[-1]
        self.assertEqual(result['status'], 'completed')
        folder = Path(self.temp.name) / result['job_id']
        self.assertEqual((folder / 'forecast_input.mat').read_bytes(), data)
        self.assertEqual(self.calls[-1]['scenario']['forecast_sha256'], digest)

    def test_changed_forecast_is_not_used_for_job(self):
        from unittest.mock import patch
        source = Path(self.temp.name) / 'selected.mat'
        source.write_bytes(b'changed forecast')
        native = dict(schema_version=1, scenario_id='profile_test', horizon_hours=24,
                      input_format='table_v1', initial_table=[], event_table=[])
        with patch('forecast_editor.selected_digest', return_value='a' * 64), \
             patch('forecast_editor.snapshot', return_value=source):
            result = list(submit(native, 'run', self.port))[-1]
        self.assertEqual(result['status'], 'rejected')
        self.assertEqual(self.calls, [])

    def test_matlab_failure_never_becomes_success(self):
        self.fail = True
        result = list(submit(self.scenario, "run", self.port))
        self.assertEqual(result[-1]["status"], "failed")
        self.assertTrue(result[-1]["terminal"])
        persisted = json.loads((Path(self.temp.name) / result[-1]["job_id"] / "status.json").read_text())
        self.assertFalse(persisted["simulation_completed"])

    def test_invalid_scenario_is_rejected_before_dispatch(self):
        self.scenario["events"][0]["object_id"] = "UNKNOWN"
        result = list(submit(self.scenario, "run", self.port))
        self.assertEqual(result[-1]["status"], "rejected")
        self.assertTrue(result[-1]["terminal"])
        self.assertEqual(self.calls, [])

    def test_concurrent_run_is_busy_not_duplicated(self):
        self.block = True
        first = []
        worker = threading.Thread(target=lambda: first.extend(submit(self.scenario, "run", self.port)))
        worker.start()
        self.assertTrue(self.entered.wait(3))
        second = list(submit(self.scenario, "run", self.port))
        self.assertEqual(second[-1]["status"], "busy")
        self.assertTrue(second[-1]["terminal"])
        self.release.set()
        worker.join(4)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(first[-1]["status"], "completed")

    def test_bad_frame_size_rejected(self):
        with socket.create_connection(("127.0.0.1", self.port)) as sock:
            sock.sendall(struct.pack(">I", 1048577))
            self.assertEqual(receive_frame(sock)["status"], "rejected")

    def test_invalid_utf8_rejected(self):
        with socket.create_connection(("127.0.0.1", self.port)) as sock:
            sock.sendall(struct.pack(">I", 1) + b"\xff")
            self.assertEqual(receive_frame(sock)["status"], "rejected")
        self.assertEqual(self.calls, [])

    def test_receipt_identity_mismatch_is_failure(self):
        self.server.runner = lambda *_: {"status": "completed", "simulation_executed": True,
                                        "scenario_sha256": "wrong"}
        result = list(submit(self.scenario, "run", self.port))
        self.assertEqual(result[-1]["status"], "failed")

    def test_no_completed_status_without_simulation_confirmation(self):
        self.server.runner = lambda *_: {"status": "completed", "simulation_executed": False}
        result = list(submit(self.scenario, "run", self.port))
        self.assertEqual(result[-1]["status"], "failed")


if __name__ == "__main__":
    unittest.main()
