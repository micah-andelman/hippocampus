"""Tests for the look and layout rules of the app's page, read from its own files."""
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from hippocampus import store  # noqa: E402
from hippocampus.config import Paths  # noqa: E402

APP = (ROOT / "hippocampus" / "app.js").read_text(encoding="utf-8")
STYLE = (ROOT / "hippocampus" / "style.css").read_text(encoding="utf-8")


class TopBarTests(unittest.TestCase):
    def test_opening_a_note_never_moves_the_bar(self):
        self.assertIsNone(re.search(r"panel-open[^{};]*\.bar[^{]*\{", STYLE))        # nothing about the bar depends on the panel
        wide = STYLE[STYLE.index("@media (min-width: 861px) {"):]
        self.assertIn(".panel { top: calc(var(--bar-h) - 9px)", wide[:400])           # the panel starts where the bar ends


class PhoneHeaderTests(unittest.TestCase):
    def test_every_view_is_on_one_strip_and_comes_back(self):
        self.assertIn("if (phone.matches) strip.append($('tab-skills'), $('tab-inbox'), $('tab-health'), $('tour-open'), $('settings-open'));", APP)
        self.assertIn("upkeep.append($('tab-skills'), $('tab-inbox'), $('tab-health')); upkeep.after($('tour-open'), $('settings-open'));", APP)
        phone = STYLE[STYLE.index("/* a phone: the name, search and + New share the first row"):]
        self.assertIn(".views.side { display: none; }", phone)                        # its buttons have moved to the strip

    def test_a_search_that_is_on_still_shows_when_the_box_is_folded(self):
        self.assertIn(".search:has(input:not(:placeholder-shown)) input { border-color: var(--copper); }", STYLE)

    def test_a_number_waiting_off_the_strip_shows_a_dot(self):
        self.assertIn("bar.classList.toggle('waiting', phone.matches && [...strip.querySelectorAll('.n')]", APP)
        self.assertIn(".bar.waiting::after {", STYLE)


class HealthTests(unittest.TestCase):
    def test_a_line_for_a_missing_file_can_be_removed_and_the_list_is_kept(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = Paths(memory_dir=Path(tmp) / "memory", projects_dir=Path(tmp) / "projects", data_dir=Path(tmp) / "data")
            paths.memory_dir.mkdir()
            (paths.memory_dir / "here.md").write_text(store.render("here", "x", "user", "Text."), encoding="utf-8")
            before = "# Memory index\n\n- [Here](here.md) — x\n- [Gone](gone.md) — y\n"
            paths.index_file.write_text(before, encoding="utf-8")
            with self.assertRaises(ValueError):                              # a file that is there keeps its line
                store.unlist_missing(paths, "here.md")
            with self.assertRaises(FileNotFoundError):
                store.unlist_missing(paths, "other.md")
            store.unlist_missing(paths, "gone.md")
            self.assertEqual(store.read_index(paths), "# Memory index\n\n- [Here](here.md) — x\n")
            kept = list(paths.replaced_dir.glob("MEMORY.*.md"))
            self.assertEqual([f.read_text(encoding="utf-8") for f in kept], [before])

    def test_fix_buttons_open_the_memory_for_editing(self):
        health = APP[APP.index("function renderHealth()"):APP.index("function openSettings()")]
        self.assertIn("select(node); if (selected === node) editMemory(node, field);", health)
        for label in ("change(d.a,", "change(d.b,", "change(o.name, 'No, update it')", "change(f, 'Write a description', 'desc')"):
            self.assertIn(label, health)
        self.assertIn("post('/api/unlist', { file: f })", health)

    def test_settings_open_from_the_bar(self):
        self.assertIn("$('settings-open').onclick = openSettings;", APP)
        self.assertIn('id="settings-open"', (ROOT / "hippocampus" / "page.html").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
