"""Run with: python -m unittest discover -s tests   (from the project folder)"""
import io
import json
import re
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from hippocampus import index, review, search, store  # noqa: E402
from hippocampus.config import Paths  # noqa: E402
from hippocampus.server import Tools, serve  # noqa: E402
from hippocampus.web import make_server  # noqa: E402

MEMORY_INDEX = """# Memory index

## Who Sam is
- [Comms style](comms-style.md) — direct, lead with the risk

## Projects
- [Tide logger](logger-project.md) — tide pool logger
"""


def memory(name, description, mem_type, body):
    return f'---\nname: {name}\ndescription: "{description}"\nmetadata:\n  type: {mem_type}\n---\n\n{body}\n'


def record(kind, text, **extra):
    content = text if kind == "user" else [{"type": "text", "text": text}]
    base = {"type": kind, "message": {"role": kind, "content": content}, "timestamp": "2026-12-01T10:00:00Z",
            "cwd": "/home/sam/code/website", "entrypoint": "cli"}
    base.update(extra)
    return json.dumps(base, separators=(",", ":"))


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        root = Path(self.tmp.name)
        self.paths = Paths(memory_dir=root / "memory", projects_dir=root / "projects", data_dir=root / "data")
        self.paths.memory_dir.mkdir()
        self.paths.index_file.write_text(MEMORY_INDEX, encoding="utf-8")
        (self.paths.memory_dir / "comms-style.md").write_text(
            memory("comms-style", "direct, lead with the risk", "user",
                   "Sam wants blunt answers. No praise openers. See [[logger-project]]. Noted 2026-12-01."),
            encoding="utf-8")
        (self.paths.memory_dir / "logger-project.md").write_text(
            memory("logger-project", "tide pool logger for temperature and salinity", "project",
                   "Battery is soldered. Next: a sealed housing. Status 2026-12-06. See [[missing-note]]."),
            encoding="utf-8")
        proj = self.paths.projects_dir / "-home-sam-code-website"
        proj.mkdir(parents=True)
        (proj / "sess-1.jsonl").write_text("\n".join([
            json.dumps({"type": "ai-title", "aiTitle": "Lab website hover colour"}),
            record("user", "make the hover colour copper on the header"),
            record("assistant", "Done. The header link now turns copper on hover."),
            record("user", "<system-reminder>ignore me zebra</system-reminder>"),
            json.dumps({"type": "user", "message": {"role": "user", "content": [
                {"type": "tool_result", "content": "giraffe output"}]}}),
        ]) + "\n", encoding="utf-8")
        (proj / "sess-headless.jsonl").write_text(
            record("user", "copper test prompt from a script", entrypoint="sdk-cli") + "\n", encoding="utf-8")
        self.db = index.connect(self.paths)
        index.refresh_memories(self.paths, self.db)
        index.refresh_sessions(self.paths, self.db)

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()


class StoreTests(Base):
    def test_parse_reads_nested_type_and_links(self):
        mem = store.find_memory(self.paths, "comms-style")
        self.assertEqual(mem["type"], "user")
        self.assertEqual(mem["description"], "direct, lead with the risk")
        self.assertEqual(mem["links"], ["logger-project"])

    def test_propose_does_not_touch_live_memory(self):
        store.propose(self.paths, "New Fact!", "a new fact", "user", "Body text", "he said so")
        self.assertTrue((self.paths.inbox_dir / "new-fact.md").exists())
        self.assertFalse((self.paths.memory_dir / "new-fact.md").exists())
        self.assertEqual(len(store.list_memories(self.paths)), 2)

    def test_propose_rejects_bad_type(self):
        with self.assertRaises(ValueError):
            store.propose(self.paths, "x", "d", "opinion", "b")

    def test_approve_moves_file_and_indexes_under_section(self):
        store.propose(self.paths, "gym-days", "lifts Mon Wed Fri", "user", "He lifts three days a week.")
        store.approve(self.paths, "gym-days", "Who Sam is")
        self.assertFalse((self.paths.inbox_dir / "gym-days.md").exists())
        saved = (self.paths.memory_dir / "gym-days.md").read_text(encoding="utf-8")
        self.assertNotIn("proposed", saved)
        lines = self.paths.index_file.read_text(encoding="utf-8").splitlines()
        who, projects = lines.index("## Who Sam is"), lines.index("## Projects")
        entry = next(i for i, l in enumerate(lines) if "(gym-days.md)" in l)
        self.assertTrue(who < entry < projects)

    def test_approve_replacement_keeps_old_version(self):
        store.propose(self.paths, "comms-style", "even more direct", "user", "Updated body.")
        self.assertEqual(store.list_inbox(self.paths)[0]["replaces"], "comms-style.md")
        store.approve(self.paths, "comms-style", "Who Sam is")
        self.assertIn("Updated body.", (self.paths.memory_dir / "comms-style.md").read_text(encoding="utf-8"))
        kept = list(self.paths.replaced_dir.glob("comms-style.*.md"))
        self.assertEqual(len(kept), 1)
        self.assertIn("blunt answers", kept[0].read_text(encoding="utf-8"))
        index_text = self.paths.index_file.read_text(encoding="utf-8")
        self.assertEqual(index_text.count("(comms-style.md)"), 1)
        self.assertIn("even more direct", index_text)

    def test_edit_changes_text_keeps_frontmatter_and_old_version(self):
        path = self.paths.memory_dir / "comms-style.md"
        path.write_text(path.read_text(encoding="utf-8").replace("metadata:", "originSessionId: abc\nmetadata:"), encoding="utf-8")
        store.edit(self.paths, "comms-style", 'say "no" plainly', "New body.\r\nSecond line.", title="Talking style")
        saved = path.read_text(encoding="utf-8")
        self.assertIn("originSessionId: abc", saved)
        self.assertIn("  type: user", saved)
        self.assertIn("description: \"say 'no' plainly\"", saved)
        self.assertTrue(saved.endswith("\n\nNew body.\nSecond line.\n"))
        self.assertNotIn("blunt answers", saved)
        self.assertEqual(len(list(self.paths.replaced_dir.glob("comms-style.*.md"))), 1)
        self.assertIn("- [Talking style](comms-style.md) — direct, lead with the risk", self.paths.index_file.read_text(encoding="utf-8"))

    def test_edit_refuses_when_file_changed_on_disk(self):
        mem = store.find_memory(self.paths, "comms-style")
        with self.assertRaises(ValueError):
            store.edit(self.paths, "comms-style", "d", "b", mtime=mem["mtime"] - 10)
        with self.assertRaises(ValueError):
            store.edit(self.paths, "comms-style", "", "b")
        self.assertIn("blunt answers", (self.paths.memory_dir / "comms-style.md").read_text(encoding="utf-8"))

    def test_create_writes_a_live_memory_and_indexes_it(self):
        target = store.create(self.paths, "Coffee order", "", "user", "Oat flat white.\r\nNo sugar.", "Who Sam is")
        self.assertEqual(target.name, "coffee-order.md")
        mem = store.find_memory(self.paths, "coffee-order")
        self.assertEqual(mem["description"], "Oat flat white.")           # the first line stands in for a description
        self.assertIn("No sugar.", mem["body"])
        lines = self.paths.index_file.read_text(encoding="utf-8").splitlines()
        entry = next(i for i, l in enumerate(lines) if "(coffee-order.md)" in l)
        self.assertTrue(lines.index("## Who Sam is") < entry < lines.index("## Projects"))
        self.assertIn("[Coffee order]", lines[entry])
        self.assertEqual(store.list_inbox(self.paths), [])

    def test_create_never_replaces_a_memory_or_a_waiting_suggestion(self):
        with self.assertRaises(ValueError):
            store.create(self.paths, "Comms style", "d", "user", "b", "Who Sam is")
        self.assertIn("blunt answers", (self.paths.memory_dir / "comms-style.md").read_text(encoding="utf-8"))
        store.propose(self.paths, "gym-days", "lifts", "user", "Mon Wed Fri")
        with self.assertRaises(ValueError):
            store.create(self.paths, "Gym days", "d", "user", "b", "Who Sam is")
        self.assertIn("Mon Wed Fri", (self.paths.inbox_dir / "gym-days.md").read_text(encoding="utf-8"))
        with self.assertRaises(ValueError):
            store.create(self.paths, "  ", "d", "user", "b", "Who Sam is")

    def test_app_window_profile_is_marked_clean_and_never_restores(self):
        from hippocampus import web
        profile = Path(self.tmp.name) / "window"
        (profile / "Default").mkdir(parents=True)
        (profile / "Default" / "Preferences").write_text('{"profile": {"exit_type": "Crashed", "name": "x"}}', encoding="utf-8")
        (profile / "Local State").write_text("[1]", encoding="utf-8")
        web.prepare_profile(profile)
        prefs = json.loads((profile / "Default" / "Preferences").read_text(encoding="utf-8"))
        self.assertEqual(prefs["profile"], {"exit_type": "Normal", "name": "x", "exited_cleanly": True})
        self.assertEqual(prefs["session"]["restore_on_startup"], 5)
        self.assertEqual((profile / "Local State").read_text(encoding="utf-8"), "[1]")     # not a settings object: left alone
        web.prepare_profile(Path(self.tmp.name) / "missing")                                # a first run: nothing to do

    def test_reject_moves_to_holding(self):
        store.propose(self.paths, "wrong-guess", "a guess", "user", "Probably wrong.")
        moved = store.reject(self.paths, "wrong-guess")
        self.assertTrue(moved.exists())
        self.assertEqual(store.list_inbox(self.paths), [])


class SearchTests(Base):
    def test_finds_memory_by_stemmed_word(self):
        hits = search.search(self.db, "soldering battery", "memories")["memories"]
        self.assertEqual(search.memory_name(hits[0]["ref"]), "logger-project")

    def test_finds_session_text_and_title(self):
        hits = search.search(self.db, "copper hover", "sessions")["sessions"]
        self.assertTrue(hits)
        self.assertEqual(hits[0]["ref"], "sess-1")
        self.assertEqual(hits[0]["title"], "Lab website hover colour")
        self.assertIn("[copper]", hits[0]["snippet"])

    def test_skips_reminders_tool_results_and_headless_runs(self):
        for word in ("zebra", "giraffe", "script"):
            self.assertEqual(search.search(self.db, word, "sessions")["sessions"], [], word)

    def test_falls_back_to_any_word(self):
        hits = search.search(self.db, "copper elephant", "sessions")["sessions"]
        self.assertTrue(hits)

    def test_query_punctuation_is_safe(self):
        search.search(self.db, 'what\'s "the" (plan)? AND OR NOT *', "all")

    def test_reindexes_changed_memory_and_drops_removed(self):
        path = self.paths.memory_dir / "logger-project.md"
        path.write_text(memory("logger-project", "tide pool logger", "project", "Now uses a periscope lens."), encoding="utf-8")
        (self.paths.memory_dir / "comms-style.md").rename(self.paths.data_dir / "moved.md")
        index.refresh_memories(self.paths, self.db)
        self.assertTrue(search.search(self.db, "periscope", "memories")["memories"])
        self.assertEqual(search.search(self.db, "soldered", "memories")["memories"], [])
        self.assertEqual(search.search(self.db, "praise", "memories")["memories"], [])

    def test_session_refresh_is_incremental(self):
        again = index.refresh_sessions(self.paths, self.db)
        self.assertEqual(again["files_indexed"], 0)

    def _chat(self, name, *lines):
        path = self.paths.projects_dir / "-home-sam-code-website" / f"{name}.jsonl"
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        index.refresh_sessions(self.paths, self.db)
        return path

    def test_hippoignore_leaves_the_whole_chat_out(self):
        typed = "<command-name>/hippoignore</command-name>\n            <command-message>hippoignore</command-message>"
        self._chat("sess-quiet", record("user", "the walrus budget is private"),
                   record("user", [{"type": "text", "text": typed}]),
                   record("assistant", "Left out. The narwhal plan stays here too."))
        self.assertEqual(search.search(self.db, "walrus", "sessions")["sessions"], [])
        self.assertEqual(search.search(self.db, "narwhal", "sessions")["sessions"], [])

    def test_hippoignore_from_the_plugin_and_after_indexing(self):
        path = self._chat("sess-late", record("user", "the walrus budget is private"))
        self.assertTrue(search.search(self.db, "walrus", "sessions")["sessions"])
        with open(path, "a", encoding="utf-8") as out:          # the command comes later in the same chat
            out.write(record("user", "<command-name>/hippocampus:hippoignore</command-name>") + "\n")
        index.refresh_sessions(self.paths, self.db)
        self.assertEqual(search.search(self.db, "walrus", "sessions")["sessions"], [])

    def test_mentioning_hippoignore_does_not_leave_a_chat_out(self):
        tag = "<command-name>/hippoignore</command-name>"
        self._chat("sess-talk", record("user", f"what does {tag} do? walrus"),
                   record("assistant", f"{tag} keeps a chat out"),
                   record("user", [{"type": "tool_result", "content": tag}]))
        self.assertTrue(search.search(self.db, "walrus", "sessions")["sessions"])

    def test_session_excerpt(self):
        rows = search.session_excerpt(self.db, "sess-1", 0, 3)
        self.assertEqual([r["role"] for r in rows], ["user", "assistant"])


class ReviewTests(Base):
    def test_flags_stale_project_and_broken_link(self):
        report = review.review(self.paths, today=date(2027, 2, 1))
        self.assertIn("logger-project", [s["name"] for s in report["stale"]])
        self.assertNotIn("comms-style", [s["name"] for s in report["stale"]])
        self.assertEqual(report["broken_links"], ["logger-project -> [[missing-note]]"])

    def test_flags_unindexed_and_missing_files(self):
        (self.paths.memory_dir / "orphan.md").write_text(memory("orphan", "d", "user", "b"), encoding="utf-8")
        (self.paths.memory_dir / "comms-style.md").rename(self.paths.data_dir / "moved.md")
        report = review.review(self.paths, today=date(2026, 12, 8))
        self.assertEqual(report["not_in_index"], ["orphan.md"])
        self.assertEqual(report["index_points_to_missing"], ["comms-style.md"])


class ServerTests(Base):
    def roundtrip(self, *requests):
        stdin = io.BytesIO(("\n".join(json.dumps(r) for r in requests) + "\n").encode("utf-8"))
        stdout = io.BytesIO()
        serve(self.paths, stdin, stdout)
        return [json.loads(line) for line in stdout.getvalue().decode("utf-8").splitlines()]

    def test_handshake_list_and_call(self):
        replies = self.roundtrip(
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
             "params": {"name": "memory_search", "arguments": {"query": "praise openers"}}},
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "nope", "arguments": {}}},
            {"jsonrpc": "2.0", "id": 5, "method": "bogus"},
        )
        self.assertEqual([r["id"] for r in replies], [1, 2, 3, 4, 5])
        self.assertEqual(replies[0]["result"]["protocolVersion"], "2025-06-18")
        self.assertEqual(len(replies[1]["result"]["tools"]), 6)
        self.assertIn("comms-style", replies[2]["result"]["content"][0]["text"])
        self.assertTrue(replies[3]["result"]["isError"])
        self.assertEqual(replies[4]["error"]["code"], -32601)

    def test_save_goes_straight_into_the_folder_and_index(self):
        tools = Tools(self.paths)
        with self.assertRaises(ValueError) as err:            # a new memory needs a section
            tools.call("memory_save", {"name": "likes-tea", "description": "drinks tea", "type": "user", "body": "Tea."})
        self.assertIn("Who Sam is", str(err.exception))
        out = tools.call("memory_save", {"name": "likes-tea", "description": "drinks tea", "type": "user",
                                          "body": "Sam drinks tea.", "section": "Who Sam is"})
        self.assertIn("Saved likes-tea.md", out)
        self.assertIn("Sam drinks tea.", (self.paths.memory_dir / "likes-tea.md").read_text(encoding="utf-8"))
        index_text = self.paths.index_file.read_text(encoding="utf-8")
        self.assertLess(index_text.index("likes-tea.md"), index_text.index("## Projects"))
        self.assertEqual(store.list_inbox(self.paths), [])
        # the same name replaces it, keeps its place and title, and holds the old version
        tools.call("memory_save", {"name": "comms-style", "description": "direct and short", "type": "user",
                                   "body": "Sam wants short answers."})
        self.assertIn("short answers", (self.paths.memory_dir / "comms-style.md").read_text(encoding="utf-8"))
        self.assertIn("- [Comms style](comms-style.md) — direct and short", self.paths.index_file.read_text(encoding="utf-8"))
        self.assertTrue(list(self.paths.replaced_dir.glob("comms-style.*.md")))

    def test_a_new_note_on_an_existing_subject_is_held_back(self):
        tools = Tools(self.paths)
        args = {"name": "chem101-final-prep", "description": "CHEM 101 final exam prep plan", "type": "project",
                "body": "Labs first.", "section": "Projects"}
        tools.call("memory_save", args)
        late = {**args, "name": "chem101-tue-progress", "description": "CHEM 101 progress Tuesday", "body": "Did labs."}
        with self.assertRaises(ValueError) as err:
            tools.call("memory_save", late)
        self.assertIn("chem101-final-prep", str(err.exception))
        self.assertIsNone(store.find_memory(self.paths, "chem101-tue-progress"))
        tools.call("memory_save", {**args, "body": "Labs first.\nTue: did labs."})        # same name: no question
        self.assertIn("did labs", store.find_memory(self.paths, "chem101-final-prep")["body"])
        tools.call("memory_save", {**late, "new_topic": True})                            # confirmed separate
        self.assertIsNotNone(store.find_memory(self.paths, "chem101-tue-progress"))

    def test_related_notes_by_subject(self):
        from hippocampus import topics
        mems = store.list_memories(self.paths)
        self.assertEqual(topics.related("bike-commute", "rides a bike to class", mems), [])
        store.save(self.paths, "ask-before-booking", "check first", "feedback", "x", section="Projects")
        self.assertEqual(topics.related("ask-for-receipts", "keep receipts", store.list_memories(self.paths)), [])

    def test_with_the_inbox_on_a_save_waits_for_approval(self):
        store.set_inbox(self.paths, True)
        self.assertTrue(store.inbox_on(self.paths))
        out = Tools(self.paths).call("memory_propose", {"name": "likes-tea", "description": "drinks tea",
                                                          "type": "user", "body": "He drinks tea.", "reason": "inferred"})
        self.assertIn("1 waiting", out)
        self.assertFalse((self.paths.memory_dir / "likes-tea.md").exists())
        store.set_inbox(self.paths, False)
        self.assertFalse(store.inbox_on(self.paths))

    def test_memory_tools(self):
        tools = Tools(self.paths)
        self.assertIn("blunt answers", tools.call("memory_read", {"name": "comms-style"}))
        with self.assertRaises(ValueError):
            tools.call("memory_read", {"name": "does-not-exist"})

    def test_real_process_over_stdio(self):
        env = {"HIPPOCAMPUS_MEMORY_DIR": str(self.paths.memory_dir), "HIPPOCAMPUS_PROJECTS_DIR": str(self.paths.projects_dir),
               "HIPPOCAMPUS_DATA_DIR": str(self.paths.data_dir)}
        import os
        proc = subprocess.run(
            [sys.executable, "-X", "utf8", str(ROOT / "run.py"), "serve"],
            input=(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                               "params": {"name": "memory_search", "arguments": {"query": "logger"}}}) + "\n").encode(),
            capture_output=True, timeout=60, env={**os.environ, **env})
        reply = json.loads(proc.stdout.decode("utf-8").splitlines()[0])
        self.assertIn("logger-project", reply["result"]["content"][0]["text"])


class WebTests(Base):
    def setUp(self):
        super().setUp()
        self.server = make_server(self.paths, 0)
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.cookie = {"Cookie": f"hippocampus-{self.server.server_address[1]}={self.server.keys.session}"}       # as the app's own window sends it
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        super().tearDown()

    def get(self, path):
        return urllib.request.urlopen(urllib.request.Request(self.base + path, headers=self.cookie))

    def post(self, path, body, headers):
        req = urllib.request.Request(self.base + path, data=json.dumps(body).encode(), method="POST",
                                     headers={"Content-Type": "application/json", **self.cookie, **headers})
        try:
            with urllib.request.urlopen(req) as res:
                return res.status, json.loads(res.read())
        except urllib.error.HTTPError as err:
            return err.code, json.loads(err.read())

    def test_delete_needs_the_token_from_the_first_step(self):
        hdr = {"X-Hippocampus": "1"}
        status, _ = self.post("/api/delete", {"name": "comms-style"}, hdr)
        self.assertEqual(status, 400)                                   # no first step: refused
        self.assertTrue((self.paths.memory_dir / "comms-style.md").exists())
        status, plan = self.post("/api/delete-check", {"name": "comms-style"}, hdr)
        self.assertEqual((status, plan["file"]), (200, "comms-style.md"))
        self.assertTrue((self.paths.memory_dir / "comms-style.md").exists())   # checking deletes nothing
        status, _ = self.post("/api/delete", {"token": plan["token"]}, {})
        self.assertEqual(status, 403)                                   # no header: refused
        status, done = self.post("/api/delete", {"token": plan["token"]}, hdr)
        self.assertEqual((status, done["file"]), (200, "comms-style.md"))
        self.assertFalse((self.paths.memory_dir / "comms-style.md").exists())
        status, _ = self.post("/api/delete", {"token": plan["token"]}, hdr)
        self.assertEqual(status, 400)                                   # a token works once
        with self.get("/api/search?q=blunt") as res:
            self.assertEqual(json.loads(res.read())["memories"], [])    # gone from search too

    def test_state_and_approve_flow(self):
        store.propose(self.paths, "likes-tea", "drinks tea", "user", "He drinks tea.")
        with self.get("/api/state") as res:
            state = json.loads(res.read())
        self.assertEqual([i["name"] for i in state["inbox"]], ["likes-tea"])
        self.assertEqual(state["sections"], ["Who Sam is", "Projects"])
        status, _ = self.post("/api/approve", {"name": "likes-tea", "section": "Projects"}, {})
        self.assertEqual(status, 403)   # no header: refused
        status, body = self.post("/api/approve", {"name": "likes-tea", "section": "Projects"}, {"X-Hippocampus": "1"})
        self.assertEqual((status, body["file"]), (200, "likes-tea.md"))
        self.assertTrue((self.paths.memory_dir / "likes-tea.md").exists())

    def test_page_and_search(self):
        with self.get("/") as res:
            self.assertIn(b"<title>Hippocampus</title>", res.read())
        with self.get("/api/search?q=copper") as res:
            sessions = json.loads(res.read())["sessions"]
        self.assertTrue(sessions)
        self.assertIn("\x02copper\x03", sessions[0]["snippet"])    # the page's own marks, not the terminal's brackets

    def test_bundled_scripts(self):
        """Every script the page asks for comes from the app itself, and nothing else in the folder is served."""
        with self.get("/") as res:
            page = res.read().decode("utf-8")
        self.assertNotIn("https://", page)                       # no CDN: the page loads nothing from the internet
        wanted = ["/app.js", "/brain3d.js", "/brain.bin", "/style.css", "/favicon.ico", "/vendor/three.module.js", "/vendor/three.core.js",
                  "/vendor/addons/postprocessing/EffectComposer.js", "/vendor/addons/postprocessing/UnrealBloomPass.js",
                  "/vendor/addons/shaders/CopyShader.js"]
        for path in wanted:
            with self.get(path) as res:
                self.assertEqual(res.status, 200, path)
                self.assertTrue(res.read(), path)
        for path in ["/vendor/LICENSE-three.txt", "/vendor/../web.py", "/web.py", "/vendor/", "/vendor/nothing.js"]:
            with self.assertRaises(urllib.error.HTTPError, msg=path) as caught:
                self.get(path)
            self.assertEqual(caught.exception.code, 404, path)


class DeleteTests(Base):
    def test_delete_removes_file_index_line_and_held_copies(self):
        store.edit(self.paths, "logger-project", "tide logger", "Housing printed.")       # leaves a copy in holding
        store.propose(self.paths, "logger-project", "tide logger", "project", "Old idea.")
        store.reject(self.paths, "logger-project")                                         # and a rejected one
        unrelated = store._holding_path(self.paths.replaced_dir, "logger-project-notes")   # similar name: must stay
        unrelated.write_text("keep", encoding="utf-8")
        plan = store.delete_plan(self.paths, "logger-project")
        self.assertEqual((plan["file"], plan["indexed"], plan["copies"]), ("logger-project.md", True, 2))
        done = store.delete(self.paths, "logger-project", plan["mtime"])
        self.assertEqual(done["copies"], 2)
        self.assertFalse((self.paths.memory_dir / "logger-project.md").exists())
        self.assertNotIn("logger-project.md", self.paths.index_file.read_text(encoding="utf-8"))
        self.assertIn("comms-style.md", self.paths.index_file.read_text(encoding="utf-8"))
        self.assertEqual(store.held_copies(self.paths, "logger-project"), [])
        self.assertTrue(unrelated.exists())

    def test_delete_takes_only_its_link_out_of_a_grouped_line(self):
        self.paths.index_file.write_text("# Index\n\n## Projects\n- Tide (club): [a](comms-style.md) · "
                                         "[b](logger-project.md) · [c](c.md)\n", encoding="utf-8")
        store.delete(self.paths, "logger-project")
        self.assertIn("- Tide (club): [a](comms-style.md) · [c](c.md)", self.paths.index_file.read_text(encoding="utf-8"))

    def test_delete_refuses_when_file_changed_since_confirmed(self):
        plan = store.delete_plan(self.paths, "comms-style")
        with self.assertRaises(ValueError):
            store.delete(self.paths, "comms-style", plan["mtime"] - 10)
        self.assertTrue((self.paths.memory_dir / "comms-style.md").exists())


class SafeWritingTests(Base):
    """Saving, approving and editing never lose a version and never change line endings."""

    def assertLF(self, path):
        data = path.read_bytes()
        self.assertNotIn(b"\r", data, path.name)

    def test_files_are_written_with_plain_newlines(self):
        target = store.save(self.paths, "likes-tea", "drinks tea", "user", "Line one.\r\nLine two.", "Who Sam is")
        self.assertLF(target)
        self.assertLF(self.paths.index_file)
        store.save(self.paths, "likes-tea", "drinks green tea", "user", "Line one.\r\nLine three.")
        self.assertLF(target)
        queued = store.propose(self.paths, "gym-days", "lifts", "user", "Mon\r\nWed\r\nFri")
        self.assertLF(queued)
        text = queued.read_text(encoding="utf-8").replace("Fri", "Fri\nSat").replace("\n", "\r\n")
        approved = store.approve(self.paths, "gym-days", "Who Sam is", text=text)
        self.assertLF(approved)
        self.assertEqual(store.find_memory(self.paths, "gym-days")["body"], "Mon\nWed\nFri\nSat\n")
        store.edit(self.paths, "gym-days", "lifts four days", "Mon\r\nWed\r\nFri\r\nSun")
        self.assertLF(approved)
        store.save(self.paths, "gym-days", "lifts four days", "user", "Mon\nTue")
        self.assertLF(approved)
        self.assertLF(self.paths.index_file)
        for kept in self.paths.replaced_dir.glob("*.md"):
            self.assertLF(kept)

    def test_windows_line_endings_are_read_as_plain_newlines(self):
        path = self.paths.memory_dir / "crlf.md"
        path.write_bytes(b'---\r\nname: crlf\r\ndescription: "made on windows"\r\n---\r\n\r\nBody.\r\nMore.\r\n')
        mem = store.parse_memory(path)
        self.assertEqual((mem["description"], mem["body"]), ("made on windows", "Body.\nMore.\n"))
        self.assertNotIn("\r", mem["raw"])
        self.paths.index_file.write_bytes(MEMORY_INDEX.replace("\n", "\r\n").encode("utf-8"))
        self.assertNotIn("\r", store.read_index(self.paths))
        self.assertEqual(store.index_sections(self.paths), ["Who Sam is", "Projects"])

    def test_quick_saves_keep_every_old_version(self):
        for n in range(3):
            store.save(self.paths, "likes-tea", "drinks tea", "user", f"Version {n}.", "Who Sam is")
        kept = sorted(p.read_text(encoding="utf-8") for p in self.paths.replaced_dir.glob("likes-tea.*.md"))
        self.assertEqual(len(kept), 2)
        self.assertTrue(any("Version 0." in k for k in kept) and any("Version 1." in k for k in kept))
        for n in range(3):
            store.edit(self.paths, "comms-style", "direct", f"Edit {n}.")
        kept = [p.read_text(encoding="utf-8") for p in self.paths.replaced_dir.glob("comms-style.*.md")]
        self.assertEqual(len(kept), 3)
        for text in ("blunt answers", "Edit 0.", "Edit 1."):
            self.assertTrue(any(text in k for k in kept), text)
        for n in range(2):
            store.propose(self.paths, f"guess", "a guess", "user", f"Guess {n}.")
            store.reject(self.paths, "guess")
        self.assertEqual(len(list(self.paths.rejected_dir.glob("guess.*.md"))), 2)

    def test_save_leaves_a_queued_proposal_alone(self):
        queued = store.propose(self.paths, "likes-tea", "drinks tea", "user", "Queued: Sam drinks tea.", "he said so")
        store.save(self.paths, "likes-tea", "drinks coffee", "user", "Saved: Sam drinks coffee.", "Who Sam is")
        self.assertIn("Queued: Sam drinks tea.", queued.read_text(encoding="utf-8"))
        self.assertIn("Saved: Sam drinks coffee.", (self.paths.memory_dir / "likes-tea.md").read_text(encoding="utf-8"))
        self.assertEqual(store.list_inbox(self.paths)[0]["replaces"], "likes-tea.md")

    def test_a_second_proposal_keeps_the_first_in_holding(self):
        store.propose(self.paths, "likes-tea", "drinks tea", "user", "First guess.")
        store.propose(self.paths, "likes-tea", "drinks tea", "user", "Second guess.")
        self.assertIn("Second guess.", (self.paths.inbox_dir / "likes-tea.md").read_text(encoding="utf-8"))
        kept = [p.read_text(encoding="utf-8") for p in self.paths.replaced_dir.glob("likes-tea.*.md")]
        self.assertTrue(any("First guess." in k for k in kept))

    def test_edit_keeps_frontmatter_after_a_byte_order_mark(self):
        path = self.paths.memory_dir / "comms-style.md"
        path.write_bytes(b"\xef\xbb\xbf" + path.read_bytes().replace(b"metadata:", b"originSessionId: abc\nmetadata:"))
        mem = store.find_memory(self.paths, "comms-style")
        self.assertEqual((mem["type"], mem["description"]), ("user", "direct, lead with the risk"))
        store.edit(self.paths, "comms-style", "plain", "New body.")
        saved = path.read_text(encoding="utf-8-sig")
        self.assertTrue(saved.startswith("---\nname: comms-style\n"), saved)
        self.assertEqual(saved.count("---"), 2)
        self.assertIn("originSessionId: abc", saved)
        self.assertIn('description: "plain"', saved)

    def test_approve_with_bad_text_leaves_the_proposal_as_it_was(self):
        queued = store.propose(self.paths, "likes-tea", "drinks tea", "user", "Sam drinks tea.")
        before = queued.read_bytes()
        with self.assertRaises(ValueError):
            store.approve(self.paths, "likes-tea", "Who Sam is", text="no frontmatter, so no description")
        self.assertEqual(queued.read_bytes(), before)
        self.assertFalse((self.paths.memory_dir / "likes-tea.md").exists())

    def test_section_and_title_cannot_add_lines_to_a_flat_index(self):
        self.paths.index_file.write_text("# Memory index\n- [Comms style](comms-style.md) — direct\n", encoding="utf-8")
        store.save(self.paths, "likes-tea", "drinks tea", "user", "Tea.", section="Drinks\n- [Fake](fake.md) — x",
                   title="Tea\r\n## Planted")
        lines = self.paths.index_file.read_text(encoding="utf-8").splitlines()
        self.assertFalse([l for l in lines if l.startswith("- [Fake]") or l.startswith("## Planted")], lines)
        self.assertEqual(len([l for l in lines if l.startswith("## ")]), 1)
        self.assertEqual(len([l for l in lines if "(likes-tea.md)" in l]), 1)
        self.paths.index_file.write_text("# Memory index\n- [Comms style](comms-style.md) — direct\n", encoding="utf-8")
        store.save(self.paths, "likes-milk", "drinks milk", "user", "Milk.", section="## Drinks")
        self.assertIn("## Drinks", self.paths.index_file.read_text(encoding="utf-8").splitlines())
        self.assertNotIn("## ## Drinks", self.paths.index_file.read_text(encoding="utf-8"))


class OddTranscriptTests(Base):
    """One strange record or file must not stop the rest from being indexed."""

    def _write(self, name, *lines):
        path = self.paths.projects_dir / "-home-sam-code-website" / f"{name}.jsonl"
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return path

    def test_malformed_records_are_skipped(self):
        self._write("sess-a-odd",
                    json.dumps(["ai-title"]),
                    json.dumps({"type": "ai-title", "aiTitle": 42}),
                    json.dumps({"type": "user", "message": "a plain string message"}),
                    json.dumps({"type": "user", "message": {"content": [{"type": "text", "text": None}]}}),
                    record("user", "the pelican survey is odd", cwd=["not", "a", "string"]),
                    record("assistant", "the pelican count was nine", timestamp=None),
                    json.dumps({"type": "user", "message": {"content": 5}, "timestamp": "2026-12-01T10:00:00Z"}))
        self._write("sess-b-good", record("user", "the heron survey is fine"))
        index.refresh_sessions(self.paths, self.db)
        self.assertTrue(search.search(self.db, "heron", "sessions")["sessions"])
        results = search.search(self.db, "pelican", "sessions")
        self.assertTrue(results["sessions"])
        text = search.format_results(results, "pelican")
        self.assertIn("pelican", text)
        tools = Tools(self.paths)
        hit = next(h for h in results["sessions"] if h["role"] == "assistant")
        self.assertIn("nine", tools.call("session_read", {"session_id": hit["ref"], "message": hit["idx"]}))

    def test_a_file_that_fails_is_not_retried_and_does_not_stop_the_rest(self):
        from unittest import mock
        self._write("sess-a-breaks", record("user", "the osprey nest"))
        self._write("sess-b-good", record("user", "the heron survey is fine"))
        real = index.read_session

        def flaky(path):
            if path.stem == "sess-a-breaks":
                raise RuntimeError("unexpected")
            return real(path)
        with mock.patch.object(index, "read_session", flaky):
            index.refresh_sessions(self.paths, self.db)
            self.assertTrue(search.search(self.db, "heron", "sessions")["sessions"])
            self.assertEqual(index.refresh_sessions(self.paths, self.db)["files_indexed"], 0)

    def test_format_results_tolerates_missing_fields(self):
        results = {"memories": [{"ref": "memory:/x:note", "role": None, "ts": None, "snippet": None}],
                   "sessions": [{"ref": "s", "idx": 0, "role": "user", "ts": None, "project": None, "title": None,
                                 "snippet": "hello"}]}
        text = search.format_results(results, "hello")
        self.assertIn("note", text)
        self.assertIn("hello", text)


class ServerRobustnessTests(Base):
    def test_requests_that_are_not_objects_get_an_error_and_the_server_keeps_going(self):
        lines = ["[1, 2]", '"text"', "7", "null",
                 json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": [1]}),
                 json.dumps({"jsonrpc": "2.0", "id": 2, "method": "initialize", "params": "x"}),
                 json.dumps({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                             "params": {"name": "memory_read", "arguments": ["comms-style"]}}),
                 json.dumps({"jsonrpc": "2.0", "id": 4, "method": "ping"})]
        stdout = io.BytesIO()
        serve(self.paths, io.BytesIO(("\n".join(lines) + "\n").encode("utf-8")), stdout)
        replies = [json.loads(line) for line in stdout.getvalue().decode("utf-8").splitlines()]
        self.assertEqual([r.get("error", {}).get("code") for r in replies[:6]], [-32600] * 6)
        self.assertEqual([r["id"] for r in replies[4:]], [1, 2, 3, 4])
        self.assertTrue(replies[6]["result"]["isError"])
        self.assertEqual(replies[7]["result"], {})

    def test_session_read_description_names_the_real_tool(self):
        from hippocampus.server import TOOLS
        names = {t["name"] for t in TOOLS}
        for tool in TOOLS:
            for word in re.findall(r"\b(?:memory|session|hippocampus)_[a-z]+\b", tool["description"]):
                self.assertIn(word, names, tool["name"])


class DemoSiteTests(unittest.TestCase):
    def test_static_demo_holds_only_the_demo(self):
        """The read-only demo site is the app's own files plus the made-up data, with no path from this machine."""
        import importlib.util
        spec = importlib.util.spec_from_file_location("make_demo_site", ROOT / "tools" / "make_demo_site.py")
        tool = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(tool)
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            out = tool.build(Path(tmp) / "site")
            for name in ["index.html", "app.js", "brain3d.js", "brain.bin", "style.css", "favicon.ico", "demo-shim.js",
                         "vendor/three.module.js", "vendor/LICENSE-freesurfer.txt", "vendor/NOTICE-brain.txt"]:
                self.assertTrue((out / name).is_file(), name)
            self.assertIn("demo-shim.js", (out / "index.html").read_text(encoding="utf-8"))
            text = (out / "state.json").read_text(encoding="utf-8")
            state = json.loads(text)
            self.assertTrue(state["demo"])
            self.assertEqual((state["memory_dir"], state["folders"]), ("the demo folder", []))
            self.assertEqual(len(state["memories"]), 34)
            self.assertTrue(state["sessions"])
            for private in (str(Path.home()), json.dumps(str(Path.home()))[1:-1], "hippocampus-demo-"):
                self.assertNotIn(private, text)


if __name__ == "__main__":
    unittest.main()
