import tempfile
import unittest
from pathlib import Path

from recovery import five_day_recovery
from recovery_events import default_event_table
from recovery_playback import export_five_day_commands
from sandbox import DEVICE_IDS, read_commands, sha
from scenario import write_json


class RecoveryPlaybackTests(unittest.TestCase):
    def test_editing_reconnection_time_moves_the_grid_led_in_txt(self):
        table = default_event_table()
        for row in table:
            if row[0] == "D5 09:00":
                row[0] = "D5 10:00"
        report = five_day_recovery([[1000.0] * 24] * 4, [[400.0] * 24] * 2, [[300.0] * 24], event_table=table)
        self.assertEqual(report["restoration_summary"]["grid_import_resumed"], "D5 10:00")
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            forecast = folder / "forecast_input.mat"
            forecast.write_bytes(b"fixture")
            report["forecast_sha256"] = sha(forecast)
            path = folder / "recovery_result.json"
            write_json(path, report)
            export_five_day_commands(path, duration_ms=120_000)
            rows = read_commands(folder / "commands.txt")
            self.assertTrue(all(row[3] == 0 for row in rows[30 * 21:106 * 21] if row[0] == 115))
            self.assertGreater(next(row[3] for row in rows[106 * 21:107 * 21] if row[0] == 115), 0)

    def test_five_day_frames_follow_served_load_and_grid_power(self):
        report = five_day_recovery([[1000.0] * 24] * 4, [[400.0] * 24] * 2, [[300.0] * 24])
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            forecast = folder / "forecast_input.mat"
            forecast.write_bytes(b"fixture")
            report["forecast_sha256"] = sha(forecast)
            path = folder / "recovery_result.json"
            write_json(path, report)
            manifest = export_five_day_commands(path, duration_ms=120_000)
            commands = read_commands(folder / "commands.txt")
            self.assertEqual(manifest["command_count"], 2520)
            self.assertEqual(sum(row[-1] for row in commands), 120_000)
            hours = []
            for hour in range(120):
                block = commands[hour * 21:(hour + 1) * 21]
                self.assertEqual({row[0] for row in block}, DEVICE_IDS)
                self.assertEqual(sum(row[-1] for row in block), 1000)
                hours.append({row[0]: row[1:-1] for row in block})
            self.assertEqual(hours[30][91], (0, 0, 0, 0, 0))
            self.assertTrue(all(hours[30][device][2] == 0 for device in range(101, 116)))
            self.assertEqual(hours[55][91][0] & 1, 0)
            self.assertEqual(hours[56][91][0] & 1, 0)
            self.assertEqual(hours[57][91][:2], (65, 4))
            self.assertGreater(hours[57][109][2], 0)
            self.assertEqual(hours[57][107][2], 0)
            self.assertEqual(hours[78][91][0] & 15, 3)
            self.assertEqual(hours[82][91][0] & 15, 7)
            self.assertEqual(hours[87][91][0] & 15, 15)
            self.assertTrue(all(hours[hour][115][2] == 0 for hour in range(30, 105)))
            self.assertGreater(hours[105][115][2], 0)
            self.assertEqual(hours[108][91][0] & 192, 0)
            self.assertEqual(hours[108][51][:3], (50, 0, 0))
