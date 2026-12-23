"""Tests for the look and layout rules of the app's page, read from its own files."""
import os
import re
import sys
import tempfile
import unittest
from datetime import datetime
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


class PageTests(unittest.TestCase):
    """Small promises the page makes, checked where they are written."""

    def test_the_welcome_comes_back_when_a_tab_is_changed(self):
        change = APP[APP.index("function setView(name) {"):APP.index("function renderWelcome()")]
        self.assertIn("$('sheet').hidden = onStage && !empty;", change)
        self.assertIn("if (empty) renderWelcome();", change)
        self.assertIn("if (empty) renderWelcome();", APP[APP.index("function setViewQuiet() {"):])

    def test_search_shows_one_order_and_no_second_list(self):
        self.assertIn("if (view !== 'list') parts.push(...related('Memories', mems.sort(bestFirst)));", APP)
        self.assertIn("sortKey === 'match' ? relevance(n)", APP)                       # the List's own best match, the same measure

    def test_kinds_are_shown_in_words(self):
        for raw in ("textContent: m.type }", "textContent: node.m.type }", "textContent: item.type ||"):
            self.assertNotIn(raw, APP)

    def test_a_conflict_says_so_first_and_shows_what_differs(self):
        clash = APP[APP.index("const showClash = async"):APP.index("function newMemory()")]
        self.assertIn("title.closest('.field').before(box)", clash)
        self.assertIn("diffView(theirs, ", clash)

    def test_writing_uses_the_reading_font(self):
        self.assertRegex(STYLE, r"\.f-body \{[^}]*var\(--read\)")

    def test_a_session_opens_to_be_read(self):
        self.assertIn("row.onclick = () => readSession(r.id);", APP)
        self.assertIn("onclick: () => readSession(hit.ref, hit.idx, words)", APP)
        self.assertIn("if (reading) return;", APP[APP.index("function renderSessions()"):][:200])     # a refresh leaves it alone

    def test_a_refresh_of_the_skills_keeps_what_the_page_holds(self):
        load = APP[APP.index("async function loadSkills("):APP.index("const FILLER =")]
        self.assertIn("if (fresh && !same) skillData = fresh;", load)
        self.assertIn("(redraw || !document.querySelector('.draft'))", load)

    def test_the_search_hint_changes_once_it_has_searched(self):
        self.assertIn("$('q-tip').textContent = SEARCHED;", APP)
        self.assertIn("$('q-tip').textContent = TIP;", APP)

    def test_wide_list_has_no_section_menu(self):
        self.assertIn(".sheet.beside-legend .by-section { display: none; }", STYLE)


class InsightsTests(unittest.TestCase):
    def test_first_seen_is_the_earliest_day_the_file_can_show(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = Paths(memory_dir=Path(tmp) / "memory", projects_dir=Path(tmp) / "projects", data_dir=Path(tmp) / "data")
            paths.memory_dir.mkdir()
            for name in ("plain", "changed"):
                file = paths.memory_dir / f"{name}.md"
                file.write_text(store.render(name, "x", "user", "Mentions 2019-05-01."), encoding="utf-8")
                stamp = datetime(2026, 3, 9, 12).timestamp()
                os.utime(file, (stamp, stamp))
            paths.replaced_dir.mkdir(parents=True)
            (paths.replaced_dir / "changed.20260105-090000-000000.md").write_text("old", encoding="utf-8")
            # never a date the text happens to mention; an earlier version kept in holding is older than the file
            self.assertEqual(store.first_seen(paths, store.list_memories(paths)), {"plain.md": "2026-03-09", "changed.md": "2026-01-05"})

    def test_a_figure_opens_the_list_on_what_it_counts(self):
        self.assertIn("if (picked && !picked.test(node)) return false;", APP)
        self.assertIn("picked = null; whenFilter = flagFilter = ''; applyFilters()", APP)     # and Clear filters lets go of it


if __name__ == "__main__":
    unittest.main()
