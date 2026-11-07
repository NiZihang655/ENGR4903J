import unittest,tempfile,json
from pathlib import Path
from unittest.mock import patch
import integrated_playback as ip
class GuardTests(unittest.TestCase):
 def test_active_and_unknown_preserve_input(self):
  for state in (True,None):
   with tempfile.TemporaryDirectory() as t:
    root=Path(t);(root/'runtime').mkdir();p=root/'runtime/current_commands.txt';p.write_bytes(b'playing')
    with patch.object(ip,'ROOT',root),patch.object(ip,'native_playback_state',return_value=state):
     self.assertFalse(ip.invalidate('new_request'))
     self.assertEqual(p.read_bytes(),b'playing')
     self.assertEqual(json.loads((root/'runtime/pending_publication.json').read_text())['action'],'invalidate')
 def test_idle_allows_change(self):
  with tempfile.TemporaryDirectory() as t:
   with patch.object(ip,'ROOT',Path(t)),patch.object(ip,'native_playback_state',return_value=False),patch.object(ip,'notify_native'):
    ip.invalidate('validate');self.assertIn(b'No current', (Path(t)/'runtime/current_commands.txt').read_bytes())

class CallerOwnedReferenceTests(unittest.TestCase):
 def test_invalidation_reuses_launcher_reference(self):
  from unittest.mock import Mock
  with tempfile.TemporaryDirectory() as t:
   root=Path(t)
   vi=Mock()
   vi.Path=str(root/'labview/Controller.vi')
   vi.ExecState=1
   with patch.object(ip,'ROOT',root), patch('subprocess.run',side_effect=AssertionError('Must reuse existing reference')):
    ip.invalidate('new session',notify=False,vi=vi)
    self.assertTrue((root/'runtime/current_commands.txt').is_file())
 def test_running_caller_reference_preserves_file(self):
  from unittest.mock import Mock
  with tempfile.TemporaryDirectory() as t:
   root=Path(t);(root/'runtime').mkdir()
   file=root/'runtime/current_commands.txt';file.write_bytes(b'active')
   vi=Mock();vi.Path=str(root/'labview/Controller.vi');vi.ExecState=2
   vi.GetControlValue.return_value=True
   with patch.object(ip,'ROOT',root):
    self.assertFalse(ip.invalidate('new session',notify=False,vi=vi))
    self.assertEqual(file.read_bytes(),b'active')
