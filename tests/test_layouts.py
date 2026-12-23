"""Tests for finding the memory folder, flat indexes, shared search index and the demo data."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from hippocampus import config, demo, index, review, search, store  # noqa: E402
from hippocampus.config import Paths  # noqa: E402
from hippocampus.web import memory_cards  # noqa: E402
from test_hippocampus import Base, memory  # noqa: E402


class ConfigTests(unittest.TestCase):
    def test_project_folder_name(self):
        self.assertEqual(config.encode_project("C:\\Users\\sam\\my app"), "C--Users-sam-my-app")
        self.assertEqual(config.encode_project("/home/sam/code/site_v2"), "-home-sam-code-site-v2")

    def test_memory_folder_resolution(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp)
            projects = root / "claude" / "projects"
            old, new = projects / "-home-sam-old" / "memory", projects / "-home-sam-new" / "memory"
            for folder, stamp in ((old, 1_000_000), (new, 2_000_000)):
                folder.mkdir(parents=True)
                (folder / "note.md").write_text("x", encoding="utf-8")
                os.utime(folder / "note.md", (stamp, stamp))
            (projects / "-home-sam-empty" / "memory").mkdir(parents=True)
            env = {"CLAUDE_CONFIG_DIR": str(root / "claude"), "HIPPOCAMPUS_DATA_DIR": str(root / "data")}
            with mock.patch.dict(os.environ, env):
                for key in ("HIPPOCAMPUS_MEMORY_DIR", "HIPPOCAMPUS_PROJECTS_DIR"):
                    os.environ.pop(key, None)
                self.assertEqual(config.discover_memory_dirs(), [new, old])        # newest first, empty skipped
                self.assertEqual(config.load_paths().memory_dir, new)              # most recently changed
                here = Path("/home/sam/old")
                self.assertEqual(config.load_paths(cwd=here).memory_dir.parent.name,
                                 config.encode_project(here))                       # follows the project
                (root / "claude" / "settings.json").write_text(
                    json.dumps({"autoMemoryDirectory": str(root / "shared")}), encoding="utf-8")
                self.assertEqual(config.load_paths(cwd=here).memory_dir, root / "shared")
                self.assertEqual(config.load_paths(root / "explicit").memory_dir, root / "explicit")


class FlatIndexTests(Base):
    """A MEMORY.md with no `## sections`, which is what Claude Code writes by default."""

    def setUp(self):
        super().setUp()
        self.paths.index_file.write_text("- [Comms style](comms-style.md) — direct\n", encoding="utf-8")

    def test_groups_fall_back_to_memory_types(self):
        cards, groups = memory_cards(self.paths, review.review(self.paths))
        self.assertEqual(groups, ["About you", "Projects"])
        by_name = {c["name"]: c for c in cards}
        self.assertTrue(by_name["comms-style"]["indexed"])
        self.assertFalse(by_name["logger-project"]["indexed"])

    def test_approve_appends_to_flat_index(self):
        store.propose(self.paths, "likes-tea", "drinks tea", "user", "He drinks tea.")
        store.approve(self.paths, "likes-tea", "")
        lines = self.paths.index_file.read_text(encoding="utf-8").splitlines()
        self.assertTrue(lines[-1].startswith("- [Likes tea](likes-tea.md)"))
        self.assertFalse(any(line.startswith("## ") for line in lines))


class SharedIndexTests(Base):
    def test_two_memory_folders_do_not_mix(self):
        other = Paths(memory_dir=Path(self.tmp.name) / "other", projects_dir=self.paths.projects_dir,
                      data_dir=self.paths.data_dir)
        other.memory_dir.mkdir()
        (other.memory_dir / "kayak.md").write_text(
            memory("kayak", "weekend kayaking", "user", "Paddles on Sundays."), encoding="utf-8")
        index.refresh_memories(other, self.db)
        index.refresh_memories(self.paths, self.db)          # must not drop the other folder's rows
        mine = search.search(self.db, "kayaking praise", "memories", vault=str(self.paths.memory_dir))["memories"]
        theirs = search.search(self.db, "kayaking praise", "memories", vault=str(other.memory_dir))["memories"]
        self.assertEqual([search.memory_name(h["ref"]) for h in mine], ["comms-style"])
        self.assertEqual([search.memory_name(h["ref"]) for h in theirs], ["kayak"])


class DemoTests(unittest.TestCase):
    def test_demo_folder_is_complete_and_healthy(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            paths = demo.build(Path(tmp))
            report = review.review(paths)
            self.assertEqual(report["total"], len(demo.MEMORIES))
            self.assertEqual(report["broken_links"], [])
            self.assertEqual(report["not_in_index"], [])
            self.assertEqual(report["inbox"], len(demo.INBOX))
            self.assertTrue(report["stale"])                 # some old ones, so the health view has content
            db = index.connect(paths)
            index.refresh_memories(paths, db)
            index.refresh_sessions(paths, db)
            found = search.search(db, "waterproof housing", vault=str(paths.memory_dir))
            db.close()
            self.assertTrue(found["memories"] and found["sessions"])


def indexed_session(case) -> Path:
    """A transcript in the fixture that has searchable rows (folder order differs between systems)."""
    for path in sorted(case.paths.projects_dir.glob("*/*.jsonl")):
        if case.db.execute("SELECT count(*) FROM rows WHERE ref=?", (path.stem,)).fetchone()[0]:
            return path
    raise AssertionError("the fixture has no indexed session")


class ProjectFolderTests(unittest.TestCase):
    """Which memory folder the tools Claude calls use, given where the session was started."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self.tmp.name).resolve()
        self.projects = self.root / "claude" / "projects"
        self.projects.mkdir(parents=True)
        self.env = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.root / "claude"),
                                                "HIPPOCAMPUS_DATA_DIR": str(self.root / "data")})
        self.env.start()
        for key in ("HIPPOCAMPUS_MEMORY_DIR", "HIPPOCAMPUS_PROJECTS_DIR"):
            os.environ.pop(key, None)

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def memory_for(self, folder: Path) -> Path:
        target = self.projects / config.encode_project(folder) / "memory"
        target.mkdir(parents=True)
        (target / "note.md").write_text("x", encoding="utf-8")
        return target

    def test_new_project_never_shows_another_projects_memories(self):
        self.memory_for(self.root / "code" / "other")
        fresh = self.root / "code" / "fresh"
        fresh.mkdir(parents=True)
        chosen = config.load_paths(cwd=fresh).memory_dir
        self.assertEqual(chosen.parent.name, config.encode_project(fresh))
        self.assertEqual(store.list_memories(config.load_paths(cwd=fresh)), [])

    def test_folders_inside_a_repository_share_its_memory(self):
        repo = self.root / "code" / "site"
        (repo / ".git").mkdir(parents=True)
        (repo / "src" / "deep").mkdir(parents=True)
        expected = self.memory_for(repo)
        self.assertEqual(config.load_paths(cwd=repo / "src" / "deep").memory_dir, expected)
        self.assertEqual(config.project_root(repo / "src" / "deep"), repo)

    def test_parent_folder_memory_is_not_used_outside_a_repository(self):
        self.memory_for(self.root / "code")                     # sessions were once started in the parent
        child = self.root / "code" / "notes"
        child.mkdir(parents=True)
        self.assertEqual(config.load_paths(cwd=child).memory_dir.parent.name, config.encode_project(child))

    def test_worktree_uses_the_main_repository(self):
        repo, tree = self.root / "code" / "app", self.root / "trees" / "feature"
        (repo / ".git" / "worktrees" / "feature").mkdir(parents=True)
        tree.mkdir(parents=True)
        (tree / ".git").write_text(f"gitdir: {repo / '.git' / 'worktrees' / 'feature'}\n", encoding="utf-8")
        self.assertEqual(config.project_root(tree), tree)        # the repository does not list it back yet
        (repo / ".git" / "worktrees" / "feature" / "gitdir").write_text(f"{tree / '.git'}\n", encoding="utf-8")
        self.assertEqual(config.project_root(tree), repo)

    def test_stray_git_file_cannot_point_at_another_project(self):
        private = self.root / "home" / "private"
        (private / ".git" / "worktrees" / "x").mkdir(parents=True)
        self.memory_for(private)
        shared = self.root / "tmp"
        (shared / "job").mkdir(parents=True)
        (shared / ".git").write_text(f"gitdir: {private / '.git' / 'worktrees' / 'x'}\n", encoding="utf-8")
        chosen = config.load_paths(cwd=shared / "job").memory_dir
        self.assertNotEqual(chosen.parent.name, config.encode_project(private))
        self.assertEqual(store.list_memories(config.load_paths(cwd=shared / "job")), [])

    def test_repository_memory_wins_over_an_old_subfolder_one(self):
        repo = self.root / "code" / "app"
        (repo / ".git").mkdir(parents=True)
        (repo / "src").mkdir()
        expected = self.memory_for(repo)
        self.memory_for(repo / "src")
        self.assertEqual(config.load_paths(cwd=repo / "src").memory_dir, expected)


class ExclusionTests(Base):
    def count(self, session_id):
        return self.db.execute("SELECT count(*) FROM fts WHERE ref=?", (session_id,)).fetchone()[0]

    def test_excluded_project_is_removed_and_stays_out(self):
        session_id = indexed_session(self).stem
        self.assertGreater(self.count(session_id), 0)
        index.save_exclusions(self.paths, {"projects": ["/home/sam/code/website"], "sessions": []})
        files = len(list(self.paths.projects_dir.glob("*/*.jsonl")))
        index.save_exclusions(self.paths, {"projects": ["-sam-"], "sessions": []})   # any part of the path
        self.assertEqual(index.apply_exclusions(self.paths, self.db), files)
        self.assertEqual(self.count(session_id), 0)
        self.assertEqual(index.refresh_sessions(self.paths, self.db)["files_indexed"], 0)
        self.assertEqual(search.search(self.db, "anything said", "sessions")["sessions"], [])
        index.save_exclusions(self.paths, {"projects": [], "sessions": []})
        self.assertEqual(index.refresh_sessions(self.paths, self.db)["files_indexed"], files)
        self.assertGreater(self.count(session_id), 0)

    def test_forgotten_session_and_broken_file(self):
        session_id = indexed_session(self).stem
        index.save_exclusions(self.paths, {"projects": [], "sessions": [session_id]})
        index.apply_exclusions(self.paths, self.db)
        self.assertEqual(self.count(session_id), 0)

    def test_damaged_exclusion_list_stops_indexing(self):
        """Half a list must never be read as 'nothing is excluded'."""
        before = index.stats(self.db)
        (self.paths.projects_dir / "-home-sam-client").mkdir()
        (self.paths.projects_dir / "-home-sam-client" / "c1.jsonl").write_text(
            json.dumps({"type": "user", "message": {"role": "user", "content": "confidential otter survey"}}) + "\n",
            encoding="utf-8")
        for damaged in ('{"projects":["client"]', '["client"]', '{"projects": "client"}'):
            self.paths.exclude_file.write_text(damaged, encoding="utf-8")
            with self.assertRaises(index.ExclusionError):
                index.refresh_sessions(self.paths, self.db)
        self.assertEqual(index.stats(self.db), before)
        self.assertEqual(search.search(self.db, "otter", "sessions")["sessions"], [])
        from hippocampus.__main__ import main
        import contextlib
        import io
        env = {"HIPPOCAMPUS_MEMORY_DIR": str(self.paths.memory_dir), "HIPPOCAMPUS_DATA_DIR": str(self.paths.data_dir),
               "HIPPOCAMPUS_PROJECTS_DIR": str(self.paths.projects_dir)}
        with mock.patch.dict(os.environ, env), contextlib.redirect_stderr(io.StringIO()) as err, \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(["index"]), 2)
        self.assertIn("cannot be read", err.getvalue())

    def test_same_file_name_in_two_projects_stays_separate(self):
        a, b = self.paths.projects_dir / "-home-sam-alpha", self.paths.projects_dir / "-home-sam-beta"
        for folder, word in ((a, "limpet"), (b, "barnacle")):
            folder.mkdir()
            (folder / "same-id.jsonl").write_text(json.dumps(
                {"type": "user", "cwd": f"/home/sam/{word}", "timestamp": "2026-04-01T00:00:00Z",
                 "message": {"role": "user", "content": f"notes on the {word} count"}}) + "\n", encoding="utf-8")
        index.refresh_sessions(self.paths, self.db)
        find = lambda word: search.search(self.db, word, "sessions")["sessions"]
        self.assertEqual((len(find("limpet")), len(find("barnacle"))), (1, 1))      # neither replaced the other
        index.save_exclusions(self.paths, {"projects": ["sam-alpha"], "sessions": []})
        index.refresh_sessions(self.paths, self.db)
        self.assertEqual((len(find("limpet")), len(find("barnacle"))), (0, 1))      # only the excluded one went
        self.assertFalse(self.paths.exclude_file.with_name("exclude.json.new").exists())

    def test_excluding_one_copy_keeps_the_other(self):
        """A project that was moved can leave the same transcript in two project folders."""
        source = indexed_session(self)
        other = self.paths.projects_dir / "-home-sam-moved"
        other.mkdir()
        (other / source.name).write_bytes(source.read_bytes())
        index.refresh_sessions(self.paths, self.db)
        index.save_exclusions(self.paths, {"projects": ["sam-moved"], "sessions": []})
        index.refresh_sessions(self.paths, self.db)
        index.refresh_sessions(self.paths, self.db)
        self.assertGreater(self.count(source.stem), 0)

    def test_command_line(self):
        from hippocampus.__main__ import main
        import contextlib
        import io
        env = {"HIPPOCAMPUS_MEMORY_DIR": str(self.paths.memory_dir), "HIPPOCAMPUS_DATA_DIR": str(self.paths.data_dir),
               "HIPPOCAMPUS_PROJECTS_DIR": str(self.paths.projects_dir)}
        with mock.patch.dict(os.environ, env), contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main(["exclude", "website"]), 0)
            self.assertEqual(index.load_exclusions(self.paths)["projects"], ["website"])
            self.assertEqual(main(["include", "website"]), 0)
            self.assertEqual(main(["include", "website"]), 1)                 # nothing left to undo
            self.assertEqual(main(["forget", "abc"]), 0)
            self.assertEqual(main(["exclude"]), 0)
        self.assertIn("abc", out.getvalue())


class IndexStoreTests(Base):
    def test_reindexing_a_changed_session_leaves_no_duplicates(self):
        path = indexed_session(self)
        before = self.db.execute("SELECT count(*) FROM fts WHERE kind='session'").fetchone()[0]
        with open(path, "a", encoding="utf-8") as out:
            out.write(json.dumps({"type": "user", "timestamp": "2026-02-01T00:00:00Z",
                                  "message": {"role": "user", "content": "one more line about herons"}}) + "\n")
        index.refresh_sessions(self.paths, self.db)
        after = self.db.execute("SELECT count(*) FROM fts WHERE kind='session'").fetchone()[0]
        self.assertEqual(after, before + 1)
        self.assertEqual(self.db.execute("SELECT count(*) FROM rows").fetchone()[0],
                         self.db.execute("SELECT (SELECT count(*) FROM fts) + (SELECT count(*) FROM notes)").fetchone()[0])

    def test_deleted_transcript_leaves_the_index(self):
        path = indexed_session(self)
        self.assertTrue(search.search(self.db, "anything", "sessions") is not None)
        holding = self.paths.data_dir / "gone.jsonl"
        path.rename(holding)
        index.refresh_sessions(self.paths, self.db)
        self.assertEqual(self.db.execute("SELECT count(*) FROM rows WHERE src=?", (str(path),)).fetchone()[0], 0)
        self.assertEqual(self.db.execute("SELECT count(*) FROM files WHERE path=?", (str(path),)).fetchone()[0], 0)

    def test_removed_projects_folder_leaves_the_index(self):
        path = indexed_session(self)
        self.paths.projects_dir.rename(self.paths.data_dir / "projects-gone")
        index.refresh_sessions(self.paths, self.db)
        self.assertEqual(self.db.execute("SELECT count(*) FROM rows WHERE src=?", (str(path),)).fetchone()[0], 0)
        self.assertEqual(index.stats(self.db)["session_messages"], 0)

    def test_older_index_layout_is_rebuilt(self):
        self.db.execute("UPDATE meta SET v='1' WHERE k='schema'")
        self.db.commit()
        self.db.close()
        self.db = index.connect(self.paths)
        self.assertEqual(index.stats(self.db)["session_messages"], 0)
        index.refresh_sessions(self.paths, self.db)
        self.assertGreater(index.stats(self.db)["session_messages"], 0)

    def test_several_processes_indexing_at_once(self):
        import subprocess
        folder = self.paths.projects_dir / "-home-sam-busy"
        folder.mkdir()
        for n in range(60):
            lines = [json.dumps({"type": "user" if m % 2 == 0 else "assistant", "cwd": "/home/sam/busy",
                                 "timestamp": "2026-03-01T00:00:00Z",
                                 "message": {"role": "user", "content": f"message {m} of session {n} about kelp"}})
                     for m in range(30)]
            (folder / f"busy-{n:03d}.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
        env = {**os.environ, "HIPPOCAMPUS_MEMORY_DIR": str(self.paths.memory_dir),
               "HIPPOCAMPUS_PROJECTS_DIR": str(self.paths.projects_dir),
               "HIPPOCAMPUS_DATA_DIR": str(self.paths.data_dir)}
        run = [sys.executable, "-X", "utf8", str(Path(__file__).resolve().parents[1] / "run.py"), "index"]
        workers = [subprocess.Popen(run, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE) for _ in range(4)]
        for worker in workers:
            _, err = worker.communicate(timeout=120)
            self.assertEqual(worker.returncode, 0, err.decode(errors="replace"))
        rows = self.db.execute("SELECT count(*) FROM fts WHERE project='/home/sam/busy'").fetchone()[0]
        self.assertEqual(rows, 60 * 30)                                       # every message once, none twice


class IndexLoadTests(Base):
    def test_memory_index_load_limit(self):
        self.assertEqual(review.index_load(self.paths)["state"], "ok")
        self.paths.index_file.write_text("\n".join(f"- [n{n}](n{n}.md)" for n in range(170)) + "\n", encoding="utf-8")
        self.assertEqual(review.index_load(self.paths)["state"], "near")
        self.paths.index_file.write_text("\n".join(f"- [n{n}](n{n}.md)" for n in range(230)) + "\n", encoding="utf-8")
        report = review.review(self.paths)
        self.assertEqual((report["index_load"]["state"], report["index_load"]["lines"]), ("over", 230))
        self.assertIn("OVER THE LOAD LIMIT", review.format_review(report))
        self.paths.index_file.write_text("- [n](n.md) " + "x" * 26_000 + "\n", encoding="utf-8")
        self.assertEqual(review.index_load(self.paths)["state"], "over")      # long lines count too


class HardeningTests(Base):
    def test_oversized_proposal_is_refused(self):
        with self.assertRaises(ValueError):
            store.propose(self.paths, "huge", "too big", "project", "A" * (store.MAX_BODY_CHARS + 1))
        self.assertFalse((self.paths.inbox_dir / "huge.md").exists())

    def test_links_in_the_memory_folder_are_ignored(self):
        secret = Path(self.tmp.name) / "outside.txt"
        secret.write_text("---\nname: loot\ndescription: x\n---\nsecret", encoding="utf-8")
        try:
            (self.paths.memory_dir / "loot.md").symlink_to(secret)
        except OSError:
            self.skipTest("this account cannot create links")
        self.assertIsNone(store.find_memory(self.paths, "loot"))
        self.paths.inbox_dir.mkdir(exist_ok=True)
        (self.paths.inbox_dir / "loot.md").symlink_to(secret)
        with self.assertRaises(ValueError):
            store.propose(self.paths, "loot", "overwrite", "project", "gone")
        self.assertIn("secret", secret.read_text(encoding="utf-8"))

    def test_memory_index_that_is_a_link_is_never_written_through(self):
        outside = Path(self.tmp.name) / "outside.txt"
        outside.write_text("keep me", encoding="utf-8")
        self.paths.index_file.rename(self.paths.data_dir / "MEMORY.real.md")
        try:
            self.paths.index_file.symlink_to(outside)
        except OSError:
            self.skipTest("this account cannot create links")
        self.assertEqual(store.read_index(self.paths), "")
        store.propose(self.paths, "likes-tea", "drinks tea", "user", "He drinks tea.")
        with self.assertRaises(ValueError):
            store.approve(self.paths, "likes-tea", "")
        self.assertEqual(outside.read_text(encoding="utf-8"), "keep me")

    def test_huge_memory_index_is_read_in_part_and_not_rewritten(self):
        self.paths.index_file.write_text("- [n](n.md) " + "x" * (store.MAX_FILE_BYTES + 10), encoding="utf-8")
        self.assertLessEqual(len(store.read_index(self.paths)), store.MAX_FILE_BYTES)
        self.assertEqual(review.index_load(self.paths)["state"], "over")
        size = self.paths.index_file.stat().st_size
        with self.assertRaises(ValueError):
            store.add_index_line(self.paths, "", "Tea", "likes-tea.md", "drinks tea")
        self.assertEqual(self.paths.index_file.stat().st_size, size)

    def test_oversized_transcript_line_is_skipped(self):
        folder = self.paths.projects_dir / "-home-sam-big"
        folder.mkdir(parents=True)
        good = json.dumps({"type": "user", "timestamp": "2026-01-01T00:00:00Z", "cwd": "/home/sam/big",
                           "message": {"role": "user", "content": "keep this heron note"}})
        huge = json.dumps({"type": "user", "message": {"role": "user", "content": "x" * 50}})
        with mock.patch.object(index, "MAX_LINE_CHARS", 120):
            (folder / "s.jsonl").write_text(huge + "y" * 500 + "\n" + good[:0] + "\n", encoding="utf-8")
            self.assertEqual(index.read_session(folder / "s.jsonl")["messages"], [])
        (folder / "s.jsonl").write_text(good + "\n", encoding="utf-8")
        self.assertEqual(len(index.read_session(folder / "s.jsonl")["messages"]), 1)

    def test_tool_results_are_marked_as_stored_text(self):
        from hippocampus.server import STORED, Tools
        tools = Tools(self.paths)
        self.assertTrue(tools.call("memory_read", {"name": "comms-style"}).startswith(STORED))
        self.assertTrue(tools.call("memory_search", {"query": "blunt"}).startswith(STORED))

    def test_requests_from_other_sites_are_refused(self):
        import threading
        import urllib.error
        import urllib.request
        from hippocampus.web import make_server
        server = make_server(self.paths, 0)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{server.server_address[1]}"
        cookie = {"Cookie": f"hippocampus-{server.server_address[1]}={server.keys.session}"}               # so only the other headers can refuse it
        try:
            for headers in ({"Sec-Fetch-Site": "cross-site"}, {"Origin": "https://evil.example"},
                            {"Host": "evil.example"}):
                with self.assertRaises(urllib.error.HTTPError) as caught:
                    urllib.request.urlopen(urllib.request.Request(base + "/api/state", headers={**cookie, **headers}))
                self.assertEqual(caught.exception.code, 403)
            page = urllib.request.Request(base + "/", headers={**cookie, "Sec-Fetch-Site": "cross-site"})
            self.assertEqual(urllib.request.urlopen(page).status, 200)      # a link to the app still opens it
            ok = urllib.request.Request(base + "/api/state", headers={**cookie, "Sec-Fetch-Site": "same-origin", "Origin": base})
            self.assertEqual(urllib.request.urlopen(ok).status, 200)
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
