"""Skills list and repeat-request sorting. Temp folders only; Claude is replaced by a fake."""
import json
import os
import re
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hippocampus import patterns, skills  # noqa: E402
from hippocampus.config import Paths  # noqa: E402


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def transcript(path: Path, prompts: list[str], age: float = 3 * 3600) -> None:
    lines = [json.dumps({"type": "user", "message": {"role": "user", "content": p},
                         "timestamp": "2026-01-0%dT10:00:00Z" % (i + 1), "cwd": "/home/x", "entrypoint": "cli"})
             for i, p in enumerate(prompts)]
    write(path, "\n".join(lines) + "\n")
    old = time.time() - age
    os.utime(path, (old, old))


class SkillsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.claude = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_front_matter_block_and_plain(self):
        write(self.claude / "skills" / "a" / "SKILL.md", "---\nname: a\ndescription: |\n  line one\n  line two\n---\nbody")
        write(self.claude / "skills" / "b" / "SKILL.md", "---\nname: b\ndescription: \"quoted\"\n---\n")
        write(self.claude / "skills" / "c" / "SKILL.md", "no front matter")
        found = {s["name"]: s for s in skills.installed(self.claude)}
        self.assertEqual(found["a"]["description"], "line one line two")
        self.assertEqual(found["b"]["description"], "quoted")
        self.assertIn("c", found)                      # falls back to the folder name

    def test_plugins_enabled_and_available(self):
        root = self.claude / "cache" / "tool"
        write(root / "skills" / "go" / "SKILL.md", "---\nname: go\ndescription: d\n---\n")
        write(self.claude / "plugins" / "installed_plugins.json",
              json.dumps({"plugins": {"tool@m": [{"installPath": str(root)}]}}))
        write(self.claude / "settings.json", json.dumps({"enabledPlugins": {"tool@m": False}}))
        market = self.claude / "market"
        write(market / ".claude-plugin" / "marketplace.json",
              json.dumps({"plugins": [{"name": "tool", "description": "x"}, {"name": "new", "description": "y"}]}))
        write(self.claude / "plugins" / "known_marketplaces.json", json.dumps({"m": {"installLocation": str(market)}}))
        [skill] = skills.installed(self.claude)
        self.assertEqual(skill["command"], "tool:go")
        self.assertFalse(skill["enabled"])
        offer = {a["name"]: a for a in skills.available(self.claude)}
        self.assertTrue(offer["tool"]["installed"])
        self.assertEqual(offer["new"]["install"], "/plugin install new@m")

    def test_broken_files_are_skipped(self):
        write(self.claude / "plugins" / "installed_plugins.json", "{not json")
        write(self.claude / "plugins" / "known_marketplaces.json", "[]")
        self.assertEqual(skills.installed(self.claude), [])
        self.assertEqual(skills.available(self.claude), [])


class PatternsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.paths = Paths(memory_dir=root / "memory", projects_dir=root / "projects", data_dir=root / "data")
        os.environ["CLAUDE_CONFIG_DIR"] = str(root / "claude")

    def tearDown(self):
        os.environ.pop("CLAUDE_CONFIG_DIR", None)
        self.tmp.cleanup()

    def fake(self, prompt: str) -> str:
        if "Reply with JSON only: {\"merge\"" in prompt:
            return '{"merge": []}'
        keys = re.findall(r'"key": "(s\d+)"', prompt)
        new = [] if "p1: " in prompt else [{"key": "n1", "name": "Plot data", "description": "d"}]
        return "Sure:\n" + json.dumps({"new": new, "assign": {k: ["p1" if not new else "n1"] for k in keys}}) + "\n{}"

    def test_counts_once_per_session_and_suggests_at_five(self):
        for i in range(5):
            transcript(self.paths.projects_dir / "proj" / f"s{i}.jsonl", ["plot this csv please", "and again plot it"])
        transcript(self.paths.projects_dir / "proj" / "fresh.jsonl", ["plot this csv please"], age=60)
        transcript(self.paths.projects_dir / "proj" / "short.jsonl", ["ok", "yes"])
        result = patterns.scan(self.paths, runner=self.fake)
        self.assertEqual(result["sessions"], 5)          # the fresh one waits, the short one has nothing to sort
        state = patterns.load(self.paths)
        [kind] = state["patterns"]
        self.assertEqual(patterns.count(kind), 5)
        self.assertEqual(len(patterns.suggested(state)), 1)
        self.assertNotIn("fresh", state["seen"])
        self.assertIn("short", state["seen"])
        self.assertEqual(patterns.scan(self.paths, runner=self.fake)["sessions"], 0)   # nothing sorted twice

    def test_status_and_failed_batch_retries(self):
        transcript(self.paths.projects_dir / "proj" / "a.jsonl", ["plot this csv please"])
        result = patterns.scan(self.paths, runner=lambda prompt: "no json here")
        self.assertEqual(result["sessions"], 0)
        self.assertTrue(result["failures"])
        self.assertNotIn("a", patterns.load(self.paths)["seen"])
        patterns.scan(self.paths, runner=self.fake)
        self.assertTrue(patterns.set_status(self.paths, "p1", "dismissed"))
        self.assertEqual(patterns.load(self.paths)["patterns"][0]["status"], "dismissed")
        self.assertFalse(patterns.set_status(self.paths, "p9", "skill"))
        with self.assertRaises(ValueError):
            patterns.set_status(self.paths, "p1", "deleted")


if __name__ == "__main__":
    unittest.main()
