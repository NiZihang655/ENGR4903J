import unittest

from recovery import hospital_island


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
