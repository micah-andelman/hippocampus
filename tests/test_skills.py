"""Skills list and repeat-request sorting. Temp folders only; Claude is replaced by a fake."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hippocampus import demo, index, patterns, server, skills  # noqa: E402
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


def stamp(days: float = 0) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def typed(name: str, days: float = 0, cwd: str = "/home/sam/x", **more) -> dict:
    """A command as Claude Code records it when the user types it."""
    return {"type": "user", "timestamp": stamp(days), "cwd": cwd, "entrypoint": "cli", **more, "message": {
        "role": "user", "content": f"<command-message>{name}</command-message>\n<command-name>/{name}</command-name>\n<command-args>private words</command-args>"}}


def called(name: str, days: float = 0) -> dict:
    """A skill as Claude Code records it when Claude uses it."""
    return {"type": "assistant", "timestamp": stamp(days), "cwd": "/home/sam/x", "entrypoint": "cli",
            "message": {"role": "assistant", "content": [{"type": "tool_use", "name": "Skill", "input": {"skill": name, "args": "private words"}}]}}


def offered(skills_text: dict, days: float = 0, names: bool = True) -> dict:
    """The list of skills Claude Code writes into a chat."""
    attachment = {"type": "skill_listing", "content": "\n".join(f"- {n}: {d}" if d else f"- {n}" for n, d in skills_text.items()), "isInitial": True}
    if names:
        attachment["names"] = list(skills_text)
    return {"type": "attachment", "timestamp": stamp(days), "cwd": "/home/sam/x", "entrypoint": "cli", "attachment": attachment}


class FindSkillsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self.tmp.name)
        self.claude = self.root / "claude"
        self.paths = Paths(memory_dir=self.root / "memory", projects_dir=self.claude / "projects", data_dir=self.root / "data")
        self.paths.memory_dir.mkdir()
        self.db = index.connect(self.paths)

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def skill(self, name: str, description: str = "", home: Path | None = None, extra: str = "") -> None:
        write((home or self.claude) / "skills" / name / "SKILL.md", f"---\nname: {name}\ndescription: {description}\n{extra}---\n")

    def chat(self, name: str, *records: dict, project: str = "p") -> Path:
        path = self.paths.projects_dir / project / f"{name}.jsonl"
        write(path, "\n".join(json.dumps(r, separators=(",", ":")) for r in records) + "\n")
        return path

    def catalog(self, project: str = "") -> dict:
        index.refresh_sessions(self.paths, self.db)
        return {s["command"]: s for s in skills.catalog(self.claude, self.db, project)}

    def test_uses_are_counted_and_nothing_typed_after_the_name_is_kept(self):
        self.skill("tide-plot", "Plot tides")
        self.skill("unused")
        self.chat("a", typed("tide-plot", 3), called("tide-plot", 1), typed("clear", 1))
        found = self.catalog()
        self.assertEqual((found["tide-plot"]["count"], found["tide-plot"]["last"][:10]), (2, stamp(1)[:10]))
        self.assertEqual(found["unused"]["count"], 0)
        self.assertNotIn("clear", found)                         # a command that is not a skill is not listed
        self.assertNotIn("private words", str(self.db.execute("SELECT * FROM skill_uses").fetchall()))

    def test_the_same_message_in_a_continued_chat_counts_once(self):
        self.skill("tide-plot")
        same = typed("tide-plot", 2)
        self.chat("a", same)
        self.chat("b", same, typed("tide-plot", 1))
        self.assertEqual(self.catalog()["tide-plot"]["count"], 2)

    def test_a_short_name_counts_for_the_one_plugin_skill_that_has_it(self):
        root = self.root / "tool"
        self.skill("go", home=root)
        write(self.claude / "plugins" / "installed_plugins.json", json.dumps({"plugins": {"tool@m": [{"installPath": str(root)}]}}))
        self.chat("a", typed("go"), called("tool:go", 1), called("other:go", 1))
        self.assertEqual(self.catalog()["tool:go"]["count"], 2)

    def test_chats_left_out_or_deleted_say_nothing(self):
        self.skill("tide-plot")
        self.chat("ignored", offered({"hidden": "x"}), typed("tide-plot"), typed("hippoignore"))
        gone = self.chat("gone", offered({"built": "x"}, 1), typed("tide-plot", 1))
        found = self.catalog()
        self.assertEqual(found["tide-plot"]["count"], 1)
        self.assertIn("built", found)
        self.assertNotIn("hidden", found)
        gone.unlink()
        found = self.catalog()
        self.assertEqual(found["tide-plot"]["count"], 0)
        self.assertNotIn("built", found)
        self.chat("shut", typed("tide-plot"), project="secret-work")
        index.save_exclusions(self.paths, {"projects": ["secret-work"], "sessions": []})
        self.assertEqual(self.catalog()["tide-plot"]["count"], 0)

    def test_built_in_and_connector_skills_come_from_the_newest_chat(self):
        self.skill("mine", "On disk")
        self.chat("old", offered({"removed-since": "x", "claude_ai_Maps:route": '"Plan a route"'}, 5), project="one", )
        records = [offered({"mine": "From the chat", "simplify": "Tidy code.\n- not a name\nTwo lines"}, 1), typed("simplify", 1, cwd="/home/sam/y")]
        self.chat("new", *records, project="two")
        found = self.catalog()
        self.assertEqual(found["mine"]["description"], "On disk")
        self.assertEqual((found["simplify"]["source"], found["simplify"]["description"], found["simplify"]["count"]),
                         ("built in", "Tidy code. - not a name Two lines", 1))
        route = found["claude_ai_Maps:route"]
        self.assertEqual((route["source"], route["plugin"], route["description"], route["typed"]), ("connector", "Maps", "Plan a route", False))
        self.assertNotIn("removed-since", found)

    def test_an_old_list_is_not_believed_and_a_list_without_names_is_read(self):
        self.chat("a", offered({"claude_ai_Maps:route": "x"}, 60))
        self.assertNotIn("claude_ai_Maps:route", self.catalog())
        self.chat("b", offered({"init": "Start", "claude_ai_Maps:route": "Go"}, names=False))
        self.assertLessEqual({"init", "claude_ai_Maps:route"}, set(self.catalog()))

    def test_odd_records_do_not_stop_the_reading(self):
        self.skill("tide-plot")
        self.chat("a", {"type": "attachment", "attachment": {"type": "skill_listing", "content": 5}},
                  {"type": "attachment", "attachment": {"type": "skill_listing", "content": "- a: b", "names": [None, 3, "", "zz"]}},
                  {"type": "attachment", "attachment": "skill_listing"},
                  {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Skill", "input": "x"}, {"type": "tool_use", "name": "Skill", "input": {"skill": 4}}]}},
                  typed("tide-plot"))
        self.assertEqual(self.catalog()["tide-plot"]["count"], 1)

    def test_an_index_from_before_is_read_once_more_and_keeps_its_messages(self):
        self.skill("tide-plot")
        self.chat("a", typed("tide-plot"), {"type": "user", "cwd": "/x", "message": {"role": "user", "content": "plot the spring tide"}})
        index.refresh_sessions(self.paths, self.db)
        before = index.stats(self.db)
        for sql in ("DROP TABLE chats", "DROP TABLE skill_uses", "DELETE FROM meta WHERE k='skills_read'"):
            self.db.execute(sql)
        self.db.commit()
        self.db.close()
        self.db = index.connect(self.paths)
        self.assertFalse(index.skills_counted(self.db))
        self.assertEqual(self.catalog()["tide-plot"]["count"], 1)
        self.assertTrue(index.skills_counted(self.db))
        self.assertEqual(index.stats(self.db), before)
        with mock.patch.object(index, "read_session", side_effect=AssertionError("read again")):
            index.refresh_sessions(self.paths, self.db)

    def test_project_skills_and_commands(self):
        home = self.root / "work" / "boat"
        self.skill("launch", "Launch the boat", home=home / ".claude")
        write(home / ".claude" / "commands" / "docs" / "log.md", "---\ndescription: Write the log\n---\n")
        write(self.claude / "commands" / "tidy.md", "no front matter")
        self.chat("a", typed("launch", cwd=str(home)))
        found = self.catalog()
        self.assertEqual((found["launch"]["source"], found["launch"]["project"], found["launch"]["count"]), ("project", "boat", 1))
        self.assertEqual(found["docs:log"]["description"], "Write the log")
        self.assertEqual(found["tidy"]["source"], "yours")
        self.assertEqual(skills.in_projects(self.claude, ["//far/share", "\\\\far\\share", "", "not/absolute"]), [])

    def test_the_users_own_folder_is_not_a_project(self):
        self.claude = self.root / ".claude"
        self.skill("mine")
        self.assertEqual([s["source"] for s in skills.catalog(self.claude, self.db, str(self.root))], ["yours"])

    def test_a_skill_for_claude_alone_is_not_shown_with_a_slash(self):
        self.skill("quiet", "For Claude", extra="user-invocable: false\n")
        self.assertTrue(skills.line(self.catalog()["quiet"]).startswith("quiet [yours]"))

    def test_the_tool_answers(self):
        self.skill("tide-plot", "Plot a week of tides as a chart")
        self.skill("reply", "Draft a reply to an email")
        self.chat("a", typed("tide-plot"))
        index.refresh_sessions(self.paths, self.db)
        tools = server.Tools(self.paths)
        with mock.patch.object(server, "claude_dir", return_value=self.claude), mock.patch.object(tools, "refresh_sessions_async"):
            text = tools.call("skill_search", {"query": "do I have a skill for making charts?"})
            self.assertTrue(text.startswith(server.STORED))
            self.assertIn("/tide-plot [yours; used 1 time, last ", text)
            self.assertNotIn("/reply", text)
            self.assertIn("Try other words", tools.call("skill_search", {"query": "zebra"}))
            self.assertIn("yours: reply, tide-plot", tools.call("skill_search", {}))


QUERIES = ["plot", "plots", "plotting tide data", "do I have a skill for making slides", "papers", "word files", "budget", "firmware battery",
           "battery slides zebra", "zebra", "the", "", "summaries", "claude_ai", "tide tables", "Sam's email", "cité", "LaTeX", "checking"]


class SearchTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        root = Path(self.tmp.name)
        paths = demo.build(root)
        db = index.connect(paths)
        index.refresh_sessions(paths, db)
        self.skills = skills.catalog(root, db)
        db.close()

    def tearDown(self):
        self.tmp.cleanup()

    def names(self, query: str) -> list[str]:
        return [s["name"] for s in skills.search(self.skills, query)[0]]

    def test_finding(self):
        self.assertEqual(self.names("plotting")[0], "plot-tide-data")          # another form of the word
        self.assertEqual(self.names("make me some slides"), ["make-slides"])
        self.assertEqual(self.names("word latex"), ["cite-check"])             # words apart, in the description
        self.assertEqual(self.names("budget")[:2], ["grant-budget", "power-budget"])       # used more comes first
        found, whole = skills.search(self.skills, "battery zebra")
        self.assertFalse(whole)
        self.assertIn("power-budget", [s["name"] for s in found])
        self.assertEqual(skills.search(self.skills, "zebra")[0], [])

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_the_app_finds_the_same_ones(self):
        app = (Path(skills.__file__).parent / "app.js").read_text(encoding="utf-8")
        code = app[app.index("const FILLER ="):app.index("const SKILL_FROM =")]
        program = code + """
const { skills, queries } = JSON.parse(require('fs').readFileSync(0, 'utf8'));
console.log(JSON.stringify(queries.map((q) => { const [found, whole] = searchSkills(skills, q); return [found.map((s) => s.command), whole]; })));"""
        done = subprocess.run([shutil.which("node"), "-e", program], input=json.dumps({"skills": self.skills, "queries": QUERIES}),
                              capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        mine = [[[s["command"] for s in found], whole] for found, whole in (skills.search(self.skills, q) for q in QUERIES)]
        self.assertEqual(json.loads(done.stdout), mine)


class PageExtrasTest(unittest.TestCase):
    """Favourites, look-alikes, when a skill helps, and the draft of a new one."""

    def entry(self, name, text, plugin="", enabled=True):
        return skills._entry(name, text, "plugin" if plugin else "yours", plugin, enabled)

    def alike(self, *entries):
        skills._add_alike(list(entries))
        return {e["command"]: [a["key"].split(":")[-1] for a in e["alike"]] for e in entries}

    def test_a_favourite_is_kept_and_let_go(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "data"
            one, two = self.entry("one", "First."), self.entry("two", "Second.")
            skills.set_favourite(folder, skills.key_of(one), True)
            skills.set_favourite(folder, skills.key_of(one), True)
            self.assertEqual([s["favourite"] for s in skills.for_page([one, two], folder)], [True, False])
            skills.set_favourite(folder, skills.key_of(one), False)
            self.assertEqual(skills.favourites(folder), [])
            with self.assertRaises(ValueError):
                skills.set_favourite(folder, "", True)
            (folder / "skills.json").write_text("not json", encoding="utf-8")
            self.assertEqual(skills.favourites(folder), [])

    def test_skills_that_look_alike(self):
        others = [self.entry("grant-budget", "Turn a list of parts and hours into a grant budget table."),
                  self.entry("serial-log", "Read a serial log and explain the first thing that went wrong."),
                  self.entry("lab-reply", "Draft a reply to a lab email: short, friendly, with one clear ask.")]
        digest = self.entry("paper-digest", "Find recent papers on a topic and write a short summary of each for the Monday lab meeting.")
        papers = self.entry("find-papers", "Search for recent papers on a topic and give a short summary of each, with its limits.", "paper-tools")
        got = self.alike(digest, papers, *others)
        self.assertEqual(got, {"paper-digest": ["find-papers"], "paper-tools:find-papers": ["paper-digest"],
                               "grant-budget": [], "serial-log": [], "lab-reply": []})
        same = self.alike(self.entry("review", "Look at the code."), self.entry("review", "Weigh a manuscript.", "paper-tools"), *others)
        self.assertEqual(same["review"], ["review"])
        off = self.alike(digest, self.entry("find-papers", papers["description"], "paper-tools", enabled=False), *others)
        self.assertEqual(off["paper-digest"], [])                               # one that is turned off is not in the way

    def test_when_a_skill_helps_is_in_its_own_words(self):
        self.assertEqual(skills.helps("Plot tide data. Use when Sam asks for a graph. Works offline."), "Use when Sam asks for a graph.")
        self.assertEqual(skills.helps("Turn parts into a table. Fast."), "Turn parts into a table.")
        self.assertEqual(skills.helps(""), "")
        self.assertLessEqual(len(skills.helps("word " * 200)), 171)

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_the_draft_of_a_skill_can_be_read_back(self):
        app = (Path(skills.__file__).parent / "app.js").read_text(encoding="utf-8")
        code = app[app.index("const FILLER ="):app.index("const wordsOf =")] + app[app.index("function skillDraft("):app.index("async function copyText(")]
        kind = {"name": 'Clean and plot the "logger" export!', "description": "Load a CSV,\nfix it: plot it", "examples": ["plot this\n---\nweek", "", "plot this\n---\nweek"]}
        program = code + "\nconst p = JSON.parse(require('fs').readFileSync(0, 'utf8')); console.log(JSON.stringify([skillDraft(p), skillDraft(p, ['clean-plot-logger-export']), skillDraft({ name: '客', description: '', examples: [] })]));"
        done = subprocess.run([shutil.which("node"), "-e", program], input=json.dumps(kind), capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        first, second, bare = json.loads(done.stdout)
        with tempfile.TemporaryDirectory() as tmp:
            for text, name in ((first, "clean-plot-logger-export"), (second, "clean-plot-logger-export-2"), (bare, "my-skill")):
                write(Path(tmp) / "SKILL.md", text)
                self.assertEqual(skills.front_matter(Path(tmp) / "SKILL.md")["name"], name)
            write(Path(tmp) / "SKILL.md", first)
            self.assertEqual(skills.front_matter(Path(tmp) / "SKILL.md")["description"],
                             "Load a CSV, fix it: plot it. Use when asked to clean and plot the 'logger' export.")
        self.assertEqual(first.count("plot this --- week"), 1)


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
