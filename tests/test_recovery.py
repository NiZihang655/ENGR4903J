import unittest

from recovery import five_day_recovery, hospital_island, island_expansion


class RecoveryTests(unittest.TestCase):
    def test_hospital_picks_up_after_27_hours_and_only_uses_local_sources(self):
        outcome = hospital_island([[100.0] * 24, [10_000.0] * 24, [200.0] * 24, [300.0] * 24])
        self.assertEqual(len(outcome["samples"]), 28)
        self.assertEqual(outcome["first_hospital_supply"], "D3 09:00")
        for hour in outcome["samples"]:
            self.assertEqual(hour["grid_exchange_w"], 0)
            self.assertEqual(hour["demand_w"]["Hospital"], 10_000)
            self.assertEqual(hour["served_w"]["Hospital"], hour["gen1_w"] + hour["desd3_w"])
            self.assertTrue(all(hour["served_w"][name] == 0 for name in ("CommCenter", "ResArea1", "ResArea2")))
        arrival, ready, pickup = outcome["samples"][-3:]
        self.assertTrue(arrival["equipment_arrived"])
        self.assertFalse(arrival["bus_ready"])
        self.assertTrue(ready["bus_ready"])
        self.assertEqual(ready["served_w"]["Hospital"], 0)
        self.assertEqual(pickup["served_w"]["Hospital"], 8_000)
        self.assertEqual(pickup["desd3_soc_start_percent"], 50)
        self.assertEqual(pickup["desd3_soc_end_percent"], 25)
        self.assertEqual(outcome["unserved_wh"]["Hospital"], 272_000)

    def test_zero_hospital_demand_does_not_report_supply(self):
        outcome = hospital_island([[0.0] * 24] * 4)
        self.assertIsNone(outcome["first_hospital_supply"])
        self.assertEqual(outcome["samples"][-1]["desd3_soc_end_percent"], 50)

    def test_expansion_keeps_priority_under_shortage_and_carries_soc(self):
        report = island_expansion([[5000.0] * 24, [10_000.0] * 24, [5000.0] * 24, [7000.0] * 24],
                                  [[0.0] * 24], [[0.0] * 24])
        samples = {row["time"]: row for row in report["samples"]}
        self.assertEqual(len(samples), 66)
        self.assertEqual(samples["D4 00:00"]["soc_start_percent"]["DESD3"],
                         samples["D3 23:00"]["soc_end_percent"]["DESD3"])
        self.assertEqual(samples["D4 00:00"]["soc_start_percent"]["DESD3"], 10)
        self.assertEqual(samples["D4 06:00"]["soc_start_percent"]["DESD2"], 50)
        self.assertEqual(samples["D4 15:00"]["soc_start_percent"]["DESD4"], 50)
        for name, time in (("CommCenter", "D4 06:00"), ("ResArea1", "D4 10:00"), ("ResArea2", "D4 15:00")):
            row = samples[time]
            self.assertTrue(row["load_eligible"][name])
            self.assertEqual(row["served_w"]["Hospital"], 10_000)
            self.assertEqual(row["unserved_reason"][name], "insufficient_supply")
        self.assertIsNone(report["first_supply"]["ResArea1"])
        for row in samples.values():
            self.assertEqual(row["grid_exchange_w"], 0)
            self.assertAlmostEqual(sum(row["source_w"].values()), sum(row["served_w"].values()))

    def test_expansion_clips_renewables_and_releases_them_on_repair(self):
        matrix = [[2000.0] * 24] * 4
        report = island_expansion(matrix, [[10_000.0] * 24], [[10_000.0] * 24])
        samples = {row["time"]: row for row in report["samples"]}
        self.assertEqual(samples["D4 09:00"]["source_w"]["PV1"], 0)
        self.assertEqual(samples["D4 10:00"]["source_w"]["PV1"], 2300)
        self.assertEqual(samples["D4 14:00"]["source_w"]["WT1"], 0)
        self.assertEqual(samples["D4 15:00"]["source_w"]["WT1"], 1050)
        self.assertEqual(report["first_full_supply"]["ResArea2"], "D4 15:00")

    def test_five_days_track_grid_readiness_connection_and_normal_operation(self):
        forecast = [[1000.0] * 24] * 4
        report = five_day_recovery(forecast, [[1000.0] * 24] * 2, [[400.0] * 24])
        rows = {row["time"]: row for row in report["samples"]}
        self.assertEqual(len(rows), 120)
        self.assertEqual(rows["D1 08:00"]["source_w"]["PV1"], 500)
        self.assertEqual(rows["D1 08:00"]["source_w"]["PV2"], 0)
        self.assertEqual(rows["D1 08:00"]["source_w"]["WT1"], 500)
        self.assertTrue(all(row["grid_exchange_w"] == 0 for row in report["samples"][30:105]))
        self.assertTrue(rows["D5 07:00"]["grid_available"])
        self.assertFalse(rows["D5 07:00"]["grid_tie_closed"])
        self.assertTrue(rows["D5 09:00"]["grid_tie_closed"])
        self.assertGreater(rows["D5 09:00"]["grid_exchange_w"], 0)
        self.assertFalse(rows["D5 09:00"]["emergency_gens_in_standby"])
        self.assertTrue(rows["D5 12:00"]["emergency_gens_in_standby"])
        self.assertEqual(report["restoration_summary"], {
            "full_service_restored": "D4 15:00", "grid_import_resumed": "D5 09:00",
            "normal_operation_resumed": "D5 12:00", "normal_operation_at_end": True,
            "end_hour_unserved_wh": 0,
        })
        for row in rows.values():
            self.assertAlmostEqual(sum(row["source_w"].values()), sum(row["served_w"].values()))

    def test_repairs_preserve_desd1_energy_and_gens_stay_available_if_needed(self):
        forecasts = [[1000.0] * 24, [19_000.0] * 24, [1000.0] * 24, [1000.0] * 24]
        report = five_day_recovery(forecasts, [[0.0] * 24] * 2, [[0.0] * 24])
        rows = {row["time"]: row for row in report["samples"]}
        isolated = rows["D1 16:00"]
        repaired = rows["D5 12:00"]
        self.assertNotIn("DESD1", isolated["connected_storage"])
        self.assertIn("DESD1", repaired["connected_storage"])
        self.assertLess(isolated["soc_start_percent"]["DESD1"], 50)
        self.assertEqual(repaired["soc_start_percent"]["DESD1"], isolated["soc_start_percent"]["DESD1"])
        self.assertFalse(repaired["emergency_gens_in_standby"])
        self.assertEqual(repaired["grid_exchange_w"], 20_000)
        self.assertEqual(repaired["source_w"]["Gen1"], 2000)
        self.assertFalse(report["restoration_summary"]["normal_operation_at_end"])
