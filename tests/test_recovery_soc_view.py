import math
import unittest

from recovery import five_day_recovery, plot_fields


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
