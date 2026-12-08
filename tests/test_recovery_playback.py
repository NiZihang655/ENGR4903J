import json
import tempfile
import unittest
from collections import defaultdict
from pathlib import Path

from recovery import five_day_recovery
from recovery_events import daily_soc_event_table, default_event_table
from project_config import ROOT
from recovery_playback import _hour_parameters, export_five_day_commands
from sandbox import DEVICE_IDS, read_commands, sha
from scenario import write_json


def timed_frames(rows):
    frames = defaultdict(dict)
    time_ms = 0
    for device, *params, wait_ms in rows:
        frames[time_ms][device] = tuple(params)
        time_ms += wait_ms
    return frames


class RecoveryPlaybackTests(unittest.TestCase):
    def test_daily_soc_preset_preannounces_every_planned_connection(self):
        loads = [[200.0] * 24, [500.0] * 24, [1000.0] * 24, [5500.0] * 24]
        loads[3][15] = 7000
        report = five_day_recovery(loads, [[500.0] * 24] * 2, [[100.0] * 24],
                                   event_table=daily_soc_event_table())
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            forecast = folder / "forecast_input.mat"
            forecast.write_bytes(b"fixture")
            report["forecast_sha256"] = sha(forecast)
            path = folder / "recovery_result.json"
            write_json(path, report)
            export_five_day_commands(path)
            timeline = json.loads((folder / "playback_timeline.json").read_text())
            frames = timed_frames(read_commands(folder / "commands.txt"))
            actual = set()
            for hour, row in enumerate(timeline):
                for feeder, targets in row["connection_notice_targets"].items():
                    self.assertEqual(frames[row["playback_ms"]][int(feeder)][1:3], (160, 80))
                    actual.update((timeline[hour + lead]["time"], name, int(feeder))
                                  for name, lead in targets.items())
            self.assertEqual(actual, {
                ("D3 08:00", "Gen1", 109), ("D3 08:00", "DESD3", 107),
                ("D3 09:00", "Hospital", 109),
                ("D4 06:00", "DESD2", 108), ("D4 06:00", "Gen2", 104),
                ("D4 10:00", "PV1", 110), ("D4 10:00", "ResArea1", 102),
                ("D4 15:00", "DESD4", 112), ("D4 15:00", "ResArea2", 113), ("D4 15:00", "WT1", 103),
                ("D5 09:00", "GRID", 115), ("D5 12:00", "DESD1", 101), ("D5 12:00", "PV2", 105),
            })
            self.assertEqual(frames[55_000][91], (0, 0, 0, 0, 0))
            self.assertTrue(all(frames[16_000][device][2] == 0 for device in (111, 112)))
            self.assertTrue(all(frames[h * 1000][device][2] == 0
                                for h in range(30, 55) for device in range(101, 116)))
            self.assertTrue(all("CommCenter" not in targets for row in timeline
                                for targets in row["connection_notice_targets"].values()))
            self.assertEqual(frames[103_000][91][1] & 16, 0)
            self.assertEqual(frames[82_000][108][1], 0)
            self.assertGreater(frames[82_000][108][2], 0)
            self.assertEqual(frames[85_000][108][1], 64)
            self.assertGreater(frames[85_000][108][2], 0)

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
            frames = timed_frames(read_commands(folder / "commands.txt"))
            self.assertTrue(all(frames[h * 1000][115][2] == 0 for h in range(30, 104)))
            self.assertEqual([frames[h * 1000][115][1] for h in (104, 105)], [160, 160])
            for h in (104, 105):
                self.assertEqual(frames[h * 1000][114][2:], (0, 0, 0))
            self.assertGreater(frames[106_000][114][2], 0)
            self.assertGreater(frames[106_000][115][2], 0)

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
            self.assertEqual(manifest["command_count"], len(commands))
            self.assertGreater(len(commands), 2520)
            self.assertEqual(sum(row[-1] for row in commands), 120_000)
            frames = timed_frames(commands)
            hours = [frames[hour * 1000] for hour in range(120)]
            self.assertTrue(all(set(frame) == DEVICE_IDS for frame in hours))
            self.assertTrue(all(all(101 <= device <= 115 for device in frame)
                                for when, frame in frames.items() if when % 1000))
            self.assertEqual(hours[30][91], (0, 0, 0, 0, 0))
            self.assertTrue(all(hours[30][device][2] == 0 for device in range(101, 116)))
            self.assertEqual(hours[55][91][1] & 8, 0)
            self.assertEqual(hours[55][91][0] & 4, 0)
            self.assertEqual(hours[56][91][1] & 8, 0)
            self.assertEqual(hours[56][91][0] & 4, 4)
            self.assertEqual(hours[57][91][:2], (68, 8))
            self.assertGreater(hours[57][109][2], 0)
            self.assertEqual(hours[57][107][2], 0)
            self.assertEqual(hours[78][91][1] & 40, 40)
            self.assertEqual(hours[82][91][0] & 48, 16)
            self.assertEqual(hours[87][91][0] & 48, 48)
            self.assertTrue(all(hours[hour][115][2] == 0 for hour in range(30, 103)))
            for hour, sample in enumerate(report["samples"]):
                if not sample["grid_tie_closed"]:
                    self.assertEqual(hours[hour][114][2:], (0, 0, 0))
            self.assertEqual(hours[105][114][0], hours[105][115][0])
            self.assertGreater(hours[105][114][2], 0)
            for hour in (103, 104):
                self.assertEqual(hours[hour][115], (0, 160, 80, 12, 45))
                self.assertFalse(report["samples"][hour]["grid_tie_closed"])
                self.assertEqual(hours[hour][91][1] & 16, 0)
            self.assertEqual(hours[56][109], (0, 160, 80, 12, 45))
            self.assertGreater(hours[105][115][2], 0)
            self.assertEqual(hours[105][115][1], 96)
            grid_fade = [frames[t][115][2] for t in (105_000, 105_200, 105_500)]
            self.assertLess(grid_fade[0], grid_fade[1])
            self.assertLess(grid_fade[1], grid_fade[2])
            self.assertEqual(frames[30_000][115][2], 0)
            self.assertEqual(hours[108][91][0] & 192, 0)
            self.assertEqual(hours[108][51][:3], (50, 0, 0))

    def test_transformer_shows_reverse_exchange_in_balanced_recovery_sample(self):
        report = five_day_recovery([[1000.0] * 24] * 4, [[400.0] * 24] * 2, [[300.0] * 24])
        sample = report["samples"][105]
        topology = json.loads((ROOT / "config/sandbox.json").read_text(encoding="utf-8"))
        # Keep local consumption unchanged, increase local supply and export 1 kW.
        sample["source_w"]["Gen1"] += sample["grid_exchange_w"] + 1000
        sample["grid_exchange_w"] = sample["source_w"]["GRID"] = -1000
        commands = _hour_parameters(sample, topology)
        for device in (114, 115):
            self.assertEqual(commands[device][0], 1)
            self.assertGreater(commands[device][2], 0)

    def test_charging_battery_uses_soc_hue_and_incoming_direction(self):
        report = five_day_recovery([[1000.0] * 24] * 4, [[0.0] * 24] * 2, [[0.0] * 24])
        sample = report["samples"][57]
        sample["source_w"]["Gen1"] += 2000
        sample["source_w"]["DESD3"] = -2000
        sample["soc_start_percent"]["DESD3"] = 25
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            forecast = folder / "forecast_input.mat"
            forecast.write_bytes(b"fixture")
            report["forecast_sha256"] = sha(forecast)
            path = folder / "recovery_result.json"
            write_json(path, report)
            export_five_day_commands(path)
            commands = read_commands(folder / "commands.txt")
            frame = timed_frames(commands)[57_500]
            direction, hue, brightness, *_ = frame[107]
            self.assertEqual((direction, hue), (0, 64))
            self.assertGreater(brightness, 80)
