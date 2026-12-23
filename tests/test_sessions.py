"""Reading a past session in the app: what is shown, and what never is."""
import contextlib
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from hippocampus import index, search  # noqa: E402
from hippocampus.config import Paths  # noqa: E402
from hippocampus.web import cookie_name, make_server  # noqa: E402


class ReadSessionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.paths = Paths(memory_dir=root / "memory", projects_dir=root / "projects", data_dir=root / "data")
        self.paths.memory_dir.mkdir()

    def chat(self, name, texts, project="-home-sam-code-logger"):
        path = self.paths.projects_dir / project / f"{name}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        lines = [json.dumps({"type": "user" if n % 2 == 0 else "assistant", "timestamp": "2026-05-01T10:00:00Z",
                             "cwd": "/home/sam/code/logger", "entrypoint": "cli",
                             "message": {"role": "user" if n % 2 == 0 else "assistant", "content": text}}, separators=(",", ":"))
                 for n, text in enumerate(texts)]
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return path

    def index(self):
        with contextlib.closing(index.connect(self.paths)) as db:
            index.refresh_sessions(self.paths, db)

    def may(self, name):
        with contextlib.closing(index.connect(self.paths)) as db:
            return index.may_read(self.paths, db, name)

    def test_pages_follow_each_other_without_gaps(self):
        self.chat("long", [f"message number {n}" for n in range(100)])
        self.index()
        with contextlib.closing(index.connect(self.paths)) as db:
            seen, start = [], 0
            while start < 100:
                page = search.session_page(db, "long", start)
                self.assertEqual(page["total"], 100)
                seen += [m["idx"] for m in page["messages"]]
                start = seen[-1] + 1
            self.assertEqual(seen, list(range(100)))
            self.assertEqual(search.session_page(db, "long", 5000)["messages"][0]["text"], "message number 99")
            self.assertIsNone(search.session_page(db, "nobody"))

    def test_a_chat_in_an_excluded_project_is_not_shown(self):
        self.chat("private", ["something about the secret project"])
        self.index()
        self.assertTrue(self.may("private"))
        self.paths.data_dir.mkdir(exist_ok=True)
        # excluded, but the index has not been cleaned yet
        real, index.load_exclusions = index.load_exclusions, lambda paths: {"projects": ["logger"], "sessions": []}
        self.addCleanup(setattr, index, "load_exclusions", real)
        self.assertFalse(self.may("private"))

    def test_a_chat_that_has_since_asked_to_be_left_out_is_not_shown(self):
        path = self.chat("changed", ["first words of this chat"])
        self.index()
        self.assertTrue(self.may("changed"))
        self.chat("changed", ["first words of this chat", "sure", "<command-name>/hippoignore</command-name>"])
        os.utime(path, (path.stat().st_mtime + 5, path.stat().st_mtime + 5))
        self.assertFalse(self.may("changed"))
        with contextlib.closing(index.connect(self.paths)) as db:                  # and search has lost it as well
            self.assertEqual(search.search(db, "words", "all", 5)["sessions"], [])

    def test_a_deleted_chat_and_a_memory_are_not_shown(self):
        path = self.chat("gone", ["words in a chat that will be deleted"])
        self.index()
        path.unlink()
        self.assertFalse(self.may("gone"))
        self.assertFalse(self.may("memory:folder:note"))
        self.assertFalse(self.may("never-heard-of"))

    def test_the_app_answers_only_its_own_window(self):
        self.chat("read-me", ["what size of pipe", "two inch pipe fits"])
        self.index()
        server = make_server(self.paths, 0)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        port = server.server_address[1]

        def ask(query, cookie=True):
            headers = {"Cookie": f"{cookie_name(port)}={server.keys.session}"} if cookie else {}
            return urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}/api/session?{query}", headers=headers))
        with ask("id=read-me") as res:
            page = json.loads(res.read())
        self.assertEqual([m["text"] for m in page["messages"]], ["what size of pipe", "two inch pipe fits"])
        self.assertEqual(page["project"], "logger")                                 # the folder's name, not its whole path
        for query, cookie, code in (("id=read-me", False, 403), ("id=nope", True, 404), ("id=read-me&from=x", True, 400)):
            with self.subTest(query), self.assertRaises(urllib.error.HTTPError) as caught:
                ask(query, cookie)
            self.assertEqual(caught.exception.code, code)
            caught.exception.close()


if __name__ == "__main__":
    unittest.main()
