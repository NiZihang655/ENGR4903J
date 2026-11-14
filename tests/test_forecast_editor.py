import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import forecast_editor
from scenario import compile_scenario, load_scenario
from service import version_response


class ForecastEditorTests(unittest.TestCase):
    def test_forecast_is_part_of_scenario_identity(self):
        root = Path(__file__).resolve().parents[1]
        scenario = load_scenario(root / 'scenarios/demo_day.json')
        original = compile_scenario(scenario)['scenario_sha256']
        scenario['forecast_sha256'] = 'a' * 64
        first = compile_scenario(scenario)['scenario_sha256']
        scenario['forecast_sha256'] = 'b' * 64
        second = compile_scenario(scenario)['scenario_sha256']
        self.assertEqual(len({original, first, second}), 3)

    def test_profile_responses_do_not_clear_current_playback_or_results(self):
        with patch('service.invalidate') as invalidate, patch('service.publish') as publish:
            response = version_response({'status': 'failed', 'terminal': True, 'profile_operation': True})
        self.assertEqual(response['status'], 'failed')
        invalidate.assert_not_called()
        publish.assert_not_called()

    def test_modified_snapshot_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            original = b'forecast data'
            digest = hashlib.sha256(original).hexdigest()
            file = root / (digest + '.mat')
            file.write_bytes(original)
            with patch.object(forecast_editor, 'SNAPSHOTS', root):
                self.assertEqual(forecast_editor.snapshot(digest), file)
                file.write_bytes(b'changed')
                with self.assertRaises(ValueError):
                    forecast_editor.snapshot(digest)


if __name__ == '__main__':
    unittest.main()
