import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("launch", ROOT / "tools/launch.py")
launch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(launch)


class FakeController:
    def __init__(self, xml):
        self.xml = xml
        self.saved = False

    def _FlagAsMethod(self, *args):
        pass

    def ExportVIStringsUTF8(self, path, *args):
        Path(path).write_text(self.xml, encoding="utf-8")

    def ImportVIStrings(self, path, *args):
        self.xml = Path(path).read_text(encoding="utf-8")

    def SaveInstrument(self):
        self.saved = True


class LaunchBindingTests(unittest.TestCase):
    def test_idle_rebind_and_running_path_check(self):
        original = (ROOT / "evidence/ui_guard_20261107/Controller.vi.xml").read_text(encoding="utf-8-sig")
        with tempfile.TemporaryDirectory(prefix="project with spaces ") as temp:
            root = Path(temp)
            (root / "runtime").mkdir()
            with patch.object(launch, "ROOT", root):
                vi = FakeController(original)
                with self.assertRaisesRegex(RuntimeError, "running controller"):
                    launch.bind_current_commands(vi, allow_update=False)
                self.assertFalse(vi.saved)
                self.assertEqual(launch.bind_current_commands(vi), (root / "runtime/current_commands.txt").resolve())
                self.assertTrue(vi.saved)
                vi.saved = False
                launch.bind_current_commands(vi, allow_update=False)
                self.assertFalse(vi.saved)

    def test_mismatched_endpoint_is_rejected(self):
        with patch.object(launch, "settings", return_value={"tcp_host": "127.0.0.3", "tcp_port": 54322}):
            with self.assertRaisesRegex(ValueError, "18022"):
                launch.checked_endpoint()


if __name__ == "__main__":
    unittest.main()
