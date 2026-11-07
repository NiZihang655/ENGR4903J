import copy
import unittest
from pathlib import Path

from scenario import (AGENTS, COMPONENTS, ScenarioError, compile_scenario,
                      load_scenario, strict_json)

SCENARIOS = Path(__file__).resolve().parents[1] / "scenarios"


class ScenarioTests(unittest.TestCase):
    def setUp(self):
        self.base = load_scenario(SCENARIOS / "baseline.json")
        self.demo = load_scenario(SCENARIOS / "demo_day.json")

    def test_baseline_preserves_forecasts_and_complete_graph(self):
        c = compile_scenario(self.base)
        self.assertEqual(len(c["components"]), 6)
        self.assertTrue(all(p["effective_scale"] == [1.0] * 24 for p in c["components"]))
        self.assertTrue(all(abs(w - 1 / 13) < 1e-14 for w in c["W_flat"]))

    def test_event_boundaries_and_persistence(self):
        p = {p["id"]: p for p in compile_scenario(self.demo)["components"]}
        self.assertEqual(p["PV1"]["effective_scale"], [1.] * 8 + [0.] * 4 + [1.] * 12)
        self.assertEqual(p["PV2"]["effective_scale"], [1.] * 14 + [0.] * 2 + [1.] * 8)
        self.assertEqual(p["ResArea1"]["effective_scale"], [1.] * 10 + [.5] * 14)
        self.assertTrue(all(p["PV1"]["closed"]))
        self.assertTrue(all(p["PV2"]["enabled"]))

    def test_hour_specific_weights_and_column_major_layout(self):
        c = compile_scenario(self.demo)
        for h in range(24):
            w = lambda i, j: c["W_flat"][h * 169 + j * 13 + i]
            for i in range(13):
                self.assertAlmostEqual(sum(w(i, j) for j in range(13)), 1.)
                for j in range(13):
                    self.assertAlmostEqual(w(i, j), w(j, i))
            self.assertEqual(w(0, 1) == 0, h in (18, 19))

    def test_independent_initial_state_and_hour_zero_override(self):
        self.base["initial"] = {"components": [{"id": "PV1", "enabled": False}]}
        self.base["events"] = [{"hour": 0, "object_type": "component", "object_id": "PV1",
                                "property": "enabled", "value": True}]
        self.assertEqual(compile_scenario(self.base)["components"][0]["effective_scale"], [1.] * 24)

    def test_reordered_input_has_same_hash_and_runs_do_not_mutate_inputs(self):
        saved = copy.deepcopy(self.demo)
        one = compile_scenario(self.demo)
        self.assertEqual(self.demo, saved)
        self.demo["events"].reverse()
        self.assertEqual(one, compile_scenario(self.demo))
        self.assertNotEqual(one["scenario_sha256"], compile_scenario(self.base)["scenario_sha256"])

    def test_invalid_inputs(self):
        cases = [
            ("object_id", "unknown"), ("object_id", []), ("hour", 24), ("hour", -1),
            ("hour", 8.5), ("hour", True), ("value", "false"), ("property", "state"),
            ("object_type", "lamp"),
        ]
        for key, value in cases:
            with self.subTest(key=key, value=value):
                c = copy.deepcopy(self.demo)
                c["events"][0][key] = value
                with self.assertRaises(ScenarioError):
                    compile_scenario(c)
        for value in (float("nan"), float("inf"), -0.1, 1.1, True):
            c = copy.deepcopy(self.demo)
            c["events"][2]["value"] = value
            with self.assertRaises(ScenarioError):
                compile_scenario(c)

    def test_conflicts_and_unknown_fields_rejected(self):
        c = copy.deepcopy(self.demo)
        c["events"].append(copy.deepcopy(c["events"][0]))
        with self.assertRaises(ScenarioError):
            compile_scenario(c)
        self.base["horizon_hour"] = 24
        with self.assertRaises(ScenarioError):
            compile_scenario(self.base)

    def test_disconnected_communication_is_rejected(self):
        self.base["initial"] = {"communication_edges": [
            {"id": f"C01_{j:02d}", "closed": False} for j in range(2, 14)]}
        with self.assertRaisesRegex(ScenarioError, "disconnected at hour 0"):
            compile_scenario(self.base)

    def test_strict_json_rejects_duplicate_keys_and_nan(self):
        for text in ('{"a":1,"a":2}', '{"a": NaN}'):
            with self.assertRaises(ScenarioError):
                strict_json(text)


if __name__ == "__main__":
    unittest.main()
