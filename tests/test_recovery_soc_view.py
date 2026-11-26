import math
import unittest

from recovery import five_day_recovery, plot_fields
from recovery_events import daily_soc_event_table
from scenario import ScenarioError


class RecoverySocViewTests(unittest.TestCase):
    def test_soc_plot_includes_arrival_gaps_hourly_changes_and_final_endpoint(self):
        loads = [[0.0] * 24 for _ in range(4)]
        loads[1][9] = 6000.0
        report = five_day_recovery(loads, [[0.0] * 24] * 2, [[0.0] * 24])
        fields = plot_fields(report)
        curves = [[float(value) for value in row.split("\t")]
                  for row in fields["plot_soc_tsv"].splitlines()]
        self.assertTrue(fields["result_soc_available"])
        self.assertEqual([len(curve) for curve in curves], [7201] * 4)
        self.assertEqual(curves[0][0], 50.0)
        self.assertTrue(all(math.isnan(value) for value in curves[2][:55 * 60]))
        self.assertEqual(curves[2][55 * 60], 50.0)
        self.assertEqual(curves[2][57 * 60 + 30], 43.75)
        self.assertEqual(curves[2][58 * 60], 37.5)
        self.assertEqual([curve[-1] for curve in curves],
                         [report["samples"][-1]["soc_end_percent"][f"DESD{i}"] for i in range(1, 5)])

    def test_daily_soc_preset_keeps_energy_continuous_and_cycles_all_four_batteries(self):
        rows = daily_soc_event_table()
        loads = [[200.0] * 24, [500.0] * 24, [1000.0] * 24, [5500.0] * 24]
        loads[3][15] = 7000
        wind = [[0.0] * 24]
        pv = [[0.0] * 24] * 2
        report = five_day_recovery(loads, pv, wind, event_table=rows)
        self.assertEqual(report["dispatch_source"], "prescribed_schedule")
        for day in report["daily_soc"]:
            storage = day["storage"]
            self.assertTrue(all(row["end_soc_percent"] == 50 for row in storage.values()))
            self.assertEqual(day["day"] != 2,
                             any(row["charge_kwh"] > 0 and row["discharge_kwh"] > 0 for row in storage.values()))
        self.assertTrue(all(row["charge_kwh"] > 0 for row in report["daily_soc"][-1]["storage"].values()))
        self.assertNotIn("DESD1", report["samples"][16]["connected_storage"])
        self.assertTrue(all(not sample["connected_storage"] for sample in report["samples"][24:48]))
        self.assertTrue(all(not any(sample["load_eligible"][name] for name in ("CommCenter", "ResArea1", "ResArea2"))
                            for sample in report["samples"][48:72]))
        for previous, current in zip(report["samples"], report["samples"][1:]):
            for name, soc in previous["soc_end_percent"].items():
                self.assertEqual(soc, current["soc_start_percent"][name])
        rows.remove(["D3 19:00", "storage", "DESD3", "power_w", "-400"])
        with self.assertRaisesRegex(ScenarioError, "D3: every installed battery"):
            five_day_recovery(loads, pv, wind, event_table=rows)
