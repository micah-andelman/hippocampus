"""Tests for `hippocampus setup` and `hippocampus doctor`. Claude Code itself is faked."""
import json
import os
import subprocess
import sys
import time
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from hippocampus import config, index, setup  # noqa: E402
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


THIS_COPY = setup.server_command()[-2]          # what a registration of this checkout contains


class SetupBase(Base):
    def setUp(self):
        super().setUp()
        self.lines = []
        self.home = Path(self.tmp.name) / "claude-home"
        patches = [
            mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.home),
                                         "CODEX_HOME": str(Path(self.tmp.name) / "codex-home"),
                                         "HIPPOCAMPUS_DESKTOP_CONFIG": str(Path(self.tmp.name) / "desktop" / "claude_desktop_config.json")}),
            mock.patch.object(setup.shutil, "which", lambda name: f"/fake/bin/{name}"),
            mock.patch.object(setup, "_port_state", lambda port=0: "free"),
            mock.patch.object(setup, "_server_answers", lambda: True),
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

    def test_a_different_server_with_the_same_name_is_left_alone(self):
        fake = FakeClaude(connected="x")
        fake.connected = "someone-elses-tool --port 9"
        with mock.patch.object(setup, "make_launcher", lambda: None):
            setup.setup(self.paths, yes=True, out=self.lines.append, runner=fake)
        self.assertEqual([call for call in fake.calls if call[:2] != ["mcp", "get"]], [])
        self.assertIn("left alone", self.text())

    def test_failed_reconnect_puts_the_old_connection_back(self):
        fake = FakeClaude(connected="/old/hippocampus/run.py")
        real = fake.__call__
        state = {"first": True}

        def flaky(command, **kw):
            if command[1:3] == ["mcp", "add"] and state["first"]:
                state["first"] = False
                fake.calls.append(command[1:])
                return types.SimpleNamespace(returncode=1, stdout="", stderr="boom")
            return real(command, **kw)
        with mock.patch.object(setup, "make_launcher", lambda: None):
            setup.setup(self.paths, yes=True, out=self.lines.append, runner=flaky)
        self.assertIn("put back", self.text())
        self.assertIn("/old/hippocampus/run.py", fake.connected)

    def test_a_path_with_a_space_is_put_back_whole(self):
        spaced = Path(self.tmp.name) / "My Tools" / "run.py"
        spaced.parent.mkdir()
        spaced.write_text("", encoding="utf-8")
        fake = FakeClaude(str(spaced))
        self.assertEqual(setup.registered_parts(fake), ["python", "-X", "utf8", str(spaced), "serve"])

    def test_launcher_never_replaces_a_file_that_is_not_ours(self):
        desk = Path(self.tmp.name) / "desk2"
        desk.mkdir()
        (desk / "hippocampus.desktop").write_text("[Desktop Entry]\nName=My zoo notes\nExec=zoo\n", encoding="utf-8")
        with mock.patch.object(setup.sys, "platform", "linux"):
            first = setup.make_launcher(["/usr/bin/python3", "-m", "hippocampus", "ui"], desk)
            again = setup.make_launcher(["/usr/bin/python3", "-m", "hippocampus", "ui"], desk)
        self.assertEqual((first.name, again.name), ("hippocampus 2.desktop", "hippocampus 2.desktop"))
        self.assertIn("zoo", (desk / "hippocampus.desktop").read_text(encoding="utf-8"))

    def test_command_shown_for_pasting_is_quoted_for_the_shell(self):
        with mock.patch.object(setup.sys, "platform", "linux"):
            self.assertEqual(setup.show_command(["/opt/a b/py;thon", "x$(y)"]), "'/opt/a b/py;thon' 'x$(y)'")

    def test_rule_is_added_once(self):
        target = self.home / "CLAUDE.md"
        self.assertTrue(setup.add_rule())
        self.assertFalse(setup.add_rule())
        self.assertEqual(target.read_text(encoding="utf-8").count("memory_search"), 1)
        target.write_text("# Mine\n- be brief", encoding="utf-8")       # existing rules are kept
        self.assertTrue(setup.add_rule())
        self.assertTrue(target.read_text(encoding="utf-8").startswith("# Mine\n- be brief\n\n- Before"))

    def test_hippoignore_command_is_installed_once_and_never_over_someone_elses(self):
        target = self.home / "skills" / "hippoignore" / "SKILL.md"
        self.assertEqual(setup.install_ignore_command(), "added")
        self.assertIn("disable-model-invocation: true", target.read_text(encoding="utf-8"))
        self.assertEqual(setup.install_ignore_command(), "current")
        target.write_text("Hippocampus, older wording", encoding="utf-8")
        self.assertEqual(setup.install_ignore_command(), "updated")
        target.write_text("my own skill", encoding="utf-8")
        self.assertEqual(setup.install_ignore_command(), "theirs")
        self.assertEqual(target.read_text(encoding="utf-8"), "my own skill")

    def test_plugin_and_package_carry_the_same_hippoignore_skill(self):
        plugin = Path(__file__).resolve().parents[1] / "skills" / "hippoignore" / "SKILL.md"
        self.assertEqual(plugin.read_bytes(), setup.IGNORE_SKILL.read_bytes())

    def test_launcher_file_on_linux_and_mac(self):
        desk = Path(self.tmp.name) / "desk"
        desk.mkdir()
        command = ["/opt/py thon/bin/hippocampus", "ui", "--auto-exit"]
        with mock.patch.object(setup.sys, "platform", "linux"):
            made = setup.make_launcher(command, desk)
        self.assertIn('Exec="/opt/py thon/bin/hippocampus" "ui" "--auto-exit"', made.read_text(encoding="utf-8"))
        self.assertEqual(setup._desktop_quote('a "b" $c 50%'), '"a \\"b\\" \\$c 50%%"')
        self.assertEqual(setup._sh_quote("it's"), "'it'\\''s'")
        with mock.patch.object(setup.sys, "platform", "linux"):
            self.assertIsNone(setup.make_launcher(["/bin/x\nrm -rf", "ui"], desk))

    def test_mac_gets_a_real_app_with_a_desktop_link(self):
        desk = Path(self.tmp.name) / "macdesk"
        desk.mkdir()
        (desk / "Hippocampus.command").write_text("#!/bin/sh\nexec hippocampus ui\n", encoding="utf-8")   # an earlier version's
        command = ["/opt/py thon/bin/python3", "-m", "hippocampus", "ui", "--auto-exit"]
        with mock.patch.object(setup.sys, "platform", "darwin"):
            made = setup.make_launcher(command, desk)
            again = setup.make_launcher(command, desk)
        self.assertEqual((made, again), (desk / "Applications" / "Hippocampus.app",) * 2)       # run again: the same app
        script = (made / "Contents" / "MacOS" / "Hippocampus").read_text(encoding="utf-8")
        self.assertTrue(script.startswith("#!/bin/sh\n"))
        self.assertIn("nohup '/opt/py thon/bin/python3' '-m' 'hippocampus' 'ui' '--auto-exit' >/dev/null 2>&1 &", script)
        plist = (made / "Contents" / "Info.plist").read_text(encoding="utf-8")
        self.assertIn("<key>CFBundleExecutable</key><string>Hippocampus</string>", plist)
        icon = (made / "Contents" / "Resources" / "Hippocampus.icns").read_bytes()
        self.assertEqual((icon[:4], int.from_bytes(icon[4:8], "big"), icon[8:12], icon[16:20]), (b"icns", len(icon), b"ic08", b"\x89PNG"))
        self.assertFalse((desk / "Hippocampus.command").exists())
        if os.name != "nt":                                   # Windows needs a privilege to make links; the Mac does not
            self.assertTrue((desk / "Hippocampus").is_symlink())
            self.assertTrue(os.access(made / "Contents" / "MacOS" / "Hippocampus", os.X_OK))
        # someone else's app of that name is left alone
        theirs = Path(self.tmp.name) / "other"
        (theirs / "Applications" / "Hippocampus.app" / "Contents" / "MacOS").mkdir(parents=True)
        with mock.patch.object(setup.sys, "platform", "darwin"):
            self.assertEqual(setup.make_launcher(command, theirs).name, "Hippocampus 2.app")

    @unittest.skipUnless(sys.platform == "darwin", "needs macOS")
    def test_mac_app_passes_the_systems_own_check_and_runs(self):
        desk = Path(self.tmp.name) / "realmac"
        desk.mkdir()
        proof = desk / "ran.txt"
        made = setup.make_launcher(["/bin/sh", "-c", f"echo ok > '{proof}'"], desk)
        self.assertEqual(subprocess.run(["plutil", "-lint", str(made / "Contents" / "Info.plist")]).returncode, 0)
        subprocess.run(["open", "-W", str(made)], check=True, timeout=60)      # the way a double-click starts it
        for _ in range(50):
            if proof.exists():
                break
            time.sleep(0.2)
        self.assertEqual(proof.read_text().strip(), "ok")

    def test_openhippo_command_carries_this_copys_command_and_the_app_says_the_same_first_memories(self):
        target = self.home / "skills" / "openhippo" / "SKILL.md"
        self.assertEqual(setup.install_open_command(), "added")
        text = target.read_text(encoding="utf-8")
        self.assertIn(setup.show_command(setup.app_command()), text)
        self.assertNotIn("{command}", text)
        self.assertEqual(setup.install_open_command(), "current")
        app = (Path(setup.__file__).with_name("app.js")).read_text(encoding="utf-8")
        self.assertIn(setup.FIRST_MEMORIES, app)

    def test_window_opens_where_it_was_last_fitted_and_identity_calls_do_nothing_off_windows(self):
        from hippocampus import web, winshell
        data = Path(self.tmp.name) / "data"
        data.mkdir(exist_ok=True)
        (data / "window.json").write_text('{"place": [-11, -45, 2582, 1584], "scale": 1.5}', encoding="utf-8")
        self.assertEqual(web._opening_place(data), ["--window-position=-7,-30", "--window-size=1721,1056"])
        (data / "window.json").write_text("not json", encoding="utf-8")
        if sys.platform != "win32":                           # nothing saved and no Windows calls to make: a plain default
            self.assertEqual(web._opening_place(data), ["--window-position=0,0", "--window-size=1280,800"])
            self.assertFalse(winshell.mark_window(1, "x"))
            self.assertFalse(winshell.mark_shortcut(data / "none.lnk"))

    def test_open_app_tool_starts_the_app_detached(self):
        from hippocampus import server
        calls = []
        said = server.open_app(popen=lambda command, **how: calls.append((command, how)))
        self.assertEqual(calls[0][0], setup.app_command())
        self.assertIs(calls[0][1]["stdout"], subprocess.DEVNULL)
        self.assertIn("8377", said)


class ChatGPTTests(SetupBase):
    def run_setup(self, **kw):
        with mock.patch.object(setup, "make_launcher", lambda: None):
            return setup.setup(self.paths, yes=True, out=self.lines.append, runner=FakeClaude(), **kw)

    def test_for_chatgpt_adds_codex_server_keeps_the_rest_and_a_backup(self):
        config = setup.codex_config()
        config.parent.mkdir(parents=True)
        config.write_text('model = "x"\n\n[mcp_servers.other]\ncommand = "other"\n', encoding="utf-8")
        self.run_setup(clients="chatgpt")
        text = config.read_text(encoding="utf-8")
        self.assertIn('model = "x"', text)
        self.assertIn("[mcp_servers.other]", text)
        self.assertIn("[mcp_servers.hippocampus]", text)
        self.assertTrue(setup.is_this_copy(setup.codex_registered()))
        self.assertTrue(config.with_name("config.toml.bak-hippocampus").is_file())
        self.run_setup(clients="chatgpt")
        self.assertEqual(config.read_text(encoding="utf-8"), text)
        self.assertIn("ChatGPT and Codex: already connected", self.text())

    def test_another_copy_is_replaced_in_place_and_a_stranger_left_alone(self):
        config = setup.codex_config()
        config.parent.mkdir(parents=True)
        config.write_text('[mcp_servers.hippocampus]\ncommand = "python"\nargs = ["/old/hippocampus/run.py", "serve"]\n'
                          '[mcp_servers.hippocampus.env]\nX = "1"\n\n[after]\nkeep = true\n', encoding="utf-8")
        self.run_setup(clients="both")
        text = config.read_text(encoding="utf-8")
        self.assertNotIn("/old/", text)
        self.assertNotIn('X = "1"', text)
        self.assertEqual(text.count("[mcp_servers.hippocampus]"), 1)
        self.assertIn("[after]\nkeep = true", text)
        config.write_text('[mcp_servers.hippocampus]\ncommand = "something-else"\n', encoding="utf-8")
        self.run_setup(clients="chatgpt")
        self.assertIn("left alone", self.text())
        self.assertEqual(config.read_text(encoding="utf-8"), '[mcp_servers.hippocampus]\ncommand = "something-else"\n')

    def test_with_only_codex_installed_it_is_connected_without_asking(self):
        setup.codex_config().parent.mkdir(parents=True)
        asker = setup.Asker(reader=lambda prompt: self.fail(f"asked: {prompt}"))
        asker.auto = False
        with mock.patch.object(setup.shutil, "which", lambda name: None), \
                mock.patch.object(setup, "make_launcher", lambda: None), \
                mock.patch.object(setup.Asker, "confirm", lambda self, q, default=True: False):
            setup.setup(self.paths, out=self.lines.append, asker=asker)
        self.assertIsNotNone(setup.codex_registered())

    def test_both_installed_asks_once_and_yes_defaults_to_claude(self):
        setup.codex_config().parent.mkdir(parents=True)
        self.run_setup()
        self.assertIsNone(setup.codex_registered())
        self.assertIn("setup --for chatgpt", self.text())
        asked = []
        asker = setup.Asker(reader=lambda prompt: asked.append(prompt) or ("1 2" if "1)" in prompt else "n"))
        asker.auto = False
        with mock.patch.object(setup, "make_launcher", lambda: None):
            setup.setup(self.paths, out=self.lines.append, asker=asker, runner=FakeClaude())
        self.assertEqual(sum("1)" in p for p in asked), 1)
        self.assertIsNotNone(setup.codex_registered())

    def test_doctor_reports_codex_only_when_connected(self):
        names = lambda: [name for _, name, _, _ in setup.checks(self.paths, runner=FakeClaude())]
        self.assertNotIn("ChatGPT/Codex", names())
        setup.codex_connect()
        self.assertIn("ChatGPT/Codex", names())


class DesktopTests(SetupBase):
    def config(self, text=None):
        path = Path(self.tmp.name) / "desktop" / "claude_desktop_config.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        if text is not None:
            path.write_text(text, encoding="utf-8")
        return path

    def run_setup(self, **kw):
        with mock.patch.object(setup, "make_launcher", lambda: None):
            return setup.setup(self.paths, yes=True, out=self.lines.append, runner=FakeClaude(), **kw)

    def test_desktop_app_gets_the_server_and_keeps_its_other_settings(self):
        path = self.config('{"mcpServers": {"autocad": {"command": "acad"}}, "preferences": {"sidebarMode": "x"}}')
        self.run_setup(clients="desktop")
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(data["mcpServers"]["autocad"], {"command": "acad"})
        self.assertEqual(data["preferences"], {"sidebarMode": "x"})
        self.assertEqual(data["mcpServers"]["hippocampus"]["args"][-1], "serve")
        self.assertTrue(setup.is_this_copy(setup.desktop_registered()))
        self.assertTrue(path.with_name(path.name + ".bak-hippocampus").is_file())
        before = path.read_text(encoding="utf-8")
        self.run_setup(clients="desktop")
        self.assertEqual(path.read_text(encoding="utf-8"), before)
        self.assertIn("already connected", self.text())

    def test_a_stranger_and_a_broken_file_are_left_alone(self):
        path = self.config('{"mcpServers": {"hippocampus": {"command": "something-else"}}}')
        self.run_setup(clients="desktop")
        self.assertIn("left alone", self.text())
        path.write_text("[1, 2]", encoding="utf-8")
        self.run_setup(clients="desktop")
        self.assertEqual(path.read_text(encoding="utf-8"), "[1, 2]")

    def test_claude_apps_are_the_default_and_chatgpt_is_offered(self):
        self.config()
        setup.codex_config().parent.mkdir(parents=True)
        self.run_setup()
        self.assertIsNotNone(setup.desktop_registered())
        self.assertIsNone(setup.codex_registered())
        self.assertIn("setup --for chatgpt", self.text())

    def test_one_question_lists_only_what_is_installed(self):
        self.config()
        asked = []
        asker = setup.Asker(reader=lambda prompt: asked.append(prompt) or ("2" if "1)" in prompt else "n"))
        asker.auto = False
        with mock.patch.object(setup, "make_launcher", lambda: None), \
                mock.patch.object(setup.shutil, "which", lambda name: None if name == "codex" else f"/fake/bin/{name}"):
            setup.setup(self.paths, out=self.lines.append, asker=asker, runner=FakeClaude())
        menu = [p for p in asked if "1)" in p]
        self.assertEqual(len(menu), 1)
        self.assertNotIn("ChatGPT", menu[0])
        self.assertIsNotNone(setup.desktop_registered())

    def test_unknown_app_name_is_a_clear_message(self):
        self.assertEqual(self.run_setup(clients="claude,gemini"), 2)
        self.assertIn("unknown app 'gemini'", self.text())

    def test_without_claude_code_memories_get_a_plain_folder_the_tools_find(self):
        self.config()
        home = Path(self.tmp.name) / "plain" / "memory"
        no_claude = lambda name: None if name in ("claude", "codex") else f"/fake/bin/{name}"
        with mock.patch.object(setup.shutil, "which", no_claude), \
                mock.patch.object(setup, "standalone_memory_dir", lambda: home), \
                mock.patch.dict(os.environ, {"HIPPOCAMPUS_DATA_DIR": str(self.paths.data_dir)}):
            os.environ.pop("HIPPOCAMPUS_MEMORY_DIR", None)
            self.assertEqual(self.run_setup(clients="desktop"), 0)
            self.assertTrue((home / "MEMORY.md").is_file())
            self.assertIn("Claude Code is not installed", self.text())
            self.assertEqual(config.own_memory_dir(self.paths.data_dir), home)
            # the server the desktop app starts, from whatever folder, uses it
            self.assertEqual(config.load_paths(cwd=Path(self.tmp.name)).memory_dir, home)
            self.lines.clear()
            self.paths = config.load_paths()                 # a second run, as the command loads it, keeps it
            self.run_setup(clients="desktop")
            self.assertIn(f"One shared folder for every project: {home}", self.text())

    def test_with_claude_code_the_folder_is_left_to_it(self):
        self.config()
        self.run_setup(clients="desktop")
        self.assertIsNone(config.own_memory_dir(self.paths.data_dir))
        self.assertNotIn("Claude Code is not installed", self.text())

    def test_finds_the_store_app_folder_on_windows(self):
        local = Path(self.tmp.name) / "local"
        (local / "Claude-Data" / "claude_abc").mkdir(parents=True)
        with mock.patch.dict(os.environ, {"HIPPOCAMPUS_DESKTOP_CONFIG": "", "LOCALAPPDATA": str(local),
                                          "APPDATA": str(Path(self.tmp.name) / "roaming")}), \
                mock.patch.object(setup.sys, "platform", "win32"):
            self.assertEqual(setup.desktop_config(), local / "Claude-Data" / "claude_abc" / "claude_desktop_config.json")


class DoctorTests(SetupBase):
    def states(self, fake):
        return {name: state for state, name, _, _ in setup.checks(self.paths, fake)}

    def test_healthy_setup_passes(self):
        index.refresh_sessions(self.paths, self.db)
        fake = FakeClaude(connected=THIS_COPY)
        self.assertEqual(setup.doctor(self.paths, out=self.lines.append, runner=fake), 0)
        self.assertNotIn("FAIL", self.text())
        self.assertEqual(self.states(fake)["Search tools"], "ok")

    def test_unconnected_tools_fail_with_the_command_to_run(self):
        self.assertEqual(setup.doctor(self.paths, out=self.lines.append, runner=FakeClaude()), 1)
        self.assertIn("claude mcp add --scope user hippocampus --", self.text())

    def test_connection_to_a_moved_copy_is_caught(self):
        gone = str(Path(self.tmp.name) / "old-hippocampus" / "run.py")
        found = {name: (state, detail) for state, name, detail, _ in setup.checks(self.paths, FakeClaude(connected=gone))}
        self.assertEqual(found["Search tools"], ("fail", "connected to a copy that no longer exists"))

    def test_other_states_of_the_connection(self):
        elsewhere = Path(self.tmp.name) / "hippocampus-two"
        elsewhere.mkdir()
        (elsewhere / "run.py").write_text("", encoding="utf-8")
        self.assertEqual(self.states(FakeClaude(connected=str(elsewhere / "run.py")))["Search tools"], "warn")
        foreign = FakeClaude(connected="x")
        foreign.connected = "--token SECRET123 something-else"
        self.assertEqual(self.states(foreign)["Search tools"], "fail")
        setup.doctor(self.paths, out=self.lines.append, runner=foreign)
        self.assertNotIn("SECRET123", self.text())                       # never echo a registered command
        with mock.patch.object(setup, "_server_answers", lambda: False):
            self.assertEqual(self.states(FakeClaude(connected=THIS_COPY))["Search tools"], "fail")

    def test_damaged_exclusions_and_long_memory_index_are_reported(self):
        self.paths.exclude_file.write_text("{oops", encoding="utf-8")
        self.paths.index_file.write_text("\n".join(f"- [n{n}](n{n}.md)" for n in range(230)) + "\n", encoding="utf-8")
        states = self.states(FakeClaude(connected=THIS_COPY))
        self.assertEqual((states["Exclusions"], states["MEMORY.md"]), ("fail", "warn"))

    def test_missing_memory_folder_is_a_note_not_a_failure(self):
        from hippocampus.config import Paths
        empty = Paths(memory_dir=Path(self.tmp.name) / "nowhere", projects_dir=self.paths.projects_dir,
                      data_dir=Path(self.tmp.name) / "fresh-data")
        states = {name: state for state, name, _, _ in setup.checks(empty, FakeClaude(connected=THIS_COPY))}
        self.assertEqual((states["Memory folder"], states["Index"]), ("warn", "warn"))


if __name__ == "__main__":
    unittest.main()
