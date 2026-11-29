"""Unit tests for Stage 04 multi-day panel state, pending-load badge, event editing, and resize warning."""
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from scipy.io import loadmat, savemat

import multiday_inputs
import multiday_panel
from scenario import ScenarioError


class FakeEngine:
    def forecast_editor_data(self, action, src, dst, baseline="", nargout=0):
        if action == "export":
            shutil.copyfile(src, dst)
        elif action == "import":
            # Write valid MATLAB v5 file preserving modified profile
            data = loadmat(src)
            clean = {k: v for k, v in data.items() if not k.startswith("__")}
            savemat(dst, clean, format="5")


class FakeRunner:
    matlab_root = None

    def __init__(self):
        self.engine = FakeEngine()

    def _ensure_engine(self, _progress):
        pass


class TestMultidayPanel(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.draft_path = Path(self.tmp.name) / "panel.json"
        self.patcher_draft = patch.object(multiday_panel, "DRAFT", self.draft_path)
        self.patcher_tables = patch.object(multiday_panel, "set_tables", return_value=True)
        self.patcher_popen = patch("forecast_editor.subprocess.Popen")
        self.patcher_draft.start()
        self.patcher_tables.start()
        self.patcher_popen.start()
        guard = patch("integrated_playback.invalidate")
        guard.start()
        self.addCleanup(guard.stop)
        self.runner = FakeRunner()

    def test_action_shortcuts(self):
        for action, expected in (("gui","gui"), ("demo","md_formal_results"), ("template","md_template"),
                                 ("new 2","md_new 2"), ("day 3","md_day D3"), ("d3","md_day D3"),
                                 ("check","md_check"), ("run","run"), ("md_run","md_run")):
            self.assertEqual(multiday_panel.canonical_action(action), expected)

    def tearDown(self):
        self.patcher_popen.stop()
        self.patcher_tables.stop()
        self.patcher_draft.stop()
        self.tmp.cleanup()

    def test_template_add_day_edit_pending_load_inherit_and_shrink_warning(self):
        # 1. Load 5-day template
        res = multiday_panel.panel("md_template", {"event_table": []}, self.runner)
        self.assertEqual(res["scene"]["days"], 5)
        self.assertEqual(res["selected_day"], "D1")

        # 2. Add a day -> 6 days
        d1_rows = multiday_panel.day_rows(res["scene"], "D1")
        res = multiday_panel.panel("md_plus", {"event_table": d1_rows}, self.runner)
        self.assertEqual(res["scene"]["days"], 6)

        # 3. Switch to D3 and open editor -> initially "editing", NOT "pending_load"
        res = multiday_panel.panel("md_day D3", {"event_table": d1_rows}, self.runner)
        self.assertEqual(res["selected_day"], "D3")
        d3_rows = multiday_panel.day_rows(res["scene"], "D3")
        res = multiday_panel.panel("md_edit", {"event_table": d3_rows}, self.runner)
        self.assertEqual(res["pending_load"], [])
        self.assertIn("D3 Editing", res["editing_sessions"])

        # Simulate saving a modified Hospital curve in Signal Editor
        state = __import__("json").loads(self.draft_path.read_text(encoding="utf-8"))
        ed_file = Path(state["sessions"]["D3"]) / "editor.mat"
        mat = loadmat(ed_file)
        mat["Load_profile"][1, 18] *= 1.2
        savemat(ed_file, {k: v for k, v in mat.items() if not k.startswith("__")}, format="5")

        # Status now automatically reports "D3 Pending" and blocks md_run until loaded!
        res = multiday_panel.panel("md_check", {"event_table": d3_rows}, self.runner)
        self.assertIn("D3 Pending", res["pending_load"])
        with self.assertRaises(ScenarioError):
            multiday_panel.panel("md_run", {"event_table": d3_rows}, self.runner)

        # Load modified D3 forecast -> clears pending_load, marks D3 override
        res = multiday_panel.panel("md_load", {"event_table": d3_rows}, self.runner)
        self.assertEqual(res["pending_load"], [])
        self.assertIn("D3", res["scene"]["overrides"])
        self.assertIn("Custom", res["status"])

        # 4. Switch to D6, add an event using short '08:00' syntax, then test shrink warning!
        res = multiday_panel.panel("md_day D6", {"event_table": d3_rows}, self.runner)
        res = multiday_panel.panel("md_add 08:00 | note | Scenario | label | Day6 test", {"event_table": []}, self.runner)
        d6_rows = multiday_panel.day_rows(res["scene"], "D6")
        self.assertEqual(len(d6_rows), 1)
        self.assertEqual(d6_rows[0][0], "D6 08:00")

        # First md_minus warns about removing D6 event without deleting yet
        warn_res = multiday_panel.panel("md_minus", {"event_table": d6_rows}, self.runner)
        self.assertIn("Shorten scenario", warn_res["status"])
        self.assertEqual(len(warn_res["removed_events"]), 1)

        # Second md_minus confirms and shrinks back to 5 days, clamping active day to D5
        shrunk = multiday_panel.panel("md_minus", {"event_table": d6_rows}, self.runner)
        self.assertEqual(shrunk["scene"]["days"], 5)
        self.assertEqual(shrunk["selected_day"], "D5")

        # 5. Switch back to D3: deleting row 1 (DESD3 arrival) yields a locatable D3 08:00 error,
        # while deleting row 2 (the D3 07:00 note row) succeeds cleanly; then restore shared forecast.
        d5_rows = multiday_panel.day_rows(shrunk["scene"], "D5")
        multiday_panel.panel("md_day D3", {"event_table": d5_rows}, self.runner)
        d3_rows_now = multiday_panel.day_rows(shrunk["scene"], "D3")
        d3_before = len(d3_rows_now)
        with self.assertRaisesRegex(ScenarioError, "D3 08:00"):
            multiday_panel.panel("md_del 1", {"event_table": d3_rows_now}, self.runner)
        res = multiday_panel.panel("md_del 2", {"event_table": d3_rows_now}, self.runner)
        self.assertEqual(len(multiday_panel.day_rows(res["scene"], "D3")), d3_before - 1)
        res = multiday_panel.panel("md_inherit", {"event_table": multiday_panel.day_rows(res["scene"], "D3")}, self.runner)
        self.assertNotIn("D3", res["scene"]["overrides"])


if __name__ == "__main__":
    unittest.main()
