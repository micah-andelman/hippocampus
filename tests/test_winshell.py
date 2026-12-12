"""The taskbar identity for the app's window: Windows only, and it never stops the app opening."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from hippocampus import setup, web, winshell  # noqa: E402


class OffWindows(unittest.TestCase):
    def test_nothing_happens_off_windows(self):
        with mock.patch.object(winshell.sys, "platform", "linux"), \
                mock.patch.object(winshell, "_window_store", side_effect=AssertionError("must not be called")), \
                mock.patch.object(winshell, "_file_store", side_effect=AssertionError("must not be called")):
            self.assertFalse(winshell.mark_window(1234, "app ui", "icon.ico"))
            self.assertFalse(winshell.mark_new_shortcut(Path("Hippocampus.lnk")))
            self.assertEqual(winshell.find_app_window(timeout=0.1, sleep=lambda s: None), 0)


class WhenCallsFail(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(winshell.sys, "platform", "win32")
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_no_window_or_command_does_nothing(self):
        with mock.patch.object(winshell, "_window_store", side_effect=AssertionError("must not be called")):
            self.assertFalse(winshell.mark_window(0, "app ui"))
            self.assertFalse(winshell.mark_window(1234, ""))

    def test_store_call_raising_is_swallowed(self):
        for error in (OSError("access denied"), AttributeError("no windll"), ValueError("bad"), RuntimeError("x")):
            with mock.patch.object(winshell, "_window_store", side_effect=error), \
                    mock.patch.object(winshell, "_file_store", side_effect=error):
                self.assertFalse(winshell.mark_window(1234, "app ui", "icon.ico"))
                self.assertFalse(winshell.mark_new_shortcut(Path("Hippocampus.lnk")))

    def test_no_store_returned(self):
        with mock.patch.object(winshell, "_window_store", return_value=None), \
                mock.patch.object(winshell, "_file_store", return_value=None):
            self.assertFalse(winshell.mark_window(1234, "app ui"))
            self.assertFalse(winshell.mark_new_shortcut(Path("Hippocampus.lnk")))

    def test_setting_values_failing_is_swallowed(self):
        with mock.patch.object(winshell, "_window_store", return_value=object()), \
                mock.patch.object(winshell, "_set_strings", side_effect=OSError("E_FAIL")):
            self.assertFalse(winshell.mark_window(1234, "app ui"))

    def test_relaunch_values_go_before_the_id(self):
        seen = []
        with mock.patch.object(winshell, "_window_store", return_value=object()), \
                mock.patch.object(winshell, "_set_strings", side_effect=lambda store, values: seen.extend(values) or True):
            self.assertTrue(winshell.mark_window(1234, "pythonw run.py ui --auto-exit", r"C:\app\icon.ico"))
        self.assertEqual(seen[-1], (winshell._ID, winshell.APP_ID))
        self.assertIn((winshell._RELAUNCH_COMMAND, "pythonw run.py ui --auto-exit"), seen)
        self.assertIn((winshell._RELAUNCH_NAME, "Hippocampus"), seen)
        self.assertIn((winshell._RELAUNCH_ICON, r"C:\app\icon.ico,0"), seen)
        self.assertLessEqual(len(winshell.APP_ID), 128)
        self.assertNotIn(" ", winshell.APP_ID)

    def test_finding_the_window_fails_quietly(self):
        fake = mock.MagicMock()
        fake.user32.FindWindowW.side_effect = OSError("no")
        with mock.patch.object(winshell.ctypes, "windll", fake, create=True):
            self.assertEqual(winshell.find_app_window(timeout=0.1, sleep=lambda s: None), 0)

    def test_web_identify_never_raises(self):
        with mock.patch.object(winshell, "mark_window", side_effect=RuntimeError("boom")):
            self.assertFalse(web._identify(1234))
        with mock.patch.object(winshell, "find_app_window", side_effect=RuntimeError("boom")):
            web._identify_when_open()                            # no exception


class Windowless(unittest.TestCase):
    def test_python_becomes_pythonw_when_there_is_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "python.exe"
            exe.write_text("")
            self.assertEqual(setup.windowless([str(exe), "run.py", "ui"]), [str(exe), "run.py", "ui"])
            (Path(tmp) / "pythonw.exe").write_text("")
            self.assertEqual(setup.windowless([str(exe), "run.py", "ui"]),
                             [str(Path(tmp) / "pythonw.exe"), "run.py", "ui"])
        self.assertEqual(setup.windowless(["/usr/bin/python3", "-m", "hippocampus"]), ["/usr/bin/python3", "-m", "hippocampus"])


if __name__ == "__main__":
    unittest.main()
