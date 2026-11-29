import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
import pandas as pd
import native_playback as native


class NativePlaybackTests(unittest.TestCase):
    def test_incomplete_and_nonfinite_measurements(self):
        with tempfile.TemporaryDirectory() as t:
            path=Path(t)
            (path/"run.json").write_text(json.dumps({"error":"","end_seconds":86400}))
            for times, bad in [(np.arange(1440)*60,False),(np.arange(1441)*60,True)]:
                data=pd.DataFrame({"seconds":times,"watts":np.ones(len(times))})
                if bad:data.loc[10,"watts"]=np.inf
                data.to_csv(path/"measured.csv",index=False)
                with self.assertRaises(ValueError):native.measured_frame(path,1)

    def test_failed_export_invalidates_without_publishing(self):
        with patch.object(native,"export",side_effect=ValueError("identity")), patch.object(native.player,"invalidate") as invalidate, patch.object(native.player,"publish") as publish:
            with self.assertRaises(ValueError):native.stage(None,None,{})
            invalidate.assert_called_once()
            publish.assert_not_called()

    def test_deferred_publish_is_reported(self):
        manifest=dict(job_id="one",scenario_sha256="s",command_sha256="c",command_count=21,total_wait_ms=60000)
        with patch.object(native,"export",return_value=manifest),patch.object(native.player,"publish",return_value={"publication_deferred":True}):
            result=native.stage("job","native",{})
            self.assertFalse(result["commands_published"])
            self.assertIn("Stop playback",result["status"])

