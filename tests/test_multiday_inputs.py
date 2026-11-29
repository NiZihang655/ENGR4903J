import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import multiday_inputs as inputs


class MultidayInputsTests(unittest.TestCase):
    def test_days_and_event_persistence(self):
        for n in (1, 2, 5, 6):
            scene = inputs.new_scene(n)
            self.assertEqual(len(inputs.validate(scene)), 24*n)
        scene['events'] = [
            ['D5 23:00','renewable','PV1','scale','0.5'],
            ['D5 23:00','storage','DESD1','power_w','75'],
            ['D6 02:00','note','Scenario','label','After midnight']]
        schedule = inputs.validate(scene)
        self.assertEqual(schedule[120]['renewable_factors']['PV1'], 0.5)
        self.assertEqual(schedule[119]['storage_power_w'], {'DESD1':75})
        self.assertEqual(schedule[120]['storage_power_w'], {})
        self.assertEqual(inputs.resize(scene,5)['removed_events'],scene['events'][-1:])
        with self.assertRaises(ValueError):
            inputs.validate({**scene,'days':5})
        with self.assertRaises(ValueError):
            inputs.validate({**scene,'events':scene['events']*2})
        shorter = inputs.resize(scene,5,True)
        self.assertEqual(len(inputs.validate(shorter)),120)
        self.assertIsNone(shorter['terminal_soc_percent'])
        self.assertEqual(inputs.new_scene(5,True)['terminal_soc_percent'],50)

    def test_snapshot_inheritance_and_freeze(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            digest=hashlib.sha256(b'day three').hexdigest()
            (folder/(digest+'.mat')).write_bytes(b'day three')
            with patch.object(inputs.forecasts,'SNAPSHOTS',folder), patch.object(
                    inputs.forecasts,'selected_digest',return_value=None):
                base=inputs.new_scene(5)
                scene=inputs.set_profile(base,'D3',digest)
                job=folder/'job'
                receipt=inputs.freeze(scene,job)
                self.assertEqual([r['source'] for r in receipt['days']],
                                 ['shared','shared','D3','shared','shared'])
                self.assertEqual(inputs.resize(scene,2)['removed_profiles'],['D3'])
                self.assertEqual(inputs.set_profile(scene,'D3',None),base)
                self.assertEqual((job/receipt['days'][2]['file']).read_bytes(),b'day three')
                self.assertEqual(json.loads((job/'scenario.json').read_text()),scene)
                with self.assertRaises(FileExistsError):
                    inputs.freeze(base,job)
