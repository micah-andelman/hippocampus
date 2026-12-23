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


if __name__ == "__main__":
    unittest.main()
