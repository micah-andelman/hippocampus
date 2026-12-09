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
        self.assertFalse(by_name["capcam-project"]["indexed"])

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


if __name__ == "__main__":
    unittest.main()
