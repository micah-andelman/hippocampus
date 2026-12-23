"""The hosted demo: a way to get the app, and a preview when its link is shared."""
import importlib.util
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = "https://github.com/micah-andelman/hippocampus"


def load_tool():
    spec = importlib.util.spec_from_file_location("make_demo_site", ROOT / "tools" / "make_demo_site.py")
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    return tool


class Page(HTMLParser):
    """The head's meta tags, and the text of each link by its address."""

    def __init__(self, text):
        super().__init__()
        self.meta, self.links, self.head, self.at = {}, {}, True, None
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "body":
            self.head = False
        if tag == "meta" and self.head and ("name" in attrs or "property" in attrs):
            self.meta[attrs.get("name") or attrs["property"]] = attrs["content"]
        self.at = attrs.get("href") if tag == "a" else None

    def handle_data(self, data):
        if self.at:
            self.links[self.at] = self.links.get(self.at, "") + data

    def handle_endtag(self, tag):
        self.at = None


class DemoSiteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.addClassCleanup(tmp.cleanup)
        cls.tool = load_tool()
        cls.out = cls.tool.build(Path(tmp.name) / "site")
        cls.html = (cls.out / "index.html").read_text(encoding="utf-8")
        cls.page = Page(cls.html)
        cls.app = (cls.out / "app.js").read_text(encoding="utf-8")

    def test_the_link_is_beside_the_demo_label(self):
        self.assertEqual(self.page.links[REPO], "Get it")
        self.assertRegex(self.html, r'id="demo" hidden>demo data</span><a class="demo" href="' + re.escape(REPO))

    def test_what_the_demo_cannot_do_is_not_taken_for_a_lost_key(self):
        shim = (self.out / "demo-shim.js").read_text(encoding="utf-8")
        self.assertIn("Install Hippocampus to change memories.", shim)
        self.assertNotIn("403", shim)                                        # the page reads a 403 as "signed out"
        self.assertGreaterEqual(json.loads((self.out / "state.json").read_text(encoding="utf-8"))["skills"]["seen"], 7)

    def test_a_session_can_be_read(self):
        state = json.loads((self.out / "state.json").read_text(encoding="utf-8"))
        self.assertEqual(set(state["reads"]), {s["id"] for s in state["summaries"]})
        for hit in state["sessions"]:                                        # a search lands on the message it found
            self.assertEqual(state["reads"][hit["ref"]]["messages"][hit["idx"]]["text"], hit["text"])

    def test_a_shared_link_has_a_preview(self):
        meta = self.page.meta
        self.assertTrue(meta["description"])
        self.assertTrue(meta["og:title"])
        self.assertTrue(meta["og:description"])
        self.assertEqual(meta["og:url"], "https://hippocampus.meandelman.com/")
        self.assertEqual(meta["og:image"], "https://hippocampus.meandelman.com/social.jpg")
        self.assertEqual(meta["twitter:card"], "summary_large_image")
        self.assertEqual((self.out / "social.jpg").read_bytes(), (ROOT / "docs" / "brand" / "social.jpg").read_bytes())

    def test_search_engines_are_still_asked_to_stay_away(self):
        self.assertEqual(self.page.meta["robots"], "noindex")

    def test_the_tour_says_who_sam_is_and_ends_with_the_link(self):
        self.assertIn("Sam is a made-up grad student. Claude Code keeps notes like these about you. "
                      "This app lets you read, fix and search them.", self.app)
        self.assertIn(f"step === TOUR.length ? [el('p', {{ className: 'prose' }}, el('a', {{ className: 'web', href: \"{REPO}\"", self.app)
        node = shutil.which("node")
        if node:
            done = subprocess.run([node, "--check", str(self.out / "app.js")], capture_output=True, text=True, timeout=60)
            self.assertEqual(done.returncode, 0, done.stderr)

    def test_the_apps_own_files_do_not_have_the_additions(self):
        for name in ("page.html", "app.js"):
            text = (ROOT / "hippocampus" / name).read_text(encoding="utf-8")
            for added in ("Get Hippocampus", "Sam is a made-up", "og:image", "noindex"):
                self.assertNotIn(added, text)

    def test_a_page_that_changed_shape_stops_the_build(self):
        page = (ROOT / "hippocampus" / "page.html").read_text(encoding="utf-8")
        app = (ROOT / "hippocampus" / "app.js").read_text(encoding="utf-8")
        for part in ("</head>", '<script src="/app.js"></script>', self.tool.LABEL):
            with self.subTest(part=part), self.assertRaises(SystemExit):
                self.tool.demo_page(page.replace(part, ""))
        for part in ("textContent: stop ? stop.text", "className: 'row'"):
            with self.subTest(part=part), self.assertRaises(SystemExit):
                self.tool.demo_app(app.replace(part, ""))


if __name__ == "__main__":
    unittest.main()
