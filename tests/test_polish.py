"""Tests for the look and layout rules of the app's page, read from its own files."""
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

APP = (ROOT / "hippocampus" / "app.js").read_text(encoding="utf-8")
STYLE = (ROOT / "hippocampus" / "style.css").read_text(encoding="utf-8")


class TopBarTests(unittest.TestCase):
    def test_opening_a_note_never_moves_the_bar(self):
        self.assertIsNone(re.search(r"panel-open[^{};]*\.bar[^{]*\{", STYLE))        # nothing about the bar depends on the panel
        wide = STYLE[STYLE.index("@media (min-width: 861px) {"):]
        self.assertIn(".panel { top: calc(var(--bar-h) - 9px)", wide[:400])           # the panel starts where the bar ends


class PhoneHeaderTests(unittest.TestCase):
    def test_every_view_is_on_one_strip_and_comes_back(self):
        self.assertIn("if (phone.matches) strip.append($('tab-skills'), $('tab-inbox'), $('tab-health'), $('tour-open'));", APP)
        self.assertIn("upkeep.append($('tab-skills'), $('tab-inbox'), $('tab-health')); upkeep.after($('tour-open'));", APP)
        phone = STYLE[STYLE.index("/* a phone: the name, search and + New share the first row"):]
        self.assertIn(".views.side { display: none; }", phone)                        # its buttons have moved to the strip

    def test_a_search_that_is_on_still_shows_when_the_box_is_folded(self):
        self.assertIn(".search:has(input:not(:placeholder-shown)) input { border-color: var(--copper); }", STYLE)

    def test_a_number_waiting_off_the_strip_shows_a_dot(self):
        self.assertIn("bar.classList.toggle('waiting', phone.matches && [...strip.querySelectorAll('.n')]", APP)
        self.assertIn(".bar.waiting::after {", STYLE)


if __name__ == "__main__":
    unittest.main()
