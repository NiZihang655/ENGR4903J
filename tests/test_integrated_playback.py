import json,tempfile,shutil,unittest
from pathlib import Path
from unittest.mock import patch
import integrated_playback as ip
ROOT=Path(__file__).resolve().parents[1]
class IntegratedPlaybackTests(unittest.TestCase):
 def test_publish_clear_and_identity_guard(self):
  with tempfile.TemporaryDirectory(dir=ROOT/'runs') as tmp:
   root=Path(tmp);job='07adfccd6d3045d99c0df919205a7ca3';folder=root/'runs'/job;folder.mkdir(parents=True)
   for name in ['commands.txt','commands_manifest.json']:shutil.copy2(ROOT/'frozen'/job/name,folder/name)
   manifest=json.loads((folder/'commands_manifest.json').read_text(encoding='utf-8'))
   response=dict(job_id=job,scenario_sha256=manifest['scenario_sha256'],output_dir=str(folder))
   with patch.object(ip,'ROOT',root), patch.object(ip,'native_playback_state',return_value=False):
    ip.publish(response)
    self.assertEqual((root/'runtime/current_commands.txt').read_bytes(),(folder/'commands.txt').read_bytes())
    ip.invalidate('validated')
    self.assertFalse(json.loads((root/'runtime/current_task.json').read_text())['available'])
    before=(root/'runtime/current_commands.txt').read_bytes()
    with self.assertRaises(ValueError):ip.publish({**response,'scenario_sha256':'wrong'})
    self.assertEqual(before,(root/'runtime/current_commands.txt').read_bytes())
