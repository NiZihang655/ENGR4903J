import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import integrated_playback as ip

ROOT = Path(__file__).resolve().parents[1]


class IntegratedPlaybackTests(unittest.TestCase):
    def test_publish_clear_and_identity_guard(self):
        # Build exact protocol bytes here: a Git checkout can change historical
        # text fixture line endings without updating its recorded byte hash.
        with tempfile.TemporaryDirectory(dir=ROOT / 'runs') as tmp:
            root = Path(tmp)
            job = 'publication-fixture'
            folder = root / 'runs' / job
            folder.mkdir(parents=True)
            commands = b'# isolated publication fixture\r\n101 0 128 117 35 36 | 60000\r\n'
            (folder / 'commands.txt').write_bytes(commands)
            manifest = dict(job_id=job, scenario_sha256='fixture-scenario',
                            command_sha256=hashlib.sha256(commands).hexdigest(),
                            total_wait_ms=60000, command_count=1, playback_kind='five_day_recovery',
                            event_row_count=122, storage_discharge_kwh=30.55)
            (folder / 'commands_manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
            response = dict(job_id=job, scenario_sha256=manifest['scenario_sha256'], output_dir=str(folder))
            with patch.object(ip, 'ROOT', root), patch.object(ip, 'native_playback_state', return_value=False), patch.object(ip, 'notify_native') as notify:
                ip.publish(response)
                self.assertEqual((root / 'runtime/current_commands.txt').read_bytes(), commands)
                notify.assert_called_once_with(
                    'FIVE-DAY TXT READY | publicat | 60 s | 1 commands | 122 events | 30.55 kWh storage')
                ip.invalidate('validated')
                self.assertFalse(json.loads((root / 'runtime/current_task.json').read_text())['available'])
                before = (root / 'runtime/current_commands.txt').read_bytes()
                with self.assertRaises(ValueError):
                    ip.publish({**response, 'scenario_sha256': 'wrong'})
                self.assertEqual(before, (root / 'runtime/current_commands.txt').read_bytes())
                (folder / 'commands.txt').write_bytes(commands + b'# changed bytes\r\n')
                with self.assertRaises(ValueError):
                    ip.publish(response)
                self.assertEqual(before, (root / 'runtime/current_commands.txt').read_bytes())
