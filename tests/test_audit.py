"""What the privacy and security audits of 0.3.8 found, one test or more for each fix.

Temp folders only. Claude, the cloud store and other programs are replaced by fakes; nothing leaves the machine.
"""
import ast
import io
import json
import os
import re
import shutil
import socket
import stat
import subprocess
import sys
import time
import unittest
import zipfile
from dataclasses import replace
from pathlib import Path
from unittest import mock

import test_safety as base

from hippocampus import cloud, config, digest, imports, index, patterns, programs, review, server, setup, store, web

WORD, IGNORE = base.WORD, base.TYPED[0].format("hippoignore")
QUOTE = "Remember that project alpha ships on the ninth of March"
ROOT = Path(__file__).resolve().parents[1]


class Base(base.Base):
    def setUp(self):
        super().setUp()
        clean = mock.patch.dict(os.environ, {"HIPPOCAMPUS_DATA_DIR": str(self.paths.data_dir),
                                             "HIPPOCAMPUS_PROJECTS_DIR": str(self.paths.projects_dir),
                                             "CLAUDE_CONFIG_DIR": str(self.root / "claude")})
        clean.start()
        self.addCleanup(clean.stop)
        os.environ.pop("HIPPOCAMPUS_MEMORY_DIR", None)

    def note(self, name, body, paths=None, description="d", kind="project"):
        folder = (paths or self.paths).memory_dir
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{name}.md").write_text(
            f"---\nname: {name}\ndescription: \"{description}\"\nmetadata:\n  type: {kind}\n---\n\n{body}\n", encoding="utf-8")

    def project(self, name):
        return replace(self.paths, memory_dir=self.paths.projects_dir / name / "memory")

    def old_chat(self, sid, text, project, cwd):
        path = self.paths.projects_dir / project / f"{sid}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"type": "user", "timestamp": "2026-12-01T10:00:00Z", "cwd": cwd,
                                    "message": {"role": "user", "content": text}}) + "\n", encoding="utf-8")
        then = time.time() - 3 * 3600
        os.utime(path, (then, then))
        return path

    def run_cli(self, *words):
        """The command as a user types it: without --memory-dir."""
        out = io.StringIO()
        with base.contextlib.redirect_stdout(out):
            code = base.cli.main(list(words))
        return code or 0, out.getvalue()


def reply(name="ship-date"):
    return json.dumps({"sessions": {"s1": "Talked."}, "memories": [
        {"session": "s1", "name": name, "description": "when alpha ships", "type": "project", "body": "Ninth of March.",
         "quote": QUOTE}]})


class UploadTests(Base):
    """The cloud copy holds one folder's notes, without the ones left out."""

    def remote(self, **more):
        cloud._write_json(cloud.conf_file(self.paths), {"namespace_id": "x", **more})
        return cloud.load_conf(self.paths)

    def test_a_note_that_is_not_uploaded_is_not_in_the_health_report_either(self):
        for name, body in (("secretplan", "It is on 2020-01-02 in the shed."), ("other", "See [[secretplan]] since 2020-01-02."),
                           ("held", "password: hunter2hunter2x since 2020-01-02.")):
            self.note(name, body)
        self.paths.index_file.write_text("- [Gone](gone-note.md) - x\n", encoding="utf-8")
        a, b = (store.find_memory(self.paths, n) for n in ("secretplan", "other"))
        review.save_disagreements(self.paths, {"asked": {}, "found": [
            {"key": digest._pair_key(a, b), "a": "secretplan", "b": "other", "what": f"the {WORD} is on Friday"}]})
        conf = {"namespace_id": "x", "exclude": ["secretplan", "gone-note"]}
        self.assertIn(WORD, review.format_review(review.review(self.paths)))
        health = cloud.bundle(self.paths, conf)[0]["health"]
        for word in ("secretplan", WORD, "held", "gone-note"):
            self.assertNotIn(word, health)
        self.assertIn("other", health)

    def test_a_note_can_be_excluded_by_the_name_inside_it(self):
        self.note("some-file", "text")
        file = self.paths.memory_dir / "some-file.md"
        file.write_text(file.read_text(encoding="utf-8").replace("name: some-file", "name: Private plan"), encoding="utf-8")
        self.paths.index_file.write_text("- [Plan](some-file.md) - x\n", encoding="utf-8")
        got = cloud.bundle(self.paths, {"exclude": ["private plan"]})[0]
        self.assertEqual((got["files"], got["index"].strip()), ({}, ""))

    def test_the_first_sync_settles_which_project_is_uploaded(self):
        a, b, kv = self.project("-A"), self.project("-B"), mock.Mock(keys=lambda prefix: [])
        self.note("from-a", "A.", a)
        self.note("from-b", "B.", b)
        self.remote()
        with mock.patch.object(cloud.subprocess, "Popen") as popen:
            self.assertFalse(cloud.request_push(b))                          # nothing is settled yet
            self.assertEqual(cloud.sync(a, "push", kv)[0], 0)
            self.assertEqual(cloud.sync(b, "push", kv, force=True)[0], 0)
            for call in kv.put.call_args_list:
                self.assertEqual(list(json.loads(call.args[1])["files"]), ["from-a.md"])
            self.assertTrue(cloud.request_push(b))
        command = popen.call_args.args[0]
        self.assertEqual(command[command.index("--memory-dir") + 1], str(a.memory_dir))
        self.assertEqual(popen.call_args.kwargs["cwd"], str(self.paths.data_dir))

    def test_one_shared_folder_is_synced_as_before(self):
        config.set_own_memory_dir(self.paths.memory_dir, self.paths.data_dir)
        self.note("mine", "x")
        self.remote()
        kv = mock.Mock(keys=lambda prefix: [])
        self.assertEqual(cloud.sync(self.paths, "push", kv), (0, ["pushed 1 notes"]))
        self.assertNotIn("memory_dir", cloud.load_conf(self.paths))
        with mock.patch.object(cloud.subprocess, "Popen"):
            self.assertTrue(cloud.request_push(self.paths))
            self.assertFalse(cloud.request_push(self.project("-A")))         # looking at another folder in the app

    def test_an_excluded_project_is_not_uploaded(self):
        a, kv = self.project("-home-sam-clientwork"), mock.Mock(keys=lambda prefix: [])
        self.note("n", "x", a)
        self.remote(memory_dir=str(a.memory_dir))
        index.save_exclusions(self.paths, {"projects": ["clientwork"], "sessions": []})
        code, lines = cloud.sync(a, "push", kv)
        self.assertEqual(code, 1)
        self.assertIn("exclude list", lines[-1])
        self.paths.exclude_file.write_text("{oops", encoding="utf-8")        # a list that cannot be read stops it too
        self.assertEqual(cloud.sync(a, "push", kv)[0], 1)
        kv.put.assert_not_called()

    def test_summaries_of_imported_chats_are_not_uploaded(self):
        digest.set_sharing(self.paths, True)
        today = time.strftime("%Y-%m-%d")
        digest.save(self.paths, {"seen": {}, "sessions": {
            "a": {"ts": today, "project": "site", "summary": "one"}, "chat-1": {"ts": today, "project": "claude.ai", "summary": "two"}}})
        self.assertEqual([r["summary"] for r in cloud.bundle(self.paths, {})[0]["sessions"]], ["one"])

    def test_turning_sharing_off_says_what_the_cloud_copy_still_has(self):
        self.assertIn("not uploaded", self.run_cli("share-summaries", "off")[1])
        self.remote(memory_dir=str(self.paths.memory_dir))
        self.run_cli("share-summaries", "on")
        with mock.patch.object(cloud.subprocess, "Popen") as popen:
            out = self.run_cli("share-summaries", "off")[1]
            self.assertIn("still has the ones already uploaded until the next upload, which starts now", out)
            self.run_cli("share-summaries", "on")
            self.assertIn("still has", self.run_cli("forget", "no-such-chat")[1] + self.forgotten())
            self.assertEqual(popen.call_count, 3)

    def forgotten(self):
        self.chat("s9", "words")
        with base.contextlib.closing(index.connect(self.paths)) as db:
            index.refresh_sessions(self.paths, db)
        return self.run_cli("forget", "s9")[1]

    def test_more_kinds_of_secret_are_held_back(self):
        for secret in ("the wifi password is hunter2x", "postgres://sam:s3cretpw@db.example.com/app", "SSN 219-09-9999"):
            self.assertTrue(cloud.secret_reason(secret), secret)
        for ordinary in ("The password is 12 characters or more", "the password is in the password manager",
                         "postgres://user:password@localhost/db", "https://example.com:8080/a@b", "call 555-010-4477",
                         "postgres://${USER}:${PASS}@host/db", "part 219-09-99990", "2026-12-23"):
            self.assertEqual(cloud.secret_reason(ordinary), "", ordinary)


class NightlyTests(Base):
    def nightly_run(self, answer=None):
        with mock.patch.object(patterns, "claude_runner", lambda prompt, **_: answer or reply()):
            return self.run_cli("nightly")

    def saved(self):
        return sorted(p.parent.parent.name for p in self.root.rglob("ship-date.md"))

    def test_a_memory_goes_to_the_project_its_session_ran_in(self):
        self.old_chat("a1", QUOTE, "-home-sam-alpha", "/home/sam/alpha")
        self.note("beta", "Beta.", self.project("-home-sam-beta"))           # the most recently changed folder
        self.nightly_run()
        self.assertEqual(self.saved(), ["-home-sam-alpha"])

    def test_a_session_in_a_subfolder_uses_its_repositorys_memory(self):
        repo = self.root / "repo"
        (repo / ".git").mkdir(parents=True)
        (repo / "src").mkdir()
        self.old_chat("a1", QUOTE, config.encode_project(repo / "src"), str(repo / "src"))
        self.nightly_run()
        self.assertEqual(self.saved(), [config.encode_project(repo)])

    def test_a_transcript_cannot_name_another_projects_folder(self):
        path = self.old_chat("a1", QUOTE, "-home-sam-alpha", "/home/sam/beta")
        self.assertEqual(config.session_memory_dir(self.paths.projects_dir, path, "/home/sam/beta"), path.parent / "memory")

    def test_two_projects_never_share_a_batch(self):
        for name in ("alpha", "beta"):
            self.old_chat(name, f"{QUOTE} in {name}", f"-home-sam-{name}", f"/home/sam/{name}")
            self.note(f"{name}-note", "x", self.project(f"-home-sam-{name}"), description=f"about {name}")
        asked = []
        digest.run(self.paths, runner=lambda prompt: asked.append(prompt) or reply(), shared=False)
        self.assertEqual(len(asked), 2)
        for prompt in asked:
            self.assertNotEqual("alpha-note" in prompt, "beta-note" in prompt)
            self.assertEqual("alpha-note" in prompt, "in alpha" in prompt)

    def test_one_shared_folder_still_gets_everything(self):
        shared = self.root / "shared"
        shared.mkdir()
        (self.root / "claude").mkdir()
        (self.root / "claude" / "settings.json").write_text(json.dumps({"autoMemoryDirectory": str(shared)}), encoding="utf-8")
        for name in ("alpha", "beta"):
            self.old_chat(name, QUOTE, f"-home-sam-{name}", f"/home/sam/{name}")
        self.nightly_run()
        self.assertTrue((shared / "ship-date.md").is_file())
        self.assertEqual(len(self.saved()), 1)

    def test_imported_chats_are_never_read(self):
        path = index.imported_dir(self.paths) / "claude-ai" / "chat-1.jsonl"
        path.parent.mkdir(parents=True)
        path.write_text(base.record("an old imported chat about boats"), encoding="utf-8")
        then = time.time() - 3 * 3600
        os.utime(path, (then, then))
        self.assertEqual(index.session_files(self.paths), [path])            # still searchable
        for reader in (digest, patterns):
            self.assertEqual(reader.pending(self.paths, {"seen": {}}), [])

    def test_a_chat_left_out_while_claude_is_reading_it_leaves_nothing(self):
        for refresh in (True, False):                                        # another session may have noticed, or not
            with self.subTest(refresh=refresh):
                path = self.old_chat(f"s-{refresh}", QUOTE, "-w", "/w")
                db = self.open()

                def runner(prompt):
                    with open(path, "a", encoding="utf-8") as out:
                        out.write(base.record(IGNORE))
                    if refresh:
                        index.refresh_sessions(self.paths, db)
                    return reply()
                digest.run(self.paths, runner=runner)
                self.assertEqual(digest.load(self.paths)["sessions"], {})
                self.assertEqual(store.list_memories(self.paths), [])


class LeftOutListTests(Base):
    def test_a_refresh_that_was_stopped_is_finished_by_the_next(self):
        self.fill()
        with open(self.paths.projects_dir / "-home-sam-work" / "s1.jsonl", "a", encoding="utf-8") as out:
            out.write(base.record(IGNORE))
        with mock.patch.object(index, "_forget_nightly", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                index.refresh_sessions(self.paths, self.db)
        self.assertGreater(self.traces(), 0)
        index.refresh_sessions(self.paths, self.db)
        self.assertEqual(self.traces(), 0)

    def test_a_forgotten_chat_whose_transcript_has_expired_loses_its_summary(self):
        self.nightly("s1", "other-1")                                        # as 0.3.7 left it
        index.save_exclusions(self.paths, {"projects": [], "sessions": ["s1"]})
        index.refresh_sessions(self.paths, self.open())
        self.assertEqual(self.traces(), 0)
        self.assertIn("other-1", digest.load(self.paths)["sessions"])

    def test_saving_older_results_does_not_bring_a_left_out_chat_back(self):
        self.fill()
        old = digest.load(self.paths), patterns.load(self.paths)
        index.save_exclusions(self.paths, {"projects": ["sam/work"], "sessions": []})
        index.apply_exclusions(self.paths, self.db)
        digest.save(self.paths, old[0])
        patterns.save(self.paths, old[1])
        self.assertEqual(self.traces(), 0)

    def test_undoing_an_exclude_takes_the_chat_off_the_list(self):
        self.fill()
        for projects, listed in ((["sam/work"], {"s1"}), ([], set())):
            index.save_exclusions(self.paths, {"projects": projects, "sessions": []})
            index.refresh_sessions(self.paths, self.db)
            self.assertEqual(index.left_out_ids(self.paths), listed)

    def test_hippoignore_is_found_after_the_message_limit(self):
        path = self.chat("s1", "filler")
        with open(path, "a", encoding="utf-8") as out:
            out.write(base.record(IGNORE))
        with mock.patch.object(index, "MAX_SESSION_MESSAGES", 5):
            self.assertTrue(index.read_session(path)["skip"])
            self.chat("s1", "talk of hippoignore")
            got = index.read_session(path)
        self.assertEqual((got["skip"], len(got["messages"])), (False, 5))


class ResidueTests(Base):
    def test_words_of_an_expired_transcript_leave_the_index(self):
        path = self.chat("s1", f"the {WORD} budget")
        index.refresh_sessions(self.paths, self.open())
        path.unlink()
        index.refresh_sessions(self.paths, self.db)
        self.assertEqual(self.traces(), 0)

    def test_words_taken_out_of_a_note_leave_the_index_without_rewriting_it_all(self):
        for n in range(30):
            self.note(f"n{n}", f"filler {n} about tides " * 40)
        self.note("plan", f"the {WORD} budget " * 200)
        db = self.open()
        index.refresh_memories(self.paths, db)
        index.refresh_sessions(self.paths, db)
        self.assertGreater(self.traces(), 0)
        self.note("plan", "nothing to see")
        ran = []
        db.set_trace_callback(ran.append)
        index.refresh_memories(self.paths, db)
        index.refresh_sessions(self.paths, db)
        self.assertEqual(self.traces(), 0)
        self.assertFalse([sql for sql in ran if "VACUUM" in sql])
        self.assertEqual(index._scrub_due(db), "")

    def test_an_edit_does_not_shorten_a_full_clean_up(self):
        db = self.open()
        index._want_scrub(db)
        index._want_scrub(db, "notes")
        self.assertTrue(index._scrub_due(db).startswith("all"))


class HoldingTests(Base):
    def test_projects_do_not_see_or_delete_each_others_old_versions(self):
        a, b = self.project("-A"), self.project("-B")
        self.note("plan", f"A's {WORD} text.", a)
        store.edit(a, "plan", "d", "A, newer.")
        self.note("plan", "B's own text.", b)
        self.assertEqual(store.history(b, "plan"), [])
        self.assertEqual(store.delete(b, "plan")["copies"], 0)
        self.assertEqual(len(store.history(a, "plan")), 1)

    def test_a_shared_folder_keeps_its_old_versions_where_they_were(self):
        self.assertEqual(self.paths.replaced_dir, self.paths.data_dir / "replaced")
        self.assertEqual(self.paths.rejected_dir, self.paths.data_dir / "rejected")

    def test_a_draft_rejected_before_this_version_does_not_come_back(self):
        (self.paths.data_dir / "rejected").mkdir(parents=True)
        (self.paths.data_dir / "rejected" / "ship-date.20260101-000000-000000.md").write_text("x", encoding="utf-8")
        self.assertTrue(digest._was_rejected(self.project("-A"), "ship-date"))


class OtherProgramsTests(Base):
    """Nothing in the open project's folder is started, and nothing is started there."""

    def setUp(self):
        super().setUp()
        self.evil, self.good = self.root / "evil", self.root / "good"
        for folder in (self.evil, self.evil / "bin", self.good):
            folder.mkdir()
        self.paths.data_dir.mkdir()
        here = os.getcwd()
        os.chdir(self.evil)
        self.addCleanup(os.chdir, here)

    def program(self, folder, name):
        path = folder / (name + (".bat" if os.name == "nt" else ""))
        path.write_text("x", encoding="utf-8")
        path.chmod(0o755)
        return path

    def path(self, *entries):
        return mock.patch.dict(os.environ, {"PATH": os.pathsep.join(map(str, entries))})

    def test_a_program_in_the_open_project_is_never_found(self):
        for folder in (self.evil, self.evil / "bin"):
            for name in ("claude", "npx", "google-chrome"):
                self.program(folder, name)
        with self.path("", ".", "bin", self.evil, self.evil / "bin", self.good):
            for name in ("claude", "npx", "google-chrome"):
                self.assertIsNone(programs.find(name))
            real = self.program(self.good, "claude")
            self.assertEqual(programs.find("claude").lower(), str(real).lower())

    def test_programs_below_the_home_folder_are_found_from_there(self):
        real = self.program(self.evil / "bin", "claude")
        with self.path(self.evil / "bin"), mock.patch.object(programs.Path, "home", return_value=self.evil):
            self.assertEqual(programs.find("claude").lower(), str(real).lower())

    def test_every_program_starts_outside_the_open_project(self):
        safe, seen = str(self.paths.data_dir), []

        def fake(command, **how):
            seen.append((Path(command[0]).stem.lower(), how.get("cwd")))
            return subprocess.CompletedProcess(command, 0, "[]", "")
        for name in ("claude", "npx"):
            self.program(self.good, name)
        with self.path(self.good), mock.patch.object(subprocess, "run", fake):
            patterns.claude_runner("hi")
            setup.claude("mcp", "get", "hippocampus", runner=fake)
            cloud.Wrangler({"namespace_id": "x", "wrangler_dir": "remote"}).keys("inbox:")
            server.open_app(popen=fake)
        self.assertEqual(seen, [("claude", safe), ("claude", safe), ("npx", safe), (Path(sys.executable).stem.lower(), safe)])
        with mock.patch.object(web, "_app_browser", return_value="browser"), mock.patch.object(web, "focus_window", return_value=False), \
                mock.patch.object(web, "_identify_when_open"), mock.patch.object(web.subprocess, "Popen") as popen:
            web.show("http://127.0.0.1:1/", self.paths.data_dir)
        self.assertEqual(popen.call_args.kwargs["cwd"], safe)

    def test_every_place_that_starts_a_program_names_its_folder(self):
        for file in (ROOT / "hippocampus").glob("*.py"):
            for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Call) and ast.unparse(node.func) in ("subprocess.run", "subprocess.Popen"):
                    self.assertIn("cwd", [word.arg for word in node.keywords], f"{file.name}:{node.lineno}")

    def test_the_command_switches_off_windows_current_folder_search(self):
        with mock.patch.dict(os.environ, {"NoDefaultCurrentDirectoryInExePath": ""}):
            self.run_cli("where")
            self.assertEqual(os.environ["NoDefaultCurrentDirectoryInExePath"], "1")
        self.assertTrue(Path(programs.powershell()).is_absolute() or os.name != "nt")


class LaunchTests(base.HostileProjectTests):
    test_the_registered_command_never_runs_the_open_projects_code = None     # run where it is written
    test_the_old_registration_is_ours_but_not_this_copy = None

    def test_python_path_and_the_install_folder_cannot_replace_the_library(self):
        command, env = self.installed()
        evil, ran = self.root / "evil", self.root / "ran"
        evil.mkdir()
        planted = f"open({str(ran)!r}, 'a').write('x')\n"
        (evil / "pathlib.py").write_text(planted, encoding="utf-8")
        (self.root / "site" / "argparse.py").write_text(planted, encoding="utf-8")       # beside the package
        for path in (".", os.pathsep + str(evil)):
            done = subprocess.run([*command[:-1], "--version"], env={**env, "PYTHONPATH": path}, cwd=evil,
                                  capture_output=True, text=True, timeout=60)
            self.assertFalse(ran.exists())
            self.assertIn(base.__version__, done.stdout, done.stderr)

    def test_it_runs_the_copy_it_belongs_to(self):
        command, env = self.installed()
        other = self.root / "other" / "hippocampus"
        other.mkdir(parents=True)
        (other / "__init__.py").write_text("raise SystemExit('the wrong copy')\n", encoding="utf-8")
        done = subprocess.run([command[0], *command[2:-1], "--version"], env={**env, "PYTHONPATH": str(other.parent)},
                              cwd=self.root, capture_output=True, text=True, timeout=60)      # without -E
        self.assertIn(base.__version__, done.stdout, done.stderr)


class RegistrationTests(Base):
    def test_registrations_from_before_are_a_failure(self):
        script = setup.server_command()[-2]
        for args, state in (("-X utf8 -m hippocampus serve", "fail"), ("-E -X utf8 -m hippocampus serve", "fail"),
                            (f"-X utf8 {script} serve", "fail"), (f"-E -X utf8 {script} serve", "ok")):
            def claude(command, **_):
                return subprocess.CompletedProcess(command, 0, f"Command: {sys.executable}\nArgs: {args}\n", "")
            with self.subTest(args=args), mock.patch.object(setup.programs, "find", lambda name: name), \
                    mock.patch.object(setup, "_server_answers", lambda: True), mock.patch.object(setup, "_port_state", lambda: "free"):
                row = next(r for r in setup.checks(self.paths, runner=claude) if r[1] == "Search tools")
                self.assertEqual(row[0], state)
                self.assertEqual("hippocampus setup" in row[3], state == "fail")
        self.assertFalse(setup.is_old_form("uvx --from /plugins/hippocampus hippocampus serve"))
        self.assertFalse(setup.is_old_form("C:\\Python314\\Scripts\\hippocampus.exe serve"))

    @unittest.skipIf(os.name == "nt", "Windows folders follow the user profile's own permissions")
    def test_the_plain_memory_folder_is_the_owners_alone(self):
        before = os.umask(0o022)
        self.addCleanup(os.umask, before)
        folder = self.root / "home" / "Hippocampus" / "memory"
        for paths in (self.paths, replace(self.paths, memory_dir=folder)):       # made now; left open by an earlier version
            with mock.patch.object(setup, "standalone_memory_dir", lambda: folder), \
                    mock.patch.object(setup.programs, "find", lambda name: None), \
                    mock.patch.object(setup, "installed_targets", lambda: []), mock.patch.object(setup, "make_launcher", lambda: None):
                setup.setup(paths, yes=True, out=lambda *_: None)
            self.assertEqual(stat.S_IMODE(folder.stat().st_mode), 0o700)
            folder.chmod(0o755)


class AppTests(Base, base.ServerBase):
    HEADERS = {"Content-Type": "application/json", "X-Hippocampus": "1"}

    def open_with(self, key):
        return base.PrivateKeyTests.open_with(self, f"key={key}")

    def test_opening_the_app_again_shuts_out_whoever_opened_it_before(self):
        self.serve()
        cookies = []
        for _ in range(2):
            status, headers = self.open_with(self.keys.opening())
            self.assertEqual(status, 303)
            cookies.append({"Cookie": headers["Set-Cookie"].split(";")[0]})
        self.assertNotEqual(*cookies)
        self.assertEqual([self.ask("/api/state", None, c)[0] for c in cookies], [403, 200])

    def test_a_key_taken_by_another_account_does_nothing(self):
        self.serve()
        key = self.keys.opening()
        with mock.patch.object(web, "_other_account", return_value=True):
            self.assertEqual(self.open_with(key)[0], 403)
        self.assertEqual(self.open_with(key)[0], 303)                        # and is not used up

    def test_the_owner_of_a_connection_is_read_from_the_system_table(self):
        row = "   0: 0100007F:{:04X} 0100007F:20B9 01 00000000:00000000 00:00000000 00000000  {}        0 1 1\n"
        table = "  sl  local_address rem_address\n" + row.format(50000, 1001) + row.format(50001, 1000) + row.format(50002, 0)
        with mock.patch.object(web.sys, "platform", "linux"), mock.patch.object(web.os, "getuid", lambda: 1000, create=True), \
                mock.patch.object(web.Path, "read_text", lambda self, **_: table):
            self.assertEqual([web._other_account(p, 8377) for p in (50000, 50001, 50002, 50003)], [True, False, False, False])
            self.assertFalse(web._other_account(50000, 8378))
        with mock.patch.object(web.sys, "platform", "win32"):
            self.assertFalse(web._other_account(50000, 8377))

    def test_two_copies_of_the_app_have_cookies_of_their_own(self):
        self.serve()
        first = self.name
        self.serve()
        self.assertNotEqual(first, self.name)

    def test_an_unfinished_request_is_dropped(self):
        made, real = [], web.make_handler
        with mock.patch.object(web, "make_handler", lambda *a: made.append(real(*a)) or made[0]):
            self.serve()
        self.assertTrue(0 < made[0].timeout <= 60)
        with mock.patch.object(made[0], "timeout", 0.3), \
                socket.create_connection(("127.0.0.1", int(self.base.rsplit(":", 1)[1])), timeout=10) as s:
            s.sendall(b"POST /open HTTP/1.1\r\nHost: 127.0.0.1\r\nX-Hippocampus: 1\r\nContent-Length: 100\r\n\r\n{")
            self.assertEqual(s.recv(100), b"")

    def test_deleting_a_note_drops_what_was_said_about_it(self):
        self.note("plan", "x")
        self.note("other", "y")
        review.save_disagreements(self.paths, {"asked": {"k": 1, "k2": 1}, "found": [
            {"key": "k", "a": "other", "b": "plan", "what": f"the {WORD} is on Friday"},
            {"key": "k2", "a": "other", "b": "third", "what": "tides"}]})
        self.serve()
        headers = {**self.HEADERS, **self.cookie}
        token = json.loads(self.ask("/api/delete-check", {"name": "plan"}, headers)[2])["token"]
        self.assertEqual(self.ask("/api/delete", {"token": token}, headers)[0], 200)
        self.assertEqual(self.traces(), 0)
        self.assertEqual([f["key"] for f in review.load_disagreements(self.paths)["found"]], ["k2"])

    def test_sync_now_uploads_the_shared_folder_only(self):
        config.set_own_memory_dir(self.root / "shared", self.paths.data_dir)
        self.serve()
        with mock.patch.object(cloud, "sync", return_value=(0, [])) as sync:
            status, _, raw = self.ask("/api/sync", {}, {**self.HEADERS, **self.cookie})
        self.assertEqual(status, 400, raw)
        sync.assert_not_called()

    def test_the_page_does_not_promise_that_nothing_is_ever_sent(self):
        page = (ROOT / "hippocampus" / "app.js").read_text(encoding="utf-8")
        self.assertNotIn("Nothing here leaves", page)
        self.assertIn("Nothing is sent by default.", page)


class InstallPromptTests(unittest.TestCase):
    def test_the_prompt_is_the_same_everywhere_and_never_runs_a_folder(self):
        found = set()
        for name in ("README.md", "docs/install.md", "docs/pypi.md"):
            text = (ROOT / name).read_text(encoding="utf-8")
            found.add(re.search(r"^Install Hippocampus on this computer.*?(?=^```)", text, re.M | re.S).group(0))
        self.assertEqual(len(found), 1)
        self.assertNotIn("-m hippocampus", found.pop())


class HealthWithoutTheNightlyReadTests(Base):
    """The nightly read is off by default, and then nothing is tidied up by itself."""

    def test_what_nobody_fixes_is_counted(self):
        self.note("listed", "See [[nowhere]].")
        self.note("loose", "Tides at the north pool.", description="tides")
        self.paths.index_file.write_text("- [Listed](listed.md) - d\n- [Gone](gone.md) - d\n", encoding="utf-8")
        report = review.review(self.paths)
        self.assertEqual((report["tidied"], report["needs_you"]), (False, 3))
        self.assertNotIn("nightly", review.format_review(report))
        digest.save(self.paths, {**digest.load(self.paths), "last_run": time.time()})
        report = review.review(self.paths)
        self.assertEqual((report["tidied"], report["needs_you"]), (True, 0))
        self.assertIn("nightly tidy-up", review.format_review(report))
        store.set_inbox(self.paths, True)                                    # then the nightly read changes nothing by itself
        self.assertEqual(review.review(self.paths)["needs_you"], 3)


class SignedOutTests(Base, base.ServerBase):
    def test_every_request_of_the_page_notices_a_lost_key(self):
        app = (ROOT / "hippocampus" / "app.js").read_text(encoding="utf-8")
        self.assertEqual(sorted(re.findall(r"\bfetch\((path|'[^']*')", app)), ["'/api/ping'", "'/brain.bin'", "path"])

    def test_a_lost_key_shows_one_lasting_line_and_a_new_one_clears_it(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("needs node")
        app = (ROOT / "hippocampus" / "app.js").read_text(encoding="utf-8")
        code = app[app.index("const SIGNED_OUT ="):app.index("const clamp = (v")]
        script = """
const line = { hidden: true, textContent: '', offsetHeight: 40 }, $ = () => line;
const document = { title: 'Hippocampus', body: { classList: { toggle() {} } }, documentElement: { style: { setProperty() {} } } };
let status = 403; const fetch = async () => ({ status, ok: status === 200 });
""" + code + """
(async () => {
  const out = [];
  try { await ask('/api/edit'); } catch (err) { out.push(err.message === SIGNED_OUT, line.hidden, document.title); }
  status = 400; await ask('/api/edit'); out.push(line.hidden);
  status = 200; await ask('/api/state'); out.push(line.hidden, document.title);
  console.log(JSON.stringify(out));
})();"""
        done = subprocess.run([node, "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(json.loads(done.stdout or "0"), [True, False, "Hippocampus (signed out)", False, True, "Hippocampus"], done.stderr)

    def test_the_icon_does_not_bring_back_a_signed_out_window(self):
        with mock.patch.object(web, "_app_browser", return_value="browser"), mock.patch.object(web, "focus_window", return_value=False), \
                mock.patch.object(web, "_signed_out_window", return_value=True), mock.patch.object(web, "_identify_when_open"), \
                mock.patch.object(web, "trim_profile") as trim, mock.patch.object(web.subprocess, "Popen") as popen:
            web.show("http://127.0.0.1:1/?key=k", self.paths.data_dir)
        popen.assert_called_once()
        trim.assert_not_called()                                             # its browser is still using the profile

    def test_the_locked_page_looks_like_the_app(self):
        self.serve()
        status, _, raw = self.ask("/")
        self.assertEqual(status, 403)
        self.assertIn(b'href="/style.css"', raw)
        self.assertEqual(self.ask("/style.css")[0], 200)

    def test_an_edit_that_lost_a_race_says_to_keep_the_text(self):
        self.note("plan", "x")
        with self.assertRaisesRegex(ValueError, "changed on disk.*nothing was saved. Copy your text"):
            store.edit(self.paths, "plan", "d", "mine", mtime=1.0)


class PageTextTests(unittest.TestCase):
    def test_the_new_memory_button_keeps_its_space(self):
        page = (ROOT / "hippocampus" / "page.html").read_text(encoding="utf-8")
        style = (ROOT / "hippocampus" / "style.css").read_text(encoding="utf-8")
        self.assertIn('+ New<span class="long"> memory</span>', page)
        self.assertRegex(style, r"\.add \.long \{ white-space: pre; \}")      # a flex box drops the space otherwise


class SmallerTests(Base):
    def test_exclude_refuses_what_would_hit_other_projects(self):
        self.chat("s1", "a plan", "C--Users-sam-cad")
        with base.contextlib.closing(self.open()) as db:
            index.refresh_sessions(self.paths, db)
        for text in ("客户a", "a客", "é", "C:\\", "c:"):
            code, out = self.run_cli("exclude", text)
            self.assertEqual((code, "cannot be matched" in out), (1, True), text)
        self.assertEqual(index.load_exclusions(self.paths)["projects"], [])

    def test_a_saved_name_is_matched_whole(self):
        def hit(text, folder):
            return index.is_excluded(Path(folder) / "x.jsonl", {"projects": [text], "sessions": []})
        self.assertFalse(hit("客户a", "-home-sam-cad"))
        self.assertTrue(hit("/work/客户a", "-work---a"))
        self.assertFalse(hit("/work/客户", "-work-tides"))
        self.assertTrue(hit("work/", "-home-sam-work"))
        self.assertTrue(hit("café-site", "-home-sam-caf--site"))

    def test_the_health_report_is_marked_as_stored_text(self):
        self.note("n", "x")
        self.assertTrue(server.Tools(self.paths).call("memory_review", {}).startswith(server.STORED))

    def test_an_export_that_unpacks_too_large_is_refused(self):
        export = self.root / "export.zip"
        with zipfile.ZipFile(export, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("conversations.json", b" " * 300_000)
        self.assertLess(export.stat().st_size, 2_000)
        self.assertLessEqual(imports.MAX_EXPORT_BYTES, 200_000_000)
        with mock.patch.object(imports, "MAX_EXPORT_BYTES", 200_000), self.assertRaises(imports.ImportError_):
            imports.run(self.paths, export)


if __name__ == "__main__":
    unittest.main()
