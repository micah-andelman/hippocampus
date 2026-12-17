"""Regression tests for bugs found in review: each test failed before its fix.

Temp folders and made-up notes only; nothing touches real memory.
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hippocampus import store  # noqa: E402
from hippocampus.config import Paths  # noqa: E402

INDEX = "# Memory index\n\n## Work\n- [My day job](role.md) — works at the aquarium\n\n## Projects\n"


def note(name, description, body, mem_type="user"):
    return f'---\nname: {name}\ndescription: "{description}"\nmetadata:\n  type: {mem_type}\n---\n\n{body}\n'


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        root = Path(self.tmp.name)
        self.paths = Paths(memory_dir=root / "memory", projects_dir=root / "projects", data_dir=root / "data")
        self.paths.memory_dir.mkdir()
        self.paths.index_file.write_text(INDEX, encoding="utf-8")
        (self.paths.memory_dir / "role.md").write_text(note("role", "works at the aquarium", "Feeds the otters."),
                                                       encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()


class ApproveKeepsTitleTest(Base):
    def test_approving_a_replacement_keeps_the_title_the_user_gave_it(self):
        store.propose(self.paths, "role", "runs the aquarium's otter exhibit", "user", "Runs the otter exhibit now.")
        store.approve(self.paths, "role", "Work")
        index_text = self.paths.index_file.read_text(encoding="utf-8")
        self.assertIn("- [My day job](role.md) — runs the aquarium's otter exhibit", index_text)
        self.assertEqual(index_text.count("(role.md)"), 1)

    def test_an_explicit_title_still_wins(self):
        store.propose(self.paths, "role", "runs the otter exhibit", "user", "Runs it.")
        store.approve(self.paths, "role", "Work", title="Job")
        self.assertIn("- [Job](role.md)", self.paths.index_file.read_text(encoding="utf-8"))


class FileNameWinsTest(Base):
    """A note's `name:` can match another note's file name (a copied or renamed file). A file name must win."""

    def setUp(self):
        super().setUp()
        self.old = self.paths.memory_dir / "a-copy.md"
        self.old.write_text(note("notes", "an older copy", "Old text."), encoding="utf-8")
        self.real = self.paths.memory_dir / "notes.md"
        self.real.write_text(note("garden-notes", "the real one", "Tomatoes by the fence."), encoding="utf-8")
        stamp = self.real.stat().st_mtime
        os.utime(self.old, (stamp, stamp))                   # copied files keep their time

    def test_lookup_by_file_name_finds_that_file(self):
        self.assertEqual(store.find_memory(self.paths, "notes.md")["file"], "notes.md")
        self.assertEqual(store.find_memory(self.paths, "notes")["file"], "notes.md")
        self.assertEqual(store.find_memory(self.paths, "garden-notes")["file"], "notes.md")   # by name still works

    def test_delete_by_file_name_removes_that_file_and_no_other(self):
        plan = store.delete_plan(self.paths, "notes.md")
        store.delete(self.paths, plan["file"], plan["mtime"])
        self.assertFalse(self.real.exists())
        self.assertTrue(self.old.exists())


class PageSendsFileNamesTest(Base):
    """`alpha.md` is called "Alpha project"; `zeta.md` has `name: alpha`. Acting on zeta must reach zeta.md."""

    def setUp(self):
        super().setUp()
        (self.paths.memory_dir / "alpha.md").write_text(note("Alpha project", "the first", "A."), encoding="utf-8")
        (self.paths.memory_dir / "zeta.md").write_text(note("alpha", "the last", "Z."), encoding="utf-8")

    def test_the_server_resolves_a_file_name_to_that_file(self):
        import threading
        import urllib.request
        from hippocampus.web import make_server
        server = make_server(self.paths, 0)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            req = urllib.request.Request(f"http://127.0.0.1:{server.server_address[1]}/api/delete-check",
                                         data=json.dumps({"name": "zeta.md"}).encode(), method="POST",
                                         headers={"Content-Type": "application/json", "X-Hippocampus": "1"})
            with urllib.request.urlopen(req) as res:
                self.assertEqual(json.loads(res.read())["file"], "zeta.md")
        finally:
            server.shutdown()
            server.server_close()

    def test_the_page_sends_the_file_name_not_the_name_field(self):
        app = (Path(store.__file__).with_name("app.js")).read_text(encoding="utf-8")
        for call in ("/api/edit', { name: m.name", "/api/delete-check', { name: m.name", "/api/restore', { name: m.name",
                     "/api/history?name=' + encodeURIComponent(m.name)", "/api/edit', { name: node.m.name",
                     "/api/reviewed', { name })", "/api/reviewed', { name: o.name })"):
            self.assertNotIn(call, app)
        for call in ("/api/edit', { name: m.file", "/api/delete-check', { name: m.file", "/api/restore', { name: m.file",
                     "/api/history?name=' + encodeURIComponent(m.file)"):
            self.assertIn(call, app)


class OddModelReplyTest(Base):
    """`hippocampus nightly` reads JSON a model wrote. A list or object where a key belongs must not crash it."""

    def test_digest_skips_a_memory_whose_session_is_not_text(self):
        import time
        from hippocampus import digest
        path = self.paths.projects_dir / "p" / "one.jsonl"
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({"type": "user", "message": {"content": "please always answer in metric units"},
                                    "timestamp": "2026-01-01T00:00:00Z"}) + "\n", encoding="utf-8")
        old = time.time() - 3 * 3600
        os.utime(path, (old, old))
        reply = json.dumps({"sessions": {"s1": "Talked units."}, "memories": [
            {"session": ["s1"], "name": "metric", "description": "d", "type": "user", "body": "b",
             "quote": "please always answer in metric units"}]})
        got = digest.run(self.paths, runner=lambda prompt: reply)
        self.assertEqual((got["sessions"], got["drafts"]), (1, []))

    def test_disagreement_check_skips_a_pair_key_that_is_not_text(self):
        from hippocampus import digest
        store.save(self.paths, "launch-a", "robot launch date plan", "project", "March.", section="Projects")
        store.save(self.paths, "launch-b", "robot launch date plan too", "project", "May.", section="Projects")
        reply = json.dumps({"disagree": [{"pair": ["p1"], "what": "x"}]})
        self.assertEqual(digest.check_disagreements(self.paths, lambda prompt: reply)["found"], 0)

    def test_merge_skips_ids_that_are_not_text(self):
        from hippocampus import patterns
        state = {"patterns": [{"id": "p1", "name": "a", "sessions": [{"id": "x"}]},
                              {"id": "p2", "name": "b", "sessions": [{"id": "y"}]}]}
        for reply in ({"merge": [{"keep": ["p1"], "drop": ["p2"]}]}, {"merge": [{"keep": "p1", "drop": [["p2"]]}]},
                      {"merge": [{"keep": "p1", "drop": 2}]}, {"merge": 5}):
            self.assertEqual(patterns.merge_duplicates(state, lambda prompt: json.dumps(reply)), 0)
        self.assertEqual(len(state["patterns"]), 2)


class SecretCheckTest(unittest.TestCase):
    def test_settings_named_like_environment_variables_are_caught(self):
        from hippocampus import cloud
        for secret in ("DB_PASSWORD=hunter2abc123xyz", "client_secret: 9f8e7d6c5b4a3f2e1d",
                       "SECRET_KEY=made-up-a1b2c3d4e5f6", "GITHUB_TOKEN=abcdef1234567890abcd",
                       "aws_secret_access_key = abcdEXAMPLE1234567890abcdEXAMPLE12345678",
                       '"api_key": "abcd1234efgh5678ijkl"', "sk_live_" + "a1B2" * 6, "rk_test_" + "a1B2" * 6):
            self.assertTrue(cloud.secret_reason(secret), secret)

    def test_ordinary_words_near_a_colon_still_pass(self):
        from hippocampus import cloud
        for ordinary in ("max_tokens: 4096", "Secretary: the front desk", "token_budget: about 2000 words",
                         "password_policy: twelve characters minimum", "pk_live_ keys are publishable"):
            self.assertEqual(cloud.secret_reason(ordinary), "", ordinary)


class InboxByFileNameTest(Base):
    """A hand-placed inbox file whose name does not slugify to itself can still be approved and rejected."""

    def place(self, file_name, text):
        self.paths.inbox_dir.mkdir(parents=True, exist_ok=True)
        (self.paths.inbox_dir / file_name).write_text(text, encoding="utf-8")

    def test_approve_by_file_name_with_no_name_line(self):
        self.place("My Note.md", '---\ndescription: "likes tea"\n---\n\nDrinks green tea.\n')
        target = store.approve(self.paths, "My Note.md", "Work")
        self.assertEqual(target.name, "my-note.md")
        self.assertIn("green tea", target.read_text(encoding="utf-8"))
        self.assertFalse((self.paths.inbox_dir / "My Note.md").exists())

    def test_reject_by_file_name(self):
        self.place("My Note.md", '---\ndescription: "likes tea"\n---\n\nDrinks green tea.\n')
        moved = store.reject(self.paths, "My Note.md")
        self.assertTrue(moved.is_file())
        self.assertFalse((self.paths.inbox_dir / "My Note.md").exists())

    def test_approve_by_file_name_replaces_the_memory_its_name_field_names(self):
        self.place("odd-file.md", note("role", "runs the otter exhibit", "Runs it now."))
        target = store.approve(self.paths, "odd-file.md", "Work")
        self.assertEqual(target.name, "role.md")
        self.assertIn("Runs it now", target.read_text(encoding="utf-8"))

    def test_names_still_work_and_paths_are_refused(self):
        store.propose(self.paths, "tea", "likes tea", "user", "Drinks green tea.")
        self.assertEqual(store.approve(self.paths, "tea", "Work").name, "tea.md")
        with self.assertRaises(FileNotFoundError):
            store.reject(self.paths, "../memory/role.md")
        self.assertTrue((self.paths.memory_dir / "role.md").is_file())

    def test_the_page_sends_the_inbox_file_name(self):
        app = (Path(store.__file__).with_name("app.js")).read_text(encoding="utf-8")
        self.assertIn("/api/approve', { name: item.file || item.name", app)
        self.assertIn("/api/reject', { name: item.file || item.name }", app)


def serve(paths):
    """A running app server for `paths` and a post(path, body) -> (status, reply) to call it with."""
    import threading
    import urllib.error
    import urllib.request
    from hippocampus.web import make_server
    server = make_server(paths, 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def post(path, body):
        req = urllib.request.Request(f"http://127.0.0.1:{server.server_address[1]}{path}",
                                     data=json.dumps(body).encode(), method="POST",
                                     headers={"Content-Type": "application/json", "X-Hippocampus": "1"})
        try:
            with urllib.request.urlopen(req) as res:
                return res.status, json.loads(res.read())
        except urllib.error.HTTPError as err:
            return err.code, json.loads(err.read())
    return server, post


class DropTheLinkTest(Base):
    """Health's "Keep the words, drop the link" changes the text only, so it works on a note with no description."""

    def setUp(self):
        super().setUp()
        self.bare = self.paths.memory_dir / "bare.md"
        self.bare.write_text("---\nname: bare\nmetadata:\n  type: user\n---\n\nSee [[gone]] for more.\n", encoding="utf-8")
        self.loose = self.paths.memory_dir / "loose.md"
        self.loose.write_text("No frontmatter, and a [[gone]] link.\n", encoding="utf-8")

    def test_the_server_saves_new_text_for_a_note_with_no_description(self):
        server, post = serve(self.paths)
        try:
            status, reply = post("/api/edit", {"name": "bare.md", "body": "See gone for more.",
                                               "mtime": self.bare.stat().st_mtime})
            self.assertEqual((status, reply.get("file")), (200, "bare.md"), reply)
            status, reply = post("/api/edit", {"name": "loose.md", "body": "No frontmatter, and a gone link."})
            self.assertEqual(status, 200, reply)
        finally:
            server.shutdown()
            server.server_close()
        # only the text changed: no description was made up, and the frontmatter is as it was
        self.assertEqual(self.bare.read_text(encoding="utf-8"),
                         "---\nname: bare\nmetadata:\n  type: user\n---\n\nSee gone for more.\n")
        self.assertEqual(self.loose.read_text(encoding="utf-8"), "No frontmatter, and a gone link.\n")
        self.assertEqual(len(store.history(self.paths, "bare")), 1)          # the earlier version is kept

    def test_a_text_only_edit_keeps_the_description_there_is(self):
        store.edit(self.paths, "role", None, "Feeds the otters and the seals.")
        mem = store.find_memory(self.paths, "role")
        self.assertEqual((mem["description"], mem["body"].strip()), ("works at the aquarium", "Feeds the otters and the seals."))

    def test_the_edit_form_still_needs_a_description_and_every_edit_needs_text(self):
        with self.assertRaises(ValueError):
            store.edit(self.paths, "role", "", "Some text.")                 # the form sent an empty description
        with self.assertRaises(ValueError):
            store.edit(self.paths, "role", None, "  ")

    def test_the_page_sends_no_description_when_it_drops_a_link(self):
        app = (Path(store.__file__).with_name("app.js")).read_text(encoding="utf-8")
        self.assertIn("post('/api/edit', { name: node.m.file, mtime: node.m.mtime, body })", app)


class TitleWithNoLatinLettersTest(Base):
    """A new memory's file is named after its title; a title with nothing to name it by says so in plain words."""

    def test_the_refusal_talks_about_the_title(self):
        server, post = serve(self.paths)
        try:
            for title in ("日本語", "!!!"):
                status, reply = post("/api/create", {"title": title, "type": "user", "body": "Some text.", "section": "Work"})
                self.assertEqual(status, 400)
                self.assertIn("title", reply["error"])
                self.assertNotIn("name must contain", reply["error"])
            status, reply = post("/api/create", {"title": "Café ☕", "type": "user", "body": "Some text.", "section": "Work"})
            self.assertEqual((status, reply.get("file")), (200, "caf.md"), reply)      # accents are dropped, as before
        finally:
            server.shutdown()
            server.server_close()


class PlainErrorsTest(Base):
    """A change that fails for a reason of the system's is explained, not shown as "[Errno 17] ...: '/full/path'"."""

    def test_a_system_error_is_put_into_words(self):
        self.paths.data_dir.mkdir(parents=True, exist_ok=True)
        self.paths.replaced_dir.parent.mkdir(parents=True, exist_ok=True)
        self.paths.replaced_dir.write_text("a file where the holding folder should be", encoding="utf-8")
        server, post = serve(self.paths)
        try:
            status, reply = post("/api/edit", {"name": "role.md", "description": "d", "body": "New text."})
            self.assertEqual(status, 400)
            self.assertNotIn("[Errno", reply["error"])
            self.assertNotIn("[WinError", reply["error"])
            self.assertNotIn(str(self.paths.data_dir), reply["error"])        # the file's name, not its whole path
            self.assertIn("try again", reply["error"])
            status, reply = post("/api/edit", {"body": "No name sent."})
            self.assertEqual((status, reply["error"]), (400, "The request is missing name"))
            status, reply = post("/api/edit", {"name": "nobody.md", "description": "d", "body": "b"})
            self.assertEqual(reply["error"], "no memory called 'nobody.md'")   # the app's own refusals are unchanged
        finally:
            server.shutdown()
            server.server_close()
        self.assertIn("Feeds the otters", (self.paths.memory_dir / "role.md").read_text(encoding="utf-8"))


class ListInIndexTest(Base):
    """Health's "List it in MEMORY.md" for a file the index does not mention. (The page used to say "open it and
    save it again", which never added the line.)"""

    def setUp(self):
        super().setUp()
        (self.paths.memory_dir / "orphan_note.md").write_text(note("orphan_note", "found in a drawer", "Old text."), encoding="utf-8")
        (self.paths.memory_dir / "café.md").write_text("# Where the good coffee is\n\nBy the harbour.\n", encoding="utf-8")
        (self.paths.memory_dir / "blank.md").write_text("", encoding="utf-8")

    def test_the_server_adds_the_line_and_leaves_the_file_alone(self):
        before = (self.paths.memory_dir / "orphan_note.md").read_bytes()
        server, post = serve(self.paths)
        try:
            status, reply = post("/api/list", {"name": "orphan_note.md", "section": "Projects"})
            self.assertEqual(status, 200, reply)
            status, reply = post("/api/list", {"name": "café.md", "section": "Work"})       # no frontmatter, accented name
            self.assertEqual(status, 200, reply)
            status, reply = post("/api/list", {"name": "orphan_note.md", "section": "Nowhere"})
            self.assertEqual(status, 200, reply)                                            # already listed: nothing to do
            status, reply = post("/api/list", {"name": "blank.md", "section": "Work"})
            self.assertEqual(status, 400)
            self.assertIn("empty", reply["error"])
        finally:
            server.shutdown()
            server.server_close()
        index = self.paths.index_file.read_text(encoding="utf-8")
        self.assertIn("## Projects\n- [Orphan note](orphan_note.md) — found in a drawer\n", index)
        self.assertIn("- [My day job](role.md) — works at the aquarium\n- [Café](café.md) — Where the good coffee is\n", index)
        self.assertEqual(index.count("orphan_note.md"), 1)
        self.assertEqual((self.paths.memory_dir / "orphan_note.md").read_bytes(), before)
        from hippocampus import review
        self.assertEqual(review.review(self.paths)["not_in_index"], ["blank.md"])

    def test_it_needs_a_real_section_when_the_index_has_sections(self):
        with self.assertRaises(ValueError):
            store.list_in_index(self.paths, "orphan_note.md", "Nowhere")
        with self.assertRaises(ValueError):
            store.list_in_index(self.paths, "orphan_note.md")
        self.assertNotIn("orphan_note.md", self.paths.index_file.read_text(encoding="utf-8"))

    def test_the_page_offers_it(self):
        app = (Path(store.__file__).with_name("app.js")).read_text(encoding="utf-8")
        self.assertIn("post('/api/list', { name: f,", app)
        self.assertNotIn("save it again to add its line", app)


if __name__ == "__main__":
    unittest.main()


class MergeOverlapTest(Base):
    """Health's "Two memories on the same subject" offers a merge, not only advice."""

    def setUp(self):
        super().setUp()
        mem = self.paths.memory_dir
        (mem / "role-notes.md").write_text(note("role-notes", "more on the aquarium job", "Feeds the otters.\nWorks weekends."),
                                           encoding="utf-8")
        (mem / "pets.md").write_text(note("pets", "pets", "See [[role-notes|the job]] and [[role-notes#hours]]."),
                                     encoding="utf-8")
        with open(self.paths.index_file, "a", encoding="utf-8") as f:
            f.write("- [Role notes](role-notes.md) — more\n- [Pets](pets.md) — pets\n")

    def test_merge_keeps_one_holds_the_other_and_relinks(self):
        from hippocampus import review
        done = store.merge(self.paths, "role", "role-notes", "Feeds the otters.\nWorks weekends.", "aquarium job")
        mem = self.paths.memory_dir
        self.assertFalse((mem / "role-notes.md").exists())
        self.assertTrue(Path(done["held_at"]).is_file())                 # moved to holding, not deleted
        self.assertIn("Works weekends.", (mem / "role.md").read_text(encoding="utf-8"))
        index = self.paths.index_file.read_text(encoding="utf-8")
        self.assertNotIn("role-notes.md", index)
        self.assertIn("(role.md) — aquarium job", index)
        self.assertIn("[[role|the job]] and [[role#hours]]", (mem / "pets.md").read_text(encoding="utf-8"))
        self.assertEqual(store.history(self.paths, "role")[0]["body"].strip(), "Feeds the otters.")
        self.assertFalse(review.review(self.paths)["broken_links"])

    def test_merge_refuses_a_note_changed_since_the_page_read_it(self):
        with self.assertRaises(ValueError):
            store.merge(self.paths, "role", "role-notes", "x", "y", drop_mtime=1.0)
        self.assertTrue((self.paths.memory_dir / "role-notes.md").exists())

    def test_keep_both_stops_the_question(self):
        from hippocampus import review
        (self.paths.memory_dir / "role-two.md").write_text(note("role-two", "works at the aquarium", "x"), encoding="utf-8")
        self.assertTrue(any({o["a"], o["b"]} == {"role", "role-two"} for o in review.review(self.paths)["possible_overlaps"]))
        review.keep_apart(self.paths, "role-two", "role")
        self.assertFalse(any({o["a"], o["b"]} == {"role", "role-two"} for o in review.review(self.paths)["possible_overlaps"]))


class HealthCountsOnlyDecisionsTest(Base):
    """Notes that only share a subject are a tidy-up, listed once per subject and left out of the count."""

    def write(self, name, description, mem_type="user", body="x"):
        (self.paths.memory_dir / f"{name}.md").write_text(note(name, description, body, mem_type), encoding="utf-8")

    def setUp(self):
        super().setUp()
        self.write("kiln-glaze-recipes", "glaze mixes for the pottery kiln")
        self.write("kiln-firing-log", "when each batch went into the kiln")
        self.write("kiln-repair-quote", "what fixing the kiln element costs")
        self.write("kiln-class-times", "evening pottery class schedule")

    def test_a_shared_subject_is_one_optional_row_not_a_pair_each(self):
        from hippocampus import review
        report = review.review(self.paths)
        self.assertFalse([o for o in report["possible_overlaps"] if o["a"].startswith("kiln")])
        kiln = [g for g in report["subjects"] if g["subject"] == "kiln"]
        self.assertEqual(len(kiln), 1)
        self.assertEqual(len(kiln[0]["notes"]), 4)
        self.assertEqual(report["needs_you"], 0)              # unlisted notes and subjects are fixed by the tidy-up
        self.assertIn("do not raise", review.format_review(report))

    def test_leaving_a_subject_hides_it_until_it_gains_a_note(self):
        from hippocampus import review
        review.keep_subject(self.paths, "kiln", 4)
        self.assertFalse([g for g in review.review(self.paths)["subjects"] if g["subject"] == "kiln"])
        self.write("kiln-shelf-sizes", "shelf sizes inside the kiln")
        self.assertTrue([g for g in review.review(self.paths)["subjects"] if g["subject"] == "kiln"])

    def test_two_notes_sharing_only_a_first_word_are_not_a_subject(self):
        from hippocampus import review
        self.write("chat-export-steps", "how to download conversations")
        self.write("chat-vs-email", "which channel a reply should go to")
        self.assertFalse([g for g in review.review(self.paths)["subjects"] if g["subject"] == "chat"])

    def test_stale_notes_on_one_subject_are_asked_about_once(self):
        from datetime import date
        from hippocampus import review
        for name in ("kiln-glaze-recipes", "kiln-firing-log", "kiln-repair-quote"):
            self.write(name, "old kiln note from 2020-01-05", "project", "As of 2020-01-05 the kiln plan stands.")
        report = review.review(self.paths, today=date(2026, 6, 1))
        kiln = [s for s in report["stale"] if s["subject"] == "kiln"]
        self.assertEqual(len(kiln), 3)
        lone = [s for s in report["stale"] if not s["subject"]]
        self.assertEqual(report["stale_asks"], 1 + len(lone))
        self.assertIn("ask once for all of them", review.format_review(report))


class ConsolidateTest(Base):
    """`hippocampus consolidate`: Claude says which notes are one topic; Hippocampus merges them without asking."""

    def write(self, name, description, body, section="Work"):
        store.save(self.paths, name, description, "project", body, section=section)

    def setUp(self):
        super().setUp()
        self.write("kiln-firing-log", "when each batch went into the kiln", "Batch 1 fired 2026-03-01.")
        self.write("kiln-repair-quote", "what fixing the kiln element costs", "Element repair quoted at $90.")
        self.write("kiln-class-times", "evening pottery class at the kiln studio", "Class is Tuesdays 7pm.")
        (self.paths.memory_dir / "pets.md").write_text(note("pets", "the cats", "Two cats. See [[kiln-repair-quote]]."),
                                                       encoding="utf-8")

    def reply(self, merges=(), conflicts=()):
        return lambda prompt: json.dumps({"merges": list(merges), "conflicts": list(conflicts)})

    def test_notes_on_one_topic_become_one_and_the_rest_go_to_holding(self):
        from hippocampus import consolidate
        merged = {"keep": "kiln-firing-log", "notes": ["kiln-firing-log", "kiln-repair-quote"],
                  "description": "the kiln: firings and repairs", "body": "Batch 1 fired 2026-03-01.\nElement repair quoted at $90."}
        got = consolidate.run(self.paths, runner=self.reply([merged]))
        self.assertEqual(got["merged"], [{"keep": "kiln-firing-log", "dropped": ["kiln-repair-quote"]}])
        self.assertIsNone(store.find_memory(self.paths, "kiln-repair-quote"))
        self.assertIn("$90", store.find_memory(self.paths, "kiln-firing-log")["body"])
        self.assertIsNotNone(store.find_memory(self.paths, "kiln-class-times"))      # Claude kept it separate
        self.assertTrue(list(self.paths.replaced_dir.glob("kiln-repair-quote.*.md")))  # held, not deleted
        self.assertIn("[[kiln-firing-log]]", (self.paths.memory_dir / "pets.md").read_text(encoding="utf-8"))
        self.assertNotIn("kiln-repair-quote.md", self.paths.index_file.read_text(encoding="utf-8"))

    def test_an_unchanged_group_is_asked_about_once(self):
        from hippocampus import consolidate
        calls = []
        runner = lambda prompt: calls.append(1) or json.dumps({"merges": [], "conflicts": []})   # noqa: E731
        consolidate.run(self.paths, runner=runner)
        consolidate.run(self.paths, runner=runner)
        self.assertEqual(len(calls), 1)

    def test_a_merge_that_does_not_fit_the_group_is_ignored(self):
        from hippocampus import consolidate
        bad = [{"keep": "pets", "notes": ["pets", "kiln-firing-log"], "description": "x", "body": "x"},
               {"keep": "kiln-firing-log", "notes": ["kiln-firing-log", "kiln-class-times"], "description": "x", "body": ""}]
        got = consolidate.run(self.paths, runner=self.reply(bad))
        self.assertEqual(got["merged"], [])
        self.assertEqual(len(store.list_memories(self.paths)), 5)

    def test_what_claude_cannot_settle_is_the_one_thing_that_asks_the_user(self):
        from hippocampus import consolidate, review
        clash = {"a": "kiln-class-times", "b": "kiln-firing-log", "what": "one says Tuesdays, the other Thursdays"}
        got = consolidate.run(self.paths, runner=self.reply(conflicts=[clash]))
        self.assertEqual(got["conflicts"], 1)
        report = review.review(self.paths)
        self.assertEqual([d["what"] for d in report["disagreements"]], [clash["what"]])
        self.assertEqual(report["needs_you"], 1)

    def test_structure_is_fixed_without_asking(self):
        from hippocampus import consolidate, review
        consolidate.run(self.paths, runner=self.reply())
        report = review.review(self.paths)
        self.assertEqual(report["not_in_index"], [])                 # pets.md was listed
        self.assertEqual(report["broken_links"], [])
        (self.paths.memory_dir / "kiln-class-times.md").unlink()
        (self.paths.memory_dir / "pets.md").write_text(note("pets", "the cats", "See [[gone-note|the old one]]."), encoding="utf-8")
        consolidate.fix_structure(self.paths)
        report = review.review(self.paths)
        self.assertEqual((report["index_points_to_missing"], report["broken_links"]), ([], []))
        self.assertIn("See the old one.", (self.paths.memory_dir / "pets.md").read_text(encoding="utf-8"))

    def test_a_conflict_with_a_note_merged_in_the_same_run_names_the_merged_note(self):
        from hippocampus import consolidate, review
        merged = {"keep": "kiln-firing-log", "notes": ["kiln-firing-log", "kiln-repair-quote"],
                  "description": "the kiln", "body": "Batch 1 fired 2026-03-01.\nElement repair quoted at $90."}
        clash = {"a": "kiln-class-times", "b": "kiln-repair-quote", "what": "two different studio addresses"}
        consolidate.run(self.paths, runner=self.reply([merged], [clash]))
        [d] = review.review(self.paths)["disagreements"]
        self.assertEqual({d["a"], d["b"]}, {"kiln-class-times", "kiln-firing-log"})
