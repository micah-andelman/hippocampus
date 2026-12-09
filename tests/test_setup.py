"""Tests for `hippocampus setup` and `hippocampus doctor`. Claude Code itself is faked."""
import os
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from hippocampus import index, setup  # noqa: E402
from test_hippocampus import Base  # noqa: E402


class FakeClaude:
    """Stands in for the `claude` command and remembers what it was asked to do."""

    def __init__(self, connected: str = ""):
        self.connected, self.calls = connected, []

    def __call__(self, command, **_):
        args = command[1:]
        self.calls.append(args)
        if args[:2] == ["mcp", "get"]:
            if not self.connected:
                return types.SimpleNamespace(returncode=1, stdout='No MCP server named "hippocampus".', stderr="")
            return types.SimpleNamespace(returncode=0, stderr="", stdout=(
                "hippocampus:\n  Scope: User config\n  Type: stdio\n  Command: python\n"
                f"  Args: -X utf8 {self.connected} serve\n"))
        if args[:2] == ["mcp", "add"]:
            self.connected = " ".join(args[args.index("--") + 1:])
        if args[:2] == ["mcp", "remove"]:
            self.connected = ""
        return types.SimpleNamespace(returncode=0, stdout="", stderr="")


class SetupBase(Base):
    def setUp(self):
        super().setUp()
        self.lines = []
        self.home = Path(self.tmp.name) / "claude-home"
        patches = [
            mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.home)}),
            mock.patch.object(setup.shutil, "which", lambda name: f"/fake/bin/{name}"),
            mock.patch.object(setup, "_port_state", lambda port=0: "free"),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def text(self):
        return "\n".join(self.lines)


class SetupTests(SetupBase):
    def test_setup_connects_indexes_and_makes_a_launcher(self):
        fake = FakeClaude()
        with mock.patch.object(setup, "make_launcher", lambda: Path("/desk/Hippocampus")) as _:
            code = setup.setup(self.paths, yes=True, out=self.lines.append, runner=fake)
        self.assertEqual(code, 0)
        added = [call for call in fake.calls if call[:2] == ["mcp", "add"]]
        self.assertEqual(len(added), 1)
        self.assertEqual(added[0][:5], ["mcp", "add", "--scope", "user", "hippocampus"])
        self.assertEqual(added[0][-1], "serve")
        self.assertIn("are searchable", self.text())
        self.assertIn("Hippocampus", self.text())
        self.assertFalse((self.home / "CLAUDE.md").exists())            # the CLAUDE.md line is opt-in
        db = index.connect(self.paths)
        self.assertGreater(index.stats(db)["session_messages"], 0)
        db.close()

    def test_setup_twice_changes_nothing_the_second_time(self):
        fake = FakeClaude()
        with mock.patch.object(setup, "make_launcher", lambda: Path("/desk/Hippocampus")):
            setup.setup(self.paths, yes=True, out=self.lines.append, runner=fake)
            fake.calls.clear()
            setup.setup(self.paths, yes=True, out=self.lines.append, runner=fake)
        self.assertEqual([call for call in fake.calls if call[:2] != ["mcp", "get"]], [])
        self.assertIn("Already connected", self.text())

    def test_setup_without_claude_code_still_builds_the_index(self):
        with mock.patch.object(setup.shutil, "which", lambda name: None), \
                mock.patch.object(setup, "make_launcher", lambda: None):
            self.assertEqual(setup.setup(self.paths, yes=True, out=self.lines.append), 0)
        self.assertIn("was not found", self.text())
        self.assertIn("are searchable", self.text())

    def test_answering_no_leaves_everything_alone(self):
        fake = FakeClaude()
        asker = setup.Asker(reader=lambda prompt: "n")
        asker.auto = False
        with mock.patch.object(setup, "make_launcher", side_effect=AssertionError("must not be called")):
            setup.setup(self.paths, out=self.lines.append, asker=asker, runner=fake)
        self.assertEqual([call for call in fake.calls if call[:2] != ["mcp", "get"]], [])

    def test_rule_is_added_once(self):
        target = self.home / "CLAUDE.md"
        self.assertTrue(setup.add_rule())
        self.assertFalse(setup.add_rule())
        self.assertEqual(target.read_text(encoding="utf-8").count("memory_search"), 1)
        target.write_text("# Mine\n- be brief", encoding="utf-8")       # existing rules are kept
        self.assertTrue(setup.add_rule())
        self.assertTrue(target.read_text(encoding="utf-8").startswith("# Mine\n- be brief\n\n- Before"))

    def test_launcher_file_on_linux_and_mac(self):
        desk = Path(self.tmp.name) / "desk"
        desk.mkdir()
        command = ["/opt/py thon/bin/hippocampus", "ui", "--auto-exit"]
        with mock.patch.object(setup.sys, "platform", "linux"):
            made = setup.make_launcher(command, desk)
        self.assertIn("Exec='/opt/py thon/bin/hippocampus' 'ui' '--auto-exit'", made.read_text(encoding="utf-8"))
        with mock.patch.object(setup.sys, "platform", "darwin"):
            made = setup.make_launcher(command, desk)
        self.assertEqual(made.name, "Hippocampus.command")
        self.assertTrue(made.read_text(encoding="utf-8").startswith("#!/bin/sh\nexec "))


class DoctorTests(SetupBase):
    def states(self, fake):
        return {name: state for state, name, _, _ in setup.checks(self.paths, fake)}

    def test_healthy_setup_passes(self):
        index.refresh_sessions(self.paths, self.db)
        fake = FakeClaude(connected="hippocampus")
        self.assertEqual(setup.doctor(self.paths, out=self.lines.append, runner=fake), 0)
        self.assertNotIn("FAIL", self.text())
        self.assertEqual(self.states(fake)["Search tools"], "ok")

    def test_unconnected_tools_fail_with_the_command_to_run(self):
        self.assertEqual(setup.doctor(self.paths, out=self.lines.append, runner=FakeClaude()), 1)
        self.assertIn("claude mcp add --scope user hippocampus --", self.text())

    def test_connection_to_a_moved_copy_is_caught(self):
        gone = str(Path(self.tmp.name) / "old-place" / "run.py")
        self.assertEqual(self.states(FakeClaude(connected=gone))["Search tools"], "fail")

    def test_damaged_exclusions_and_long_memory_index_are_reported(self):
        self.paths.exclude_file.write_text("{oops", encoding="utf-8")
        self.paths.index_file.write_text("\n".join(f"- [n{n}](n{n}.md)" for n in range(230)) + "\n", encoding="utf-8")
        states = self.states(FakeClaude(connected="hippocampus"))
        self.assertEqual((states["Exclusions"], states["MEMORY.md"]), ("fail", "warn"))

    def test_missing_memory_folder_is_a_note_not_a_failure(self):
        from hippocampus.config import Paths
        empty = Paths(memory_dir=Path(self.tmp.name) / "nowhere", projects_dir=self.paths.projects_dir,
                      data_dir=Path(self.tmp.name) / "fresh-data")
        states = {name: state for state, name, _, _ in setup.checks(empty, FakeClaude(connected="hippocampus"))}
        self.assertEqual((states["Memory folder"], states["Index"]), ("warn", "warn"))


if __name__ == "__main__":
    unittest.main()
