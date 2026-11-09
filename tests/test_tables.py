import copy
import unittest
from pathlib import Path

from scenario import ScenarioError, compile_scenario, load_scenario


class LabviewTableTests(unittest.TestCase):
    def setUp(self):
        self.demo = load_scenario(Path(__file__).resolve().parents[1] / "scenarios/demo_day.json")
        self.table = {"schema_version": 1, "scenario_id": "demo_day", "horizon_hours": 24,
                      "input_format": "table_v1", "initial_table": [], "event_table": []}
        for event in self.demo["events"]:
            value = str(event["value"]).lower()
            self.table["event_table"].append([str(event["hour"]), event["object_type"],
                event["object_id"], event["property"], value])

    def test_native_table_and_canonical_json_compile_identically(self):
        saved = copy.deepcopy(self.table)
        self.table["event_table"].append([""] * 5)
        self.assertEqual(compile_scenario(self.table), compile_scenario(self.demo))
        self.assertEqual(self.table["event_table"][:-1], saved["event_table"])

    def test_initial_properties_merge_but_duplicates_are_rejected(self):
        self.table["initial_table"] = [["component", "PV1", "enabled", "false"],
                                           ["component", "PV1", "power_scale", "0.5"]]
        expected = copy.deepcopy(self.demo)
        expected["initial"] = {"components": [{"id": "PV1", "enabled": False, "power_scale": 0.5}]}
        self.assertEqual(compile_scenario(self.table), compile_scenario(expected))
        self.table["initial_table"].append(self.table["initial_table"][0])
        with self.assertRaisesRegex(ScenarioError, "row 3: duplicate"):
            compile_scenario(self.table)

    def test_clock_format_preserves_compiled_schedule_and_identity(self):
        expected = compile_scenario(self.table)
        for row in self.table['event_table']:
            row[0] = f'{int(row[0]):02d}:00'
        saved = copy.deepcopy(self.table)
        self.assertEqual(compile_scenario(self.table), expected)
        self.assertEqual(self.table, saved)

    def test_clock_format_supports_start_and_end_of_day_hours(self):
        self.table['event_table'] = [
            ['00:00', 'component', 'PV1', 'power_scale', '0.7'],
            ['23:00', 'component', 'PV1', 'power_scale', '1']]
        compiled = compile_scenario(self.table)
        self.assertEqual([e['hour'] for e in compiled['scenario']['events']], [0, 23])

    def test_physical_event_minutes_are_rejected_without_rounding(self):
        for value in ('06:30', '24:00', '08:60', '-1:00', '06:000'):
            with self.subTest(value=value):
                candidate = copy.deepcopy(self.table)
                candidate['event_table'][0][0] = value
                with self.assertRaisesRegex(ScenarioError, 'event_table row 1'):
                    compile_scenario(candidate)

    def test_invalid_cells_have_row_numbers_and_are_not_json_injection(self):
        for column, value in ((0, "24"), (0, "1.5"), (1, "other"), (2, 'PV1\",\"value\":true'),
                              (3, ""), (4, '"false"'), (4, "NaN"), (4, "0")):
            with self.subTest(column=column, value=value):
                scenario = copy.deepcopy(self.table)
                scenario["event_table"][0][column] = value
                with self.assertRaisesRegex(ScenarioError, "event_table row 1"):
                    compile_scenario(scenario)

    def test_shape_mixed_formats_and_conflicts_are_rejected(self):
        for mutation in (lambda s: s.update(events=[]),
                         lambda s: s["event_table"].append(["1", "PV1"]),
                         lambda s: s["event_table"].append(s["event_table"][0]),
                         lambda s: s.update(input_format="other")):
            scenario = copy.deepcopy(self.table)
            mutation(scenario)
            with self.assertRaises(ScenarioError):
                compile_scenario(scenario)


if __name__ == "__main__":
    unittest.main()
