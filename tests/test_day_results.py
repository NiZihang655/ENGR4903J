"""Result-format/transport tests use fixtures, not physical-simulation evidence."""
import csv
import json
import socket
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'python'))
from bridge import ScenarioServer, receive_frame, send_frame, submit
from day_results import (build_result_payload, load_saved_result, attach_result_payload,
                         display_response, PLOT_FIELDS, ALL_POWER_NODES, EXTRA_POWER_NODES)
from scenario import compile_scenario, load_scenario, write_json


class ResultTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1]/'runs')
        self.root = Path(self.temp.name)
        self.folder = self.root / ('a' * 32)
        self.compiled = compile_scenario(load_scenario(Path(__file__).resolve().parents[1] / 'scenarios/demo_day.json'))
        self.sha = self.compiled['scenario_sha256']
        # Explicitly synthetic SOC receipt: protocol fixture, not model evidence.
        fixture_soc=self.compiled['storage_initialization']
        write_json(self.folder/'initial_soc_verification.json',dict(
            scenario_sha256=self.compiled['scenario_sha256'],requested=fixture_soc,
            actual_model_receipt=dict(actual_E_init_Wh=fixture_soc['E_init_Wh']),
            measured_start_percent=fixture_soc['soc_percent'],measured_end_percent=fixture_soc['soc_percent'],synthetic_fixture=True))
        write_json(self.folder / 'compiled.json', self.compiled)
        self.result = dict(status='completed', mapping_profile='report16_v1', simulation_executed=True, timed_events_executed=True,
                           scenario_sha256=self.sha, effective_day_seconds=86400,
                           ready_start_sim_seconds=120000, checks=[dict(name='fixture', passed=True)])
        write_json(self.folder / 'run_result.json', self.result)
        self.names = ('DayTargetPower_PV1', 'DayPowerW_PV1', 'DayTargetPower_ResArea1',
                      'DayPowerW_ResArea1', 'DayCurrentA_PV2', 'DaySwitch_PV2')
        for i, name in enumerate(self.names):
            with (self.folder / f'{name}.csv').open('w', newline='') as stream:
                csv.writer(stream).writerows((120000 + t * 60, t * 60,
                                             (1 if i == 5 else -1000.25 if i == 1 else t + i))
                                            for t in range(1441))

    def tearDown(self):
        self.temp.cleanup()

    def test_preserves_raw_times_sign_units_and_graph_orientation(self):
        value = build_result_payload(self.folder, self.sha)
        self.assertEqual(value['result_time_seconds'], list(range(0, 86401, 60)))
        self.assertEqual(value['result_raw_sim_time_seconds'][0], 120000)
        self.assertEqual(value['result_pv1_measured_signed_w'][900], -1000.25)
        plots = [[float(x) for x in line.split('\t')] for line in value['plot_pv1_tsv'].splitlines()]
        self.assertEqual([len(x) for x in plots], [1441, 1441])
        self.assertEqual(plots[1][900], 1.00025)

    def test_wrong_scenario_cannot_return_old_curves(self):
        with self.assertRaisesRegex(ValueError, 'scenario'):
            build_result_payload(self.folder, 'b' * 64)
        changed = json.loads(json.dumps(self.compiled))
        changed['scenario_sha256'] = 'b' * 64
        with self.assertRaisesRegex(ValueError, 'No completed'):
            load_saved_result(changed, self.root)

    def test_soc_curves_are_actual_aligned_percentages_and_clear_on_failure(self):
        for i in range(1,5):
            with (self.folder/f'DaySOCPercent_DESD{i}.csv').open('w',newline='') as stream:
                csv.writer(stream).writerows((120000+t*60,t*60,50-i*t/1440) for t in range(1441))
        value=build_result_payload(self.folder,self.sha)
        rows=[[float(x) for x in line.split('\t')] for line in value['plot_soc_tsv'].splitlines()]
        self.assertEqual([len(row) for row in rows],[1441]*4)
        self.assertEqual([row[-1] for row in rows],[49,48,47,46])
        cleared=display_response(dict(status='failed',terminal=True,**value))
        self.assertFalse(cleared['result_soc_available'])
        self.assertEqual(cleared['plot_soc_tsv'],'')
        (self.folder/'DaySOCPercent_DESD2.csv').unlink()
        with self.assertRaises(FileNotFoundError):build_result_payload(self.folder,self.sha)

    def test_partial_or_failed_simulation_is_refused(self):
        for updates in (dict(simulation_executed=False), dict(timed_events_executed=False),
                        dict(status='failed'), dict(effective_day_seconds=72000),
                        dict(checks=[dict(passed=False)])):
            with self.subTest(updates=updates):
                write_json(self.folder / 'run_result.json', {**self.result, **updates})
                with self.assertRaises(ValueError):
                    build_result_payload(self.folder, self.sha)

    def test_missing_duplicate_nonfinite_or_misaligned_samples_are_refused(self):
        file = self.folder / (self.names[0] + '.csv')
        original = file.read_text()
        lines = original.splitlines()
        for data in ('\n'.join(lines[:-1]), original + lines[0] + '\n',
                     original.replace('120000,0,0', '120000,0,nan'),
                     original.replace('120060,60,1', '120060,61,1')):
            with self.subTest(data=data[:50]):
                file.write_text(data)
                with self.assertRaises(ValueError):
                    build_result_payload(self.folder, self.sha)

    def test_saved_results_are_explicitly_distinct_from_fresh_simulation(self):
        value = load_saved_result(self.compiled, self.root)
        self.assertEqual(value['status'], 'results')
        self.assertFalse(value['simulation_executed'])
        self.assertTrue(value['simulation_completed'])
        self.assertTrue(value['result_from_saved_run'])
        self.assertEqual(value['result_source_job_id'], self.folder.name)
        fresh = attach_result_payload(self.result, self.folder)
        self.assertTrue(fresh['simulation_executed'])
        self.assertFalse(fresh['result_from_saved_run'])
        self.assertTrue((self.folder / 'labview_result.json').is_file())

    def test_real_tcp_returns_arrays_without_calling_matlab(self):
        class Runner:
            results = staticmethod(load_saved_result)
            def __call__(self, *_):
                raise AssertionError('Results retrieval must not call MATLAB')
        with ScenarioServer(('127.0.0.1', 0), self.root, Runner()) as server:
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                frames = list(submit(self.compiled['scenario'], 'results', server.server_address[1]))
                self.assertEqual(len(frames), 1)
                self.assertEqual(frames[0]['result_sample_count'], 1441)
                # Force small network reads; framing must not assume recv() fills the request.
                class FragmentedSocket:
                    def __init__(self, sock): self.sock = sock
                    def recv(self, count): return self.sock.recv(min(count, 43))
                with socket.create_connection(server.server_address, timeout=5) as sock:
                    send_frame(sock, dict(operation='results', scenario=self.compiled['scenario']))
                    fragmented = receive_frame(FragmentedSocket(sock))
                self.assertEqual(fragmented, frames[0])
            finally:
                server.shutdown()
                worker.join()

    def test_terminal_nonresults_clear_plots_and_keep_error_details(self):
        saved = load_saved_result(self.compiled, self.root)
        self.assertEqual(display_response(saved), {**saved, 'result_available': True})
        for status in ('validated', 'prepared', 'busy', 'failed', 'rejected'):
            response = dict(status=status, terminal=True, error='diagnostic',
                            **dict.fromkeys(PLOT_FIELDS, saved['plot_pv1_tsv']))
            cleared = display_response(response)
            self.assertFalse(cleared['result_available'])
            self.assertTrue(all(cleared[name] == '' for name in PLOT_FIELDS))
            self.assertEqual(cleared['error'], 'diagnostic')
        with self.assertRaisesRegex(ValueError, 'missing native plot'):
            display_response(dict(status='completed', terminal=True, simulation_completed=True))

    def test_tcp_validate_and_rejected_responses_clear_previous_graphs(self):
        with ScenarioServer(('127.0.0.1', 0), self.root, object(), display_response) as server:
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                port = server.server_address[1]
                valid = list(submit(self.compiled['scenario'], 'validate', port))[-1]
                invalid = json.loads(json.dumps(self.compiled['scenario']))
                invalid['horizon_hours'] = 25
                rejected = list(submit(invalid, 'validate', port))[-1]
                self.assertEqual([valid['status'], rejected['status']], ['validated', 'rejected'])
                for frame in (valid, rejected):
                    self.assertFalse(frame['result_available'])
                    self.assertTrue(all(frame[name] == '' for name in PLOT_FIELDS))
            finally:
                server.shutdown()
                worker.join()

    def add_thirteen_node_power_fixture(self):
        for index, node in enumerate(ALL_POWER_NODES):
            file = self.folder / f'DayPowerW_{node}.csv'
            if not file.exists():
                with file.open('w', newline='') as stream:
                    csv.writer(stream).writerows((120000 + t * 60, t * 60,
                                                 (-1 if node.startswith('DESD') else 1) * (index * 100 + t))
                                                for t in range(1441))

    def test_thirteen_power_series_preserve_node_order_sign_and_minute_grid(self):
        self.add_thirteen_node_power_fixture()
        value = build_result_payload(self.folder, self.sha)
        self.assertTrue(value['result_all_power_available'])
        self.assertEqual(value['result_all_power_node_order'], list(ALL_POWER_NODES))
        self.assertEqual(value['result_all_power_series_count'], 13)
        rows = [[float(x) for x in row.split('\t')] for row in value['plot_all_power_tsv'].splitlines()]
        self.assertEqual([len(row) for row in rows], [1441] * 13)
        self.assertEqual(rows[5][600], -1.1)  # DESD1 charging sign is retained.
        self.assertEqual(rows[0][1440], value['result_pv1_measured_signed_w'][1440] / 1000)
        self.assertLess(len(json.dumps(value).encode()), 1048576 - 65536)

    def test_partial_or_misaligned_thirteen_node_catalog_is_refused(self):
        (self.folder / f'DayPowerW_{EXTRA_POWER_NODES[0]}.csv').write_text('120000,0,1\n')
        with self.assertRaisesRegex(ValueError, 'Incomplete thirteen-node'):
            build_result_payload(self.folder, self.sha)
        self.add_thirteen_node_power_fixture()
        file = self.folder / f'DayPowerW_{EXTRA_POWER_NODES[0]}.csv'
        with file.open('w', newline='') as stream:
            csv.writer(stream).writerows((120000 + t * 60, t * 60, t) for t in range(1441))
        file.write_text(file.read_text().replace('120060,60,1', '120060,61,1'))
        with self.assertRaisesRegex(ValueError, 'grid'):
            build_result_payload(self.folder, self.sha)

    def test_legacy_results_leave_new_graph_empty_and_terminal_failures_clear_it(self):
        value = build_result_payload(self.folder, self.sha)
        self.assertFalse(value['result_all_power_available'])
        self.assertEqual(value['plot_all_power_tsv'], '')
        self.assertEqual(value['result_all_power_series_count'], 0)
        write_json(self.folder / 'model_build.json', dict(all_power_nodes=list(ALL_POWER_NODES)))
        with self.assertRaisesRegex(ValueError, 'Incomplete thirteen-node'):
            build_result_payload(self.folder, self.sha)
        failure = display_response(dict(status='failed', terminal=True, plot_all_power_tsv='old-data'))
        self.assertEqual(failure['plot_all_power_tsv'], '')
        self.assertFalse(failure['result_all_power_available'])


if __name__ == '__main__':
    unittest.main()
