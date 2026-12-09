"""The local app: brain, timeline, list and insights views, the approval inbox and the health report.

Binds to 127.0.0.1 only. Changes need a custom header, which a page on another
site cannot send, so nothing outside this page can approve or reject.
"""
import json
import re
import threading
import time
import urllib.request
import webbrowser
from dataclasses import replace
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import index, review, search, store
from .config import Paths, discover_memory_dirs

STATIC = {
    "/": ("page.html", "text/html"),
    "/app.js": ("app.js", "text/javascript"),
    "/style.css": ("style.css", "text/css"),
    "/brain3d.js": ("brain3d.js", "text/javascript"),
    "/brain.bin": ("brain.bin", "application/octet-stream"),
}
HERE = Path(__file__).parent
# the bundled three.js files: only what is actually in the folder can be asked for
STATIC.update({f"/vendor/{p.relative_to(HERE / 'vendor').as_posix()}": (str(p.relative_to(HERE)), "text/javascript")
               for p in sorted((HERE / "vendor").rglob("*.js"))
               if p.is_file() and not p.is_symlink() and (HERE / "vendor").resolve() in p.resolve().parents})
TYPE_GROUPS = [("user", "About you"), ("feedback", "How to work with you"), ("project", "Projects"),
               ("reference", "Reference"), ("", "Other")]


def memory_cards(paths: Paths, report: dict) -> tuple[list[dict], list[str]]:
    """Everything the page needs to draw each memory, plus the groups to colour them by.

    Groups are the `## sections` of MEMORY.md when it has them, otherwise the memory types.
    """
    placed = store.index_map(paths)
    sections = store.index_sections(paths)
    memories = store.list_memories(paths)
    by_name = {}
    for mem in memories:
        by_name[mem["name"]] = mem["name"]
        by_name[mem["path"].stem] = mem["name"]
    stale = {s["name"]: s for s in report["stale"]}
    type_label = dict(TYPE_GROUPS)
    today = date.today()
    cards = []
    for mem in memories:
        where = placed.get(mem["file"], {})
        newest = review.newest_date(mem)
        if sections:
            group = where.get("section", "")
        else:
            group = type_label.get(mem["type"], "Other")
        cards.append({
            "name": mem["name"], "file": mem["file"], "stem": mem["path"].stem,
            "title": where.get("title") or mem["name"].replace("-", " ").replace("_", " ").capitalize(),
            "section": group, "indexed": mem["file"] in placed, "type": mem["type"],
            "description": mem["description"], "body": mem["body"],
            "links": sorted({by_name[l] for l in mem["links"] if l in by_name and by_name[l] != mem["name"]}),
            "newest": newest.isoformat(), "age_days": (today - newest).days,
            "stale": stale.get(mem["name"], {}).get("why", ""),
        })
    if not sections:
        used = {c["section"] for c in cards}
        sections = [label for _, label in TYPE_GROUPS if label in used]
    return cards, sections


def folder_label(folder: Path, projects_dir: Path) -> str:
    """A short name for the folder menu: the project for a per-project folder, the last two parts for any other."""
    if folder.name == "memory" and folder.parent.parent == projects_dir:
        name = folder.parent.name                          # Claude Code's name for a project: its path with - for each separator
        home = re.sub(r"[^A-Za-z0-9]", "-", str(Path.home()))
        if name.lower().startswith(home.lower() + "-") and len(name) > len(home) + 1:
            name = name[len(home) + 1:]                    # the part under the home folder is enough
        elif name.lower() == home.lower():
            name = "home folder"
        if len(name) > 40:
            name = name[:18] + "…" + name[-20:]
        return name.strip("-") or str(folder)
    return "/".join(folder.parts[-2:]) if len(folder.parts) > 2 else str(folder)


def make_handler(holder: dict, seen: dict | None = None):
    """`holder["paths"]` is the folder being viewed; the page can switch it to another discovered folder."""
    seen = seen if seen is not None else {}

    class Handler(BaseHTTPRequestHandler):
        def parse_request(self):
            seen["at"] = time.time()
            return super().parse_request()

        def log_message(self, *args):   # keep the terminal quiet
            pass

        def _send(self, status: int, body, content_type="application/json"):
            data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", f"{content_type}; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def _local(self, page: bool = False) -> bool:
            """True when the request is addressed to this machine and was not sent by another website."""
            host = (self.headers.get("Host") or "").split(":")[0]
            if host not in ("127.0.0.1", "localhost"):
                return False                               # stops DNS rebinding
            if page:
                return True                                # opening the page from a link elsewhere is fine
            if self.headers.get("Sec-Fetch-Site") not in (None, "same-origin", "none"):
                return False                               # a page on another site asked for this
            origin = self.headers.get("Origin")
            if origin and urlparse(origin).hostname not in ("127.0.0.1", "localhost"):
                return False
            return True

        def _folders(self, paths: Paths) -> list[Path]:
            found = discover_memory_dirs(paths.projects_dir)
            if not any(f.resolve() == paths.memory_dir.resolve() for f in found):
                found.insert(0, paths.memory_dir)
            return found

        def do_GET(self):
            url = urlparse(self.path)
            if not self._local(page=url.path in STATIC):
                return self._send(403, {"error": "local only"})
            paths: Paths = holder["paths"]
            if url.path in STATIC:
                name, kind = STATIC[url.path]
                return self._send(200, (HERE / name).read_bytes(), kind)
            if url.path == "/api/ping":
                return self._send(200, {"ok": True})
            if url.path == "/api/state":
                inbox = [{k: item[k] for k in ("name", "description", "type", "reason", "proposed", "raw", "replaces")}
                         for item in store.list_inbox(paths)]
                report = review.review(paths)
                cards, groups = memory_cards(paths, report)
                folders = [{"dir": str(f), "label": folder_label(f, paths.projects_dir)} for f in self._folders(paths)]
                shown_dir = str(paths.memory_dir)
                if holder.get("demo"):               # the demo lives in a temp folder; its path is noise
                    folders, shown_dir = [], "the demo folder"
                return self._send(200, {
                    "inbox": inbox, "sections": groups, "index_sections": store.index_sections(paths),
                    "review": report, "memories": cards, "memory_dir": shown_dir,
                    "vault": paths.memory_dir.name, "folders": folders, "demo": bool(holder.get("demo"))})
            if url.path == "/api/search":
                query = parse_qs(url.query).get("q", [""])[0][:300]
                db = index.connect(paths)
                try:
                    index.refresh_memories(paths, db)
                    found = search.search(db, query, "all", 10, vault=str(paths.memory_dir))
                    for hit in found["memories"]:
                        hit["name"] = search.memory_name(hit["ref"])
                    return self._send(200, found)
                finally:
                    db.close()
            self._send(404, {"error": "not found"})

        def do_POST(self):
            if not self._local() or self.headers.get("X-Hippocampus") != "1":
                return self._send(403, {"error": "forbidden"})
            paths: Paths = holder["paths"]
            try:
                length = int(self.headers.get("Content-Length") or 0)
                if length > 200_000:
                    return self._send(413, {"error": "too large"})
                data = json.loads(self.rfile.read(length) or b"{}")
                if self.path == "/api/approve":
                    target = store.approve(paths, data["name"], data.get("section", ""), data.get("text"))
                    return self._send(200, {"ok": True, "file": target.name})
                if self.path == "/api/reject":
                    target = store.reject(paths, data["name"])
                    return self._send(200, {"ok": True, "moved_to": str(target)})
                if self.path == "/api/folder":
                    wanted = Path(data["dir"])
                    match = next((f for f in self._folders(paths) if f.resolve() == wanted.resolve()), None)
                    if match is None:
                        raise ValueError("that is not one of the memory folders found on this machine")
                    holder["paths"] = replace(paths, memory_dir=match)
                    return self._send(200, {"ok": True})
                self._send(404, {"error": "not found"})
            except Exception as exc:
                self._send(400, {"error": str(exc)})

    return Handler


def make_server(paths: Paths, port: int = 8377, seen: dict | None = None, demo: bool = False) -> ThreadingHTTPServer:
    return ThreadingHTTPServer(("127.0.0.1", port), make_handler({"paths": paths, "demo": demo}, seen))


def run(paths: Paths, port: int = 8377, open_browser: bool = True, auto_exit: bool = False,
        idle_seconds: int = 180, demo: bool = False) -> None:
    """Serve the app. With auto_exit, stop once the page has been closed for a few minutes."""
    url = f"http://127.0.0.1:{port}/"
    seen = {"at": time.time()}
    try:                                  # already running? then just show it
        with urllib.request.urlopen(url + "api/ping", timeout=0.6):
            if open_browser:
                webbrowser.open(url)
            print(f"Hippocampus is already running at {url}")
            return
    except OSError:
        pass
    server = make_server(paths, port, seen, demo)
    print(f"Hippocampus: {url}  (Ctrl+C to stop)")
    print(f"Memory folder: {paths.memory_dir}")
    if open_browser:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    if auto_exit:
        def watch():
            while time.time() - seen["at"] < idle_seconds:
                time.sleep(5)
            server.shutdown()
        threading.Thread(target=watch, daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
