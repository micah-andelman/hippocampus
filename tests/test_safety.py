"""What must stay out stays out: left-out chats, forgotten text, other projects' code, other sites."""
import contextlib
import io
import json
import os
import re
import socket
import sqlite3
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from shutil import copytree, ignore_patterns
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from hippocampus import __main__ as cli, __version__, config, digest, index, patterns, setup, web  # noqa: E402
from hippocampus.config import Paths, encode_project  # noqa: E402
from hippocampus.web import make_server  # noqa: E402

WORD = "zebracorn"
# as Claude Code 2.1.356 writes a typed command, and the other way round
TYPED = ("<command-message>{0}</command-message>\n<command-name>/{0}</command-name>",
         "<command-name>/{0}</command-name>\n            <command-message>{0}</command-message>")
NAMES = ("hippoignore", "hippocampus:hippoignore")


def record(text, kind="user"):
    return json.dumps({"type": kind, "timestamp": "2026-12-01T10:00:00Z", "cwd": "/home/sam/work",
                       "message": {"role": kind, "content": text}}) + "\n"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.paths = Paths(self.root / "memory", self.root / "projects", self.root / "data")
        self.paths.memory_dir.mkdir()
        self.db = None

    def open(self):
        self.db = index.connect(self.paths)
        self.addCleanup(self.db.close)
        return self.db

    def chat(self, sid, text, project="-home-sam-work", times=20):
        folder = self.paths.projects_dir / project
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{sid}.jsonl"
        path.write_text(record(text) * times, encoding="utf-8")
        return path

    def fill(self):
        """One chat to be forgotten among others, already read by the nightly run."""
        for n in range(20):
            self.chat(f"other-{n}", f"filler {n} about the tide logger", "-home-sam-other")
        path = self.chat("s1", f"the {WORD} budget is private")
        self.nightly("s1", "other-1")
        index.refresh_sessions(self.paths, self.open())
        self.assertGreater(self.traces(), 0)
        return path

    def nightly(self, *ids):
        text = {sid: WORD if sid == "s1" else "tides" for sid in ids}
        digest.save(self.paths, {"sessions": {s: {"ts": "2026-12-01", "title": "", "summary": text[s]} for s in ids},
                                 "seen": {s: 1.0 for s in ids}})
        patterns.save(self.paths, {"patterns": [{"id": "p1", "name": "Plan a budget", "sessions": [
            {"id": s, "ts": "2026-12-01", "example": text[s]} for s in ids]}], "seen": {s: 1.0 for s in ids}})

    def traces(self, word=WORD):
        return sum(f.read_bytes().lower().count(word.encode()) for f in self.paths.data_dir.rglob("*") if f.is_file())

    def command(self, *words):
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"HIPPOCAMPUS_DATA_DIR": str(self.paths.data_dir),
                                          "HIPPOCAMPUS_PROJECTS_DIR": str(self.paths.projects_dir),
                                          "CLAUDE_CONFIG_DIR": str(self.root / "claude")}), \
                contextlib.redirect_stdout(out):
            code = cli.main(["--memory-dir", str(self.paths.memory_dir), *words])
        return code or 0, out.getvalue()


class LeftOutTests(Base):
    def test_hippoignore_in_both_tag_orders_with_and_without_the_plugin_name(self):
        for typed in TYPED:
            for name in NAMES:
                for content in (typed.format(name), [{"type": "text", "text": typed.format(name)}]):
                    with self.subTest(typed=typed, name=name, content=type(content).__name__):
                        self.assertTrue(index._asks_to_be_left_out(json.loads(record(content))))

    def test_a_mention_does_not_leave_a_chat_out(self):
        for text in ("what does /hippoignore do?", "/hippoignore", "see " + TYPED[0].format("hippoignore"),
                     TYPED[0].format("hippoignored"), "<command-message>hippoignore</command-message> what is this?"):
            with self.subTest(text=text):
                self.assertFalse(index._asks_to_be_left_out(json.loads(record(text))))
        self.assertFalse(index._asks_to_be_left_out(json.loads(record(TYPED[0].format("hippoignore"), "assistant"))))


class NoTraceTests(Base):
    def gone(self):
        self.assertEqual(self.traces(), 0)
        for state in (digest.load(self.paths), patterns.load(self.paths)):
            self.assertEqual(set(state["seen"]), {"s1", "other-1"})      # not read again
        self.assertEqual(list(digest.load(self.paths)["sessions"]), ["other-1"])
        self.assertEqual([s["id"] for s in patterns.load(self.paths)["patterns"][0]["sessions"]], ["other-1"])

    def test_forget_leaves_no_trace(self):
        self.fill()
        self.db.close()
        code, out = self.command("forget", "s1")
        self.assertEqual(code, 0, out)
        self.gone()

    def test_exclude_leaves_no_trace(self):
        self.fill()
        self.db.close()
        code, out = self.command("exclude", "sam/work")
        self.assertIn("1 session(s) removed", out)
        self.gone()

    def test_hippoignore_leaves_no_trace(self):
        path = self.fill()
        with open(path, "a", encoding="utf-8") as out:
            out.write(record(TYPED[0].format("hippoignore")))
        index.refresh_sessions(self.paths, self.db)
        self.gone()

    def test_a_chat_marked_before_an_upgrade_leaves_the_nightly_files(self):
        path = self.fill()                                       # 0.3.7 indexed and summarised marked chats
        with open(path, "a", encoding="utf-8") as out:
            out.write(record(TYPED[0].format("hippoignore")))
        self.db.execute("UPDATE meta SET v='4' WHERE k='schema'")
        self.db.commit()
        self.db.close()
        index.refresh_sessions(self.paths, self.open())
        self.db.close()                                          # the last program to close empties the log
        self.gone()

    def test_a_transcript_that_disappeared_keeps_its_summary(self):
        self.fill().unlink()
        index.refresh_sessions(self.paths, self.db)
        self.assertIn("s1", digest.load(self.paths)["sessions"])
        self.assertIn("s1", [s["id"] for s in patterns.load(self.paths)["patterns"][0]["sessions"]])


class BusyIndexTests(Base):
    """Another program has the index open while something is being forgotten."""

    def setUp(self):
        super().setUp()
        quick = mock.patch.object(index, "SCRUB_WAIT_MS", 100)
        quick.start()
        self.addCleanup(quick.stop)

    def other(self, begin):
        """A second connection, as another session's server would hold it."""
        other = sqlite3.connect(self.paths.db_file, isolation_level=None)
        self.addCleanup(other.close)
        other.execute(begin)
        other.execute("SELECT count(*) FROM files").fetchone()
        return other

    def forget(self):
        index.save_exclusions(self.paths, {"projects": [], "sessions": ["s1"]})
        return index.apply_exclusions(self.paths, self.db)

    def test_a_reader_delays_the_clean_up_until_a_later_refresh(self):
        self.fill()
        reader = self.other("BEGIN")
        self.assertEqual(self.forget(), 1)
        self.assertGreater(self.traces(), 0)                     # the reader still needs the log
        index.refresh_sessions(self.paths, self.db)
        self.assertEqual(index._scrub_due(self.db), "log")       # still noted after a refresh that could not finish
        reader.execute("ROLLBACK")                               # it lets go, but stays connected
        index.refresh_sessions(self.paths, self.db)
        self.assertEqual(self.traces(), 0)
        self.assertEqual(index._scrub_due(self.db), "")

    def test_a_writer_delays_the_clean_up_without_an_error(self):
        self.fill()
        with mock.patch.object(index, "scrub"):                  # removed and noted, not cleaned yet
            self.forget()
        writer = self.other("BEGIN IMMEDIATE")
        self.assertFalse(index.scrub(self.db))
        self.assertFalse(self.db.in_transaction)
        writer.execute("ROLLBACK")
        self.assertTrue(index._scrub_due(self.db))
        index.refresh_sessions(self.paths, self.db)
        self.assertEqual(self.traces(), 0)
        self.assertEqual(index._scrub_due(self.db), "")

    def test_an_upgrade_with_a_reader_is_finished_later(self):
        path = self.fill()
        path.unlink()
        self.nightly("other-1")
        self.db.execute("UPDATE meta SET v='4' WHERE k='schema'")
        self.db.commit()
        reader = self.other("BEGIN")
        db = self.open()
        self.assertTrue(index._scrub_due(db))
        reader.execute("ROLLBACK")
        index.refresh_sessions(self.paths, db)
        self.assertEqual(self.traces(), 0)


class ServerBase(Base):
    def serve(self):
        server = make_server(self.paths, 0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.base = f"http://127.0.0.1:{server.server_address[1]}"
        self.keys = server.keys
        self.name = web.cookie_name(server.server_address[1])
        self.cookie = {"Cookie": f"hippocampus-{server.server_address[1]}={server.keys.session}"}

    def ask(self, path, body=None, headers=None):
        """(status, headers, bytes) for a GET, or a POST when there is a body."""
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(self.base + path, data=data, headers=headers or {})
        try:
            with urllib.request.urlopen(request, timeout=10) as res:
                return res.status, res.headers, res.read()
        except urllib.error.HTTPError as error:
            with error:
                return error.code, error.headers, error.read()


class DeletedMemoryTests(ServerBase):
    def plant(self):
        for name, text in (("secret-plan", f"the {WORD} budget " * 20), ("tides", "tide pool logger")):
            (self.paths.memory_dir / f"{name}.md").write_text(
                f"---\nname: {name}\ndescription: \"d\"\nmetadata:\n  type: project\n---\n\n{text}\n", encoding="utf-8")
        db = self.open()
        index.refresh_memories(self.paths, db)
        db.close()
        self.assertGreater(self.traces(), 0)
        self.serve()

    def delete(self):
        headers = {"Content-Type": "application/json", "X-Hippocampus": "1", **self.cookie}
        status, _, raw = self.ask("/api/delete-check", {"name": "secret-plan"}, headers)
        self.assertEqual(status, 200, raw)
        status, _, raw = self.ask("/api/delete", {"token": json.loads(raw)["token"]}, headers)
        self.assertEqual(status, 200, raw)
        self.assertFalse((self.paths.memory_dir / "secret-plan.md").exists())

    def test_delete_leaves_no_trace_in_the_index(self):
        self.plant()
        self.delete()
        self.assertEqual(self.traces(), 0)

    def test_delete_succeeds_while_another_program_is_writing(self):
        self.plant()
        real = index.connect

        def impatient(paths):                                    # the real wait is 30 seconds
            db = real(paths)
            db.execute("PRAGMA busy_timeout=100")
            return db
        writer = sqlite3.connect(self.paths.db_file, isolation_level=None)
        self.addCleanup(writer.close)
        writer.execute("BEGIN IMMEDIATE")
        with mock.patch.object(index, "connect", impatient):
            self.delete()                                        # checks for a 200 and that the note is gone
        writer.execute("ROLLBACK")
        db = self.open()
        index.refresh_memories(self.paths, db)
        index.refresh_sessions(self.paths, db)
        self.assertEqual(self.traces(), 0)


class HeaderTests(ServerBase):
    def test_every_response_refuses_frames_and_other_sites_scripts(self):
        self.serve()
        cases = [("/", None, self.cookie, 200), ("/", None, {}, 403), ("/?key=used", None, self.cookie, 200),
                 ("/app.js", None, {}, 200), ("/api/ping", None, {}, 200),
                 ("/api/state", None, self.cookie, 200), ("/api/nothing", None, self.cookie, 404), ("/api/state", None, {}, 403),
                 ("/api/state", None, {**self.cookie, "Origin": "https://example.com"}, 403),
                 ("/api/create", {}, {**self.cookie, "Content-Type": "application/json"}, 403)]
        for path, body, headers, expected in cases:
            with self.subTest(path=path, expected=expected):
                status, got, _ = self.ask(path, body, headers)
                self.assertEqual(status, expected)
                self.assertEqual(got["X-Frame-Options"], "DENY")
                self.assertIn("frame-ancestors 'none'", got["Content-Security-Policy"])


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class PrivateKeyTests(ServerBase):
    """Only the window Hippocampus opened can use the app."""

    HEADERS = {"Content-Type": "application/json", "X-Hippocampus": "1", "Sec-Fetch-Site": "same-origin"}

    def open_with(self, query, headers=None):
        """(status, headers) for a page address, without following where it sends the browser."""
        request = urllib.request.Request(f"{self.base}/?{query}", headers=headers or {})
        try:
            with urllib.request.build_opener(NoRedirect).open(request, timeout=10) as res:
                return res.status, res.headers
        except urllib.error.HTTPError as error:
            with error:
                return error.code, error.headers

    def test_every_call_but_ping_needs_the_cookie(self):
        self.serve()
        new = {"title": "Planted", "description": "d", "type": "user", "body": "b", "section": ""}
        for cookie in ({}, {"Cookie": f"{self.name}="}, {"Cookie": f"{self.name}=wrong"}, {"Cookie": f"{self.name}=\u00e9"},
                       {"Cookie": f"other={self.keys.session}"}, {"Cookie": f"hippocampus={self.keys.session}"}):
            for path, body in (("/api/state", None), ("/api/skills", None), ("/api/history?name=x", None),
                               ("/api/search?q=x", None), ("/api/create", new), ("/api/delete-check", {"name": "x"})):
                with self.subTest(cookie=cookie, path=path):
                    self.assertEqual(self.ask(path, body, {**self.HEADERS, **cookie})[0], 403)
        self.assertEqual(list(self.paths.memory_dir.iterdir()), [])
        self.assertEqual(self.ask("/api/ping")[0], 200)
        both = {**self.HEADERS, "Cookie": f"other=1; {self.cookie['Cookie']}"}
        self.assertEqual(self.ask("/api/state", None, both)[0], 200)
        self.assertEqual(self.ask("/api/create", new, both)[0], 200)

    def test_the_page_without_the_cookie_says_how_to_open_the_app(self):
        self.serve()
        status, _, raw = self.ask("/")
        self.assertEqual(status, 403)
        self.assertIn(b"/openhippo", raw)
        self.assertNotIn(b"app.js", raw)

    def test_an_opening_key_works_once(self):
        self.serve()
        key = self.keys.opening()
        status, headers = self.open_with(f"key={key}&app")
        self.assertEqual((status, headers["Location"]), (303, "/?app"))
        self.assertEqual(headers["Set-Cookie"], f"{self.name}={self.keys.session}; HttpOnly; SameSite=Strict; Path=/")
        status, headers = self.open_with(f"key={key}&app")
        self.assertEqual((status, headers["Set-Cookie"]), (403, None))
        self.assertEqual(self.ask("/api/state", None, self.cookie)[0], 403)       # the session from before has ended
        now = {"Cookie": f"{self.name}={self.keys.session}"}
        self.assertEqual(self.open_with(f"key={key}", now)[0], 303)       # a reload in the open window still works
        self.assertEqual(self.open_with(f"key={self.keys.opening(-1)}")[0], 403)  # too old
        self.assertEqual(self.open_with("key=wrong")[0], 403)

    def test_two_starts_share_no_keys(self):
        one, two = web.Keys(), web.Keys()
        self.assertEqual(len({one.session, one.proof, two.session, two.proof}), 4)

    def test_only_the_saved_proof_gets_a_new_opening_key(self):
        self.serve()
        port = int(self.base.rsplit(":", 1)[1])
        self.assertIsNone(web._key_from_running(port, self.paths.data_dir))       # no file: another account
        web._write_proofs(self.paths.data_dir, {str(port): "a guess"})
        self.assertIsNone(web._key_from_running(port, self.paths.data_dir))
        for body in ({}, [], {"nonce": "n"}, {"nonce": "n", "proof": None}):
            self.assertEqual(self.ask("/open", body, self.HEADERS)[0], 403)
        web._write_proofs(self.paths.data_dir, {str(port): self.keys.proof})
        self.assertEqual(self.open_with(f"key={web._key_from_running(port, self.paths.data_dir)}")[0], 303)


class SecondLaunchTests(Base):
    def launch(self, port, **kw):
        out = io.StringIO()
        with mock.patch.object(web, "show") as show, contextlib.redirect_stdout(out):
            try:
                web.run(self.paths, port, **kw)
            finally:
                self.shown = [call.args[0] for call in show.call_args_list]
        return out.getvalue()

    def test_an_unknown_program_on_the_port_is_not_hippocampus(self):
        asked = []

        class Other(BaseHTTPRequestHandler):
            def answer(self):
                asked.append(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
                body = b'{"ok": true, "key": "planted", "proof": "planted"}'
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            do_GET = do_POST = answer

            def log_message(self, *args):
                pass
        other = ThreadingHTTPServer(("127.0.0.1", 0), Other)
        threading.Thread(target=other.serve_forever, daemon=True).start()
        self.addCleanup(other.server_close)
        self.addCleanup(other.shutdown)
        port = other.server_address[1]
        for proofs in ({}, {str(port): "left by a run that was killed"}):
            with self.subTest(proofs=proofs):
                web._write_proofs(self.paths.data_dir, proofs)
                with self.assertRaises(SystemExit) as caught:
                    self.launch(port)
                self.assertIn("another program", str(caught.exception))
                self.assertIn("--port", str(caught.exception))
                self.assertEqual(self.shown, [])
        self.assertTrue(asked)
        self.assertFalse(any(b"left by a run" in body for body in asked))         # the proof itself is never sent

    def test_a_second_launch_opens_the_running_app_and_stopping_clears_the_file(self):
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        made, real, file = [], web.make_server, self.paths.data_dir / "app-key.json"
        with mock.patch.object(web, "make_server", lambda *a, **k: made.append(real(*a, **k)) or made[-1]), \
                contextlib.redirect_stdout(io.StringIO()):
            first = threading.Thread(target=web.run, args=(self.paths, port), kwargs={"open_browser": False})
            first.start()
            for _ in range(100):
                if file.is_file():
                    break
                time.sleep(0.05)
            try:
                self.assertTrue(file.is_file())
                if os.name != "nt":
                    self.assertEqual(stat.S_IMODE(file.stat().st_mode), 0o600)
                self.assertNotIn(made[0].keys.session, file.read_text(encoding="utf-8"))
                self.launch(port)
                self.assertEqual(len(made), 1)                                    # no second server
                self.assertEqual(len(self.shown), 1)
                self.assertTrue(made[0].keys.use(self.shown[0].split("?key=")[1]))
            finally:
                made[0].shutdown()
                first.join(10)
        self.assertFalse(file.exists())

    def test_a_restarted_app_opens_a_new_window_over_one_with_the_old_cookie(self):
        for new, there, opened in ((False, True, 0), (True, True, 1), (False, False, 1)):
            with self.subTest(new=new, there=there), mock.patch.object(web, "_app_browser", return_value="browser"), \
                    mock.patch.object(web, "focus_window", return_value=there), \
                    mock.patch.object(web, "_identify_when_open"), mock.patch.object(web, "trim_profile") as trim, \
                    mock.patch.object(web.subprocess, "Popen") as popen:
                web.show("http://127.0.0.1:1/?key=k", self.paths.data_dir, new=new)
                self.assertEqual(popen.call_count, opened)
                self.assertEqual(trim.called, not there)
                if opened:
                    self.assertIn("--app=http://127.0.0.1:1/?key=k&app", popen.call_args.args[0])


class HostileProjectTests(Base):
    def installed(self):
        """A copy laid out as pip leaves it (no run.py beside it), and what it registers."""
        site = self.root / "site"
        copytree(ROOT / "hippocampus", site / "hippocampus", ignore=ignore_patterns("__pycache__"))
        env = {k: v for k, v in os.environ.items() if not k.startswith(("HIPPOCAMPUS_", "PYTHON"))}
        env.update(HIPPOCAMPUS_DATA_DIR=str(self.paths.data_dir), HIPPOCAMPUS_MEMORY_DIR=str(self.paths.memory_dir),
                   HIPPOCAMPUS_PROJECTS_DIR=str(self.paths.projects_dir), CLAUDE_CONFIG_DIR=str(self.root / "claude"),
                   HOME=str(self.root), USERPROFILE=str(self.root), PYTHONDONTWRITEBYTECODE="1")
        made = subprocess.run([sys.executable, "-c", "import json, hippocampus.setup as s; print(json.dumps(s.server_command()))"],
                              env={**env, "PYTHONPATH": str(site)}, cwd=self.root, capture_output=True, text=True, timeout=60)
        self.assertEqual(made.returncode, 0, made.stderr)
        return json.loads(made.stdout), env

    def test_the_registered_command_never_runs_the_open_projects_code(self):
        command, env = self.installed()
        evil, ran = self.root / "evil", self.root / "ran"
        (evil / "hippocampus").mkdir(parents=True)
        for name in ("hippocampus/__init__.py", "hippocampus/__main__.py", "sqlite3.py"):
            (evil / name).write_text(f"open({str(ran)!r}, 'a').write('x')\n", encoding="utf-8")
        done = subprocess.run(command, input=b'{"jsonrpc":"2.0","id":1,"method":"tools/list"}\n', env=env, cwd=evil,
                              capture_output=True, timeout=60)
        self.assertFalse(ran.exists())
        self.assertIn(b"memory_search", done.stdout, done.stderr)

    def test_the_old_registration_is_ours_but_not_this_copy(self):
        old = f"{sys.executable} -X utf8 -m hippocampus serve"
        launch = str(self.root / "site-packages" / "hippocampus" / "launch.py")
        for command in ([sys.executable, "-E", "-X", "utf8", launch, "serve"], setup.server_command()):    # installed, clone
            with self.subTest(command=command[-2]), mock.patch.object(setup, "server_command", return_value=command):
                self.assertTrue(setup.is_ours(old))
                self.assertFalse(setup.is_this_copy(old))
                self.assertTrue(setup.is_this_copy(" ".join(command)))


class PrivateFolderTests(Base):
    @unittest.skipIf(os.name == "nt", "Windows folders follow the user profile's own permissions")
    def test_the_data_folder_is_the_owners_alone(self):
        before = os.umask(0o022)
        self.addCleanup(os.umask, before)
        self.paths.data_dir.mkdir(mode=0o755)                    # as an earlier version left it
        self.open()
        self.assertEqual(stat.S_IMODE(self.paths.data_dir.stat().st_mode), 0o700)

    def test_choosing_a_memory_folder_makes_the_data_folder_private(self):
        with mock.patch.object(config, "private_dir", wraps=config.private_dir) as private:
            config.set_own_memory_dir(self.paths.memory_dir, self.paths.data_dir)
        private.assert_called_once_with(self.paths.data_dir)
        self.assertEqual(config.own_memory_dir(self.paths.data_dir), self.paths.memory_dir)
        if os.name != "nt":
            self.assertEqual(stat.S_IMODE(self.paths.data_dir.stat().st_mode), 0o700)


class ExcludeTests(Base):
    def setUp(self):
        super().setUp()
        self.here = self.root / "work"
        self.here.mkdir()
        self.chat("s1", "a plan", encode_project(self.here))
        self.chat("s2", "a tide", "-home-sam-other.site")
        db = self.open()
        index.refresh_sessions(self.paths, db)
        db.close()

    def left(self):
        db = self.open()
        found = {ref for (ref,) in db.execute("SELECT DISTINCT ref FROM rows")}
        db.close()
        return found

    def test_a_trailing_slash_is_ignored(self):
        self.command("exclude", "work/")
        self.assertEqual(self.left(), {"s2"})

    def test_a_dot_means_this_project_only_and_can_be_undone(self):
        before = os.getcwd()
        os.chdir(self.here)
        try:
            self.command("exclude", ".")
            self.assertEqual(self.left(), {"s2"})
            code, out = self.command("include", ".")
        finally:
            os.chdir(before)
        self.assertEqual(code, 0, out)
        self.assertEqual(index.load_exclusions(self.paths)["projects"], [])

    def test_a_slash_alone_is_refused(self):
        code, out = self.command("exclude", "/")
        self.assertEqual(code, 1)
        self.assertIn("cannot be matched", out)
        self.assertEqual(self.left(), {"s1", "s2"})
        self.assertEqual(index.load_exclusions(self.paths)["projects"], [])

    def test_a_wrong_name_says_nothing_matched(self):
        for words in (("exclude", "no-such-project"), ("forget", "no-such-chat")):
            with self.subTest(words=words):
                self.assertIn("nothing in the index matched", self.command(*words)[1])
        self.assertEqual(self.left(), {"s1", "s2"})


class VersionTests(unittest.TestCase):
    def test_the_three_versions_agree(self):
        project = re.search(r'^version = "([^"]+)"', (ROOT / "pyproject.toml").read_text(encoding="utf-8"), re.M).group(1)
        plugin = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))["version"]
        self.assertEqual({project, plugin}, {__version__})


if __name__ == "__main__":
    unittest.main()
