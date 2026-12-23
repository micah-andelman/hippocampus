"""The local app: brain, timeline, list and insights views, the approval inbox and the health report.

Binds to 127.0.0.1 only. Changes need a custom header, which a page on another
site cannot send, so nothing outside this page can approve or reject. Every /api/ call but ping also needs a cookie
that only the window Hippocampus opened gets, so another account on this computer cannot use it either.
"""
import base64
import contextlib
import hashlib
import hmac
import http.client
import json
import math
import os
import re
import secrets
import shutil
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from dataclasses import replace
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import cloud, digest, imports, index, patterns, programs, review, search, skills, store
from .config import Paths, claude_dir, discover_memory_dirs, private_dir, shared_memory_dir

STATIC = {
    "/": ("page.html", "text/html"),
    "/app.js": ("app.js", "text/javascript"),
    "/style.css": ("style.css", "text/css"),
    "/brain3d.js": ("brain3d.js", "text/javascript"),
    "/brain.bin": ("brain.bin", "application/octet-stream"),
    "/favicon.ico": ("icon.ico", "image/x-icon"),
}
HERE = Path(__file__).parent


def _import_map_hash() -> str:
    """The page's one inline script, by hash, so the browser runs it and no other."""
    page = (HERE / "page.html").read_text(encoding="utf-8")
    script = page.split('<script type="importmap">', 1)[1].split("</script>", 1)[0]
    return base64.b64encode(hashlib.sha256(script.encode("utf-8")).digest()).decode("ascii")


# no other site can put the app in a frame, and nothing can load or run from anywhere but this server
SAFE_HEADERS = (
    ("Content-Security-Policy",
     f"default-src 'self'; script-src 'self' 'sha256-{_import_map_hash()}'; style-src 'self' 'unsafe-inline'; "
     "img-src 'self' data: blob:; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"),
    ("X-Frame-Options", "DENY"), ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "no-referrer"))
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
    # a title can be renamed from the app only where MEMORY.md gives the memory a line of its own
    own_line = {f for line in store.read_index(paths).splitlines() if line.count("](") == 1
                for f in re.findall(r"\]\(([^)]+\.md)\)", line)}
    cards, first = [], store.first_seen(paths, memories)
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
            "description": mem["description"], "body": mem["body"], "mtime": mem["mtime"],
            "title_editable": mem["file"] in own_line,
            "links": sorted({by_name[l] for l in mem["links"] if l in by_name and by_name[l] != mem["name"]}),
            "first": first[mem["file"]], "newest": newest.isoformat(), "age_days": (today - newest).days,
            "stale": stale.get(mem["name"], {}).get("why", ""),
        })
    if not sections:
        used = {c["section"] for c in cards}
        sections = [label for _, label in TYPE_GROUPS if label in used]
    return cards, sections


_counting = threading.Lock()


def count_skills(paths: Paths) -> None:
    """Read the transcripts for skills in the background: the first time, or after an update from a version that did not."""
    def work():
        try:
            db = index.connect(paths)
            try:
                index.refresh_sessions(paths, db)
            finally:
                db.close()
        except Exception as exc:                     # the page says the counts are missing; nothing else depends on it
            print(f"hippocampus: skills could not be counted: {exc}", file=sys.stderr)
        finally:
            _counting.release()
    if _counting.acquire(blocking=False):
        threading.Thread(target=work, daemon=True).start()


def sync_state(paths: Paths, demo: bool = False) -> dict:
    """Remote mode, for the page: whether it is set up, what the last sync did and what needs a look."""
    if demo or not cloud.configured(paths):
        return {"on": False, "share_summaries": False}
    last = cloud.status(paths)
    return {"on": True, "share_summaries": digest.sharing(paths), "pulled_at": last.get("pulled_at", 0),
            "pushed_at": last.get("pushed_at", 0), "pushed": last.get("pushed", 0),
            "held_back": last.get("held_back", []), "attention": cloud.needs_attention(last)}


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


def plain_error(exc: Exception) -> str:
    """What the page shows when a change fails. The app's own refusals are already sentences; what the system or
    Python says ("[WinError 32] ...: 'C:\\...'", "'name'") is put into words."""
    if isinstance(exc, OSError) and exc.errno is not None:      # from the system, not one of store's own messages
        which = Path(str(exc.filename)).name if exc.filename else ""
        reason = (exc.strerror or "it could not be read or written").rstrip(".")
        return (f"Could not change {which or 'a file'}: {reason}. If it is open in another program, close it there "
                "and try again")
    if isinstance(exc, KeyError):
        return f"The request is missing {exc.args[0] if exc.args else 'a field'}"
    if isinstance(exc, json.JSONDecodeError):
        return "The request could not be read"
    return str(exc) or "That did not work"


# ---------- the app's private key ----------

LOCKED = ("Open Hippocampus from its icon, by typing /openhippo in Claude Code, or by running hippocampus ui "
          "in a terminal.")


class Keys:
    """New random values each time the server starts. `session` is what the window's cookie holds; an opening key gets a
    window that cookie, once; `proof` is shared with a second launch through app-key.json and is never sent."""

    def __init__(self):
        self.session, self.proof = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        self._opening: dict[str, float] = {}

    def opening(self, seconds: float = 300) -> str:
        key = secrets.token_urlsafe(32)
        self._opening[key] = time.time() + seconds
        return key

    def use(self, key: str) -> bool:
        """Swap an opening key for a new session. Every earlier session ends, so whoever had one is shut out."""
        if self._opening.pop(key, 0) <= time.time():
            return False
        self.session = secrets.token_urlsafe(32)
        return True


def cookie_name(port: int) -> str:
    """Browsers share cookies between ports, so two copies of the app (the demo, say) each need a name of their own."""
    return f"hippocampus-{port}"


def _other_account(client: int, port: int) -> bool:
    """Linux only: True when a different ordinary account made the connection from port `client` to the app. An opening
    key can be seen for a moment in the list of running programs; this makes it useless to anyone else who reads it."""
    if not sys.platform.startswith("linux"):
        return False
    for table in ("/proc/net/tcp", "/proc/net/tcp6"):
        try:
            rows = Path(table).read_text(encoding="ascii", errors="replace").splitlines()[1:]
        except OSError:
            continue
        for row in rows:
            part = row.split()
            if (len(part) > 7 and part[1].endswith(f":{client:04X}") and part[2].endswith(f":{port:04X}")
                    and int(part[7]) not in (0, os.getuid())):
                return True
    return False


def _sign(proof: str, *parts) -> str:
    text = json.dumps([str(part) for part in parts])        # ASCII, and no two lists of parts look the same
    return hmac.new(proof.encode(), text.encode(), "sha256").hexdigest()


def _same(a, b: str) -> bool:
    return secrets.compare_digest(str(a).encode("utf-8", "replace"), b.encode("utf-8"))


def _proofs(data_dir: Path) -> dict:
    """What app-key.json holds: one proof for each port the app is running on."""
    try:
        data = json.loads((data_dir / "app-key.json").read_text(encoding="utf-8"))
        return {k: v for k, v in data.items() if isinstance(v, str)} if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_proofs(data_dir: Path, proofs: dict) -> None:
    file = data_dir / "app-key.json"
    if not proofs:
        file.unlink(missing_ok=True)
        return
    private_dir(data_dir)
    draft = file.with_name(f"{file.name}.{secrets.token_hex(4)}")
    with os.fdopen(os.open(draft, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as out:
        json.dump(proofs, out)
    os.replace(draft, file)


def _drop_proof(data_dir: Path, port: int, proof: str) -> None:
    proofs = _proofs(data_dir)
    if proofs.get(str(port)) == proof:                     # not one that a newer server has put there
        del proofs[str(port)]
        _write_proofs(data_dir, proofs)


def _key_from_running(port: int, data_dir: Path) -> str | None:
    """A new opening key from the app already running on `port`, or None when the program there is not it. Each side
    shows it knows the proof without sending it, so a program that only sits on the port learns nothing it can use."""
    proof = _proofs(data_dir).get(str(port))
    if not proof:
        return None
    nonce = secrets.token_urlsafe(32)
    ask = urllib.request.Request(f"http://127.0.0.1:{port}/open", method="POST",
                                 data=json.dumps({"nonce": nonce, "proof": _sign(proof, "ask", port, nonce)}).encode(),
                                 headers={"Content-Type": "application/json", "X-Hippocampus": "1"})
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(ask, timeout=5) as res:
            reply = json.loads(res.read(4096))
        key = str(reply["key"])
        return key if _same(reply["proof"], _sign(proof, "reply", port, nonce, key)) else None
    except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException):
        return None


def make_handler(holder: dict, seen: dict | None = None):
    """`holder["paths"]` is the folder being viewed; the page can switch it to another discovered folder."""
    seen = seen if seen is not None else {}
    keys: Keys = holder.setdefault("keys", Keys())

    class Handler(BaseHTTPRequestHandler):
        timeout = 30                      # seconds without a byte, so an unfinished request does not hold a thread for ever

        def parse_request(self):
            seen["at"] = time.time()
            return super().parse_request()

        def log_message(self, *args):   # keep the terminal quiet
            pass

        def _send(self, status: int, body, content_type="application/json", extra=()):
            data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            text = content_type.startswith("text/") or content_type == "application/json"
            self.send_header("Content-Type", f"{content_type}; charset=utf-8" if text else content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            for name, value in (*SAFE_HEADERS, *extra):
                self.send_header(name, value)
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

        def _has_cookie(self) -> bool:
            """True for the window Hippocampus opened."""
            pairs = (part.strip().partition("=") for part in (self.headers.get("Cookie") or "").split(";"))
            mine = cookie_name(self.server.server_address[1])
            return any([name == mine and _same(value, keys.session) for name, _, value in pairs])

        def _locked(self):
            # plain text, not JSON: a page left open from an earlier start then says the app has to be opened again
            return self._send(403, LOCKED.encode("utf-8"), "text/plain")

        def _open_page(self, query: str):
            """The page itself, for a window with the cookie. An opening key in the address is swapped for the cookie."""
            asked = parse_qs(query).get("key", [""])[0]
            port = self.server.server_address[1]
            fits = bool(asked) and not _other_account(self.client_address[1], port) and keys.use(asked)
            if not fits and not self._has_cookie():
                page = ('<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>Open Hippocampus</title>'
                        '<meta name="viewport" content="width=device-width, initial-scale=1">'
                        '<link rel="icon" href="/favicon.ico"><link rel="stylesheet" href="/style.css"></head>'
                        f'<body class="locked"><main><h1>Hippocampus</h1><p>{LOCKED}</p></main></body></html>')
                return self._send(403, page.encode("utf-8"), "text/html")
            if not asked:
                name, kind = STATIC["/"]
                return self._send(200, (HERE / name).read_bytes(), kind)
            rest = "&".join(part for part in query.split("&") if part.partition("=")[0] != "key")
            cookie = [("Set-Cookie", f"{cookie_name(port)}={keys.session}; HttpOnly; SameSite=Strict; Path=/")] if fits else []
            return self._send(303, b"", "text/plain", [("Location", "/" + (f"?{rest}" if rest else "")), *cookie])

        def _open_again(self):
            """A second launch asks for its own opening key, and shows that it can read this user's app-key.json."""
            port = self.server.server_address[1]
            try:
                length = int(self.headers.get("Content-Length") or 0)
                ask = json.loads(self.rfile.read(length)) if 0 < length <= 2000 else {}
                nonce, proof = str(ask["nonce"]), ask["proof"]
            except (ValueError, KeyError, TypeError):
                return self._locked()
            if not _same(proof, _sign(keys.proof, "ask", port, nonce)):
                return self._locked()
            key = keys.opening()
            return self._send(200, {"key": key, "proof": _sign(keys.proof, "reply", port, nonce, key)})

        def _folders(self, paths: Paths) -> list[Path]:
            found = discover_memory_dirs(paths.projects_dir)
            if not any(f.resolve() == paths.memory_dir.resolve() for f in found):
                found.insert(0, paths.memory_dir)
            return found

        def do_GET(self):
            url = urlparse(self.path)
            if not self._local(page=url.path in STATIC):
                return self._send(403, {"error": "local only"})
            if url.path == "/":
                return self._open_page(url.query)
            if url.path.startswith("/api/") and url.path != "/api/ping" and not self._has_cookie():
                return self._locked()
            paths: Paths = holder["paths"]
            if url.path in STATIC:
                name, kind = STATIC[url.path]
                return self._send(200, (HERE / name).read_bytes(), kind)
            if url.path == "/api/ping":
                return self._send(200, {"ok": True})
            if url.path == "/api/state":
                inbox = [{k: item[k] for k in ("name", "file", "description", "type", "reason", "proposed", "raw", "replaces")}
                         for item in store.list_inbox(paths)]
                for item in inbox:                   # what it would replace, so the page can show the two side by side
                    old = store.find_memory(paths, item["name"]) if item["replaces"] else None
                    item["current"] = {"description": old["description"], "body": old["body"]} if old else None
                report = review.review(paths)
                cards, groups = memory_cards(paths, report)
                folders = [{"dir": str(f), "label": folder_label(f, paths.projects_dir)} for f in self._folders(paths)]
                shown_dir = str(paths.memory_dir)
                if holder.get("demo"):               # the demo lives in a temp folder; its path is noise
                    folders, shown_dir = [], "the demo folder"
                return self._send(200, {
                    "inbox": inbox, "inbox_on": store.inbox_on(paths), "sections": groups, "index_sections": store.index_sections(paths),
                    "review": report, "memories": cards, "memory_dir": shown_dir,
                    "folders": folders, "demo": bool(holder.get("demo")),
                    "sync": sync_state(paths, bool(holder.get("demo"))),
                    "summaries": digest.recent(paths, 30)[:60], "nightly_at": digest.load(paths).get("last_run", 0),
                    "imported": imports.count(paths)})
            if url.path == "/api/history":
                name = parse_qs(url.query).get("name", [""])[0][:200]
                try:
                    return self._send(200, {"versions": store.history(paths, name)})
                except (FileNotFoundError, ValueError) as exc:
                    return self._send(404, {"error": str(exc)})
            if url.path == "/api/skills":
                state = patterns.load(paths)
                home = paths.projects_dir.parent if holder.get("demo") else claude_dir()
                db = index.connect(paths)
                try:
                    installed = skills.for_page(skills.catalog(home, db), paths.data_dir)
                    counted = index.skills_counted(db)
                finally:
                    db.close()
                if not counted:
                    count_skills(paths)
                if holder.get("demo"):               # the demo lives in a temp folder; its path is noise
                    for skill in installed:
                        skill.pop("path", None)
                return self._send(200, {
                    "installed": installed, "counted": counted, "available": skills.available(home),
                    "patterns": patterns.summary(state), "notice": patterns.NOTICE, "suggest": patterns.SUGGEST,
                    "suggested": len(patterns.suggested(state)), "last_scan": state.get("last_scan", 0),
                    "seen": len(state["seen"])})
            if url.path == "/api/session":
                asked = parse_qs(url.query)
                session_id = asked.get("id", [""])[0][:200]
                db = None
                try:
                    start = int(asked.get("from", ["0"])[0])
                    db = index.connect(paths)
                    page = search.session_page(db, session_id, start) if index.may_read(paths, db, session_id) else None
                except Exception as exc:             # a list of exclusions that cannot be read, a busy index
                    return self._send(400, {"error": plain_error(exc)})
                finally:
                    if db is not None:
                        db.close()
                if page is None:
                    return self._send(404, {"error": "This session is not in the index. Its chat was left out, or Claude Code has deleted it."})
                told = digest.load(paths)["sessions"].get(session_id, {})
                return self._send(200, {**page, "id": session_id, "project": digest._project_name(page["project"]),
                                        "title": page["title"] or told.get("title", ""), "summary": told.get("summary", "")})
            if url.path == "/api/search":
                query = parse_qs(url.query).get("q", [""])[0][:300]
                db = index.connect(paths)
                try:
                    index.refresh_memories(paths, db)
                    # the page shows matched words in colour, so they are marked with characters no text contains
                    found = search.search(db, query, "all", 10, vault=str(paths.memory_dir), marks=("\x02", "\x03"))
                    told = digest.load(paths)["sessions"]
                    for hit in found["sessions"]:
                        hit["summary"] = told.get(hit["ref"], {}).get("summary", "")
                    for hit in found["memories"]:
                        hit["name"] = search.memory_name(hit["ref"])
                    return self._send(200, found)
                finally:
                    db.close()
            self._send(404, {"error": "not found"})

        def do_POST(self):
            if not self._local() or self.headers.get("X-Hippocampus") != "1":
                return self._send(403, {"error": "forbidden"})
            if self.path == "/open":
                return self._open_again()
            if not self._has_cookie():
                return self._locked()
            paths: Paths = holder["paths"]
            demo = bool(holder.get("demo"))

            def changed():                           # remote mode only: the cloud apps see a change in seconds
                if not demo:
                    cloud.request_push(paths)
            try:
                length = int(self.headers.get("Content-Length") or 0)
                if length > 200_000:
                    return self._send(413, {"error": "too large"})
                data = json.loads(self.rfile.read(length) or b"{}")
                if self.path == "/api/approve":
                    target = store.approve(paths, data["name"], data.get("section", ""), data.get("text"))
                    changed()
                    return self._send(200, {"ok": True, "file": target.name})
                if self.path == "/api/edit":
                    target = store.edit(paths, data["name"], data.get("description"), data.get("body", ""),
                                        data.get("title"), data.get("mtime"))
                    changed()
                    return self._send(200, {"ok": True, "file": target.name})
                if self.path == "/api/create":
                    target = store.create(paths, data.get("title", ""), data.get("description", ""),
                                          data.get("type", ""), data.get("body", ""), data.get("section", ""))
                    changed()
                    return self._send(200, {"ok": True, "file": target.name, "name": target.stem})
                if self.path == "/api/delete-check":
                    # step one of two: say what would go, and hand back a token that the second step must return
                    plan = store.delete_plan(paths, data["name"])
                    token = secrets.token_urlsafe(16)
                    holder.setdefault("deletes", {})[token] = (str(paths.memory_dir), plan["file"], plan["mtime"],
                                                               time.time() + 300)
                    return self._send(200, {"ok": True, "token": token, **plan})
                if self.path == "/api/delete":
                    # step two: only with a fresh token from step one, for the same memory, unchanged since
                    pending = holder.setdefault("deletes", {}).pop(str(data.get("token", "")), None)
                    if pending is None or pending[3] < time.time():
                        raise ValueError("that confirmation has expired; press Delete again")
                    folder, file_name, mtime, _ = pending
                    if folder != str(paths.memory_dir):
                        raise ValueError("the memory folder changed since you confirmed; press Delete again")
                    name = (store.find_memory(paths, file_name) or {}).get("name", "")
                    done = store.delete(paths, file_name, mtime)
                    review.forget_note(paths, name)
                    try:
                        with contextlib.closing(index.connect(paths)) as db:
                            index.refresh_memories(paths, db)      # drop it from search too
                            index.scrub(db)                        # and from the index file itself
                    except sqlite3.Error:                          # the index is in use, but the note is already
                        pass                                       # deleted: the next refresh drops it
                    changed()
                    return self._send(200, {"ok": True, **done})
                if self.path == "/api/reject":
                    target = store.reject(paths, data["name"])
                    return self._send(200, {"ok": True, "moved_to": str(target)})
                if self.path == "/api/reviewed":
                    target = store.mark_reviewed(paths, data["name"])
                    changed()
                    return self._send(200, {"ok": True, "file": target.name})
                if self.path == "/api/list":
                    target = store.list_in_index(paths, data["name"], str(data.get("section", "")))
                    changed()
                    return self._send(200, {"ok": True, "file": target.name})
                if self.path == "/api/unlist":              # a line of MEMORY.md whose file is gone
                    store.unlist_missing(paths, str(data["file"]))
                    changed()
                    return self._send(200, {"ok": True})
                if self.path == "/api/restore":
                    target = store.restore(paths, data["name"], str(data.get("version", "")))
                    changed()
                    return self._send(200, {"ok": True, "file": target.name})
                if self.path == "/api/merge":
                    done = store.merge(paths, str(data["keep"]), str(data["drop"]), str(data.get("body", "")),
                                       str(data.get("description", "")), data.get("keep_mtime"), data.get("drop_mtime"))
                    db = index.connect(paths)
                    try:
                        index.refresh_memories(paths, db)          # the dropped note leaves search too
                    finally:
                        db.close()
                    changed()
                    return self._send(200, {"ok": True, **done})
                if self.path == "/api/keep-apart":
                    if data.get("subject"):
                        review.keep_subject(paths, str(data["subject"]), int(data.get("size") or 0))
                    else:
                        review.keep_apart(paths, str(data["a"]), str(data["b"]))
                    return self._send(200, {"ok": True})
                if self.path == "/api/disagreement":
                    ok = review.dismiss_disagreement(paths, str(data.get("key", "")))
                    return self._send(200 if ok else 404, {"ok": ok} if ok else {"error": "Not found"})
                if self.path == "/api/settings":
                    if "inbox" in data:
                        store.set_inbox(paths, bool(data["inbox"]))
                    if "share_summaries" in data:
                        digest.set_sharing(paths, bool(data["share_summaries"]))
                    changed()                        # both settings travel with the upload
                    return self._send(200, {"ok": True})
                if self.path == "/api/sync":
                    if demo:
                        raise ValueError("the demo has no cloud copy to sync with")
                    shared = shared_memory_dir(data=paths.data_dir)
                    if shared and shared.resolve() != paths.memory_dir.resolve():
                        raise ValueError("the cloud copy holds your shared memory folder; pick that one at the top, then sync")
                    code, lines = cloud.sync(paths)
                    return self._send(200, {"ok": code == 0, "lines": lines})
                if self.path == "/api/import":
                    if demo:
                        raise ValueError("the demo cannot import; run Hippocampus on your own folder")
                    got = imports.run(paths, str(data.get("path", "")).strip().strip('"'))
                    db = index.connect(paths)
                    try:
                        index.refresh_sessions(paths, db)
                    finally:
                        db.close()
                    return self._send(200, {"ok": True, **got})
                if self.path == "/api/favourite":
                    skills.set_favourite(paths.data_dir, str(data.get("key", "")), bool(data.get("on")))
                    return self._send(200, {"ok": True})
                if self.path == "/api/pattern":
                    ok = patterns.set_status(paths, str(data.get("id", "")), str(data.get("status", "")))
                    return self._send(200 if ok else 404, {"ok": ok} if ok else {"error": "No such repeat"})
                if self.path == "/api/fit":
                    return self._send(200, {"ok": fit_window(int(data.get("bar", 0)), int(data.get("edge", 0)), paths.data_dir)})
                if self.path == "/api/folder":
                    wanted = Path(data["dir"])
                    match = next((f for f in self._folders(paths) if f.resolve() == wanted.resolve()), None)
                    if match is None:
                        raise ValueError("that is not one of the memory folders found on this machine")
                    holder["paths"] = replace(paths, memory_dir=match)
                    return self._send(200, {"ok": True})
                self._send(404, {"error": "not found"})
            except Exception as exc:
                self._send(400, {"error": plain_error(exc)})

    return Handler


class Server(ThreadingHTTPServer):
    request_queue_size = 64               # the page asks for a dozen files at once; the usual queue of 5 can turn some away
    # on Windows this setting would let a second program listen on the same port
    allow_reuse_address = os.name != "nt"


def make_server(paths: Paths, port: int = 8377, seen: dict | None = None, demo: bool = False) -> ThreadingHTTPServer:
    keys = Keys()
    server = Server(("127.0.0.1", port), make_handler({"paths": paths, "demo": demo, "keys": keys}, seen))
    server.keys = keys
    return server


def _app_browser() -> str | None:
    """A browser that can show one page as its own window (Chrome, Edge, Chromium or Brave), if one is installed."""
    found = [programs.find(name) for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser",
                                              "microsoft-edge", "brave-browser", "chrome", "msedge")]
    if sys.platform == "win32":
        roots = [os.environ.get(v) for v in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
        found += [str(Path(root) / tail) for root in roots if root for tail in (
            "Google/Chrome/Application/chrome.exe", "Microsoft/Edge/Application/msedge.exe",
            "BraveSoftware/Brave-Browser/Application/brave.exe")]
    elif sys.platform == "darwin":
        found += [f"/Applications/{name}.app/Contents/MacOS/{name}" for name in
                  ("Google Chrome", "Microsoft Edge", "Chromium", "Brave Browser")]
    return next((exe for exe in found if exe and Path(exe).is_file()), None)


def fit_window(bar: int, edge: int = 0, remember: Path | None = None) -> bool:
    """Windows only: put the app's own window over everything above the taskbar, with its title bar off the top.

    `bar` is the title bar's height and `edge` the unseen resize border's width, in screen pixels, as the page
    measured them. The window is found by its exact title, which only the app's own window has (a browser tab's
    title also names the browser).
    """
    if sys.platform != "win32" or not 0 < bar <= 200 or not 0 <= edge <= 40:
        return False
    import ctypes
    from ctypes import wintypes
    user = ctypes.windll.user32
    user.FindWindowW.restype = wintypes.HWND
    user.MonitorFromWindow.restype = wintypes.HANDLE
    user.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
    user.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]

    class MonitorInfo(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("screen", wintypes.RECT), ("work", wintypes.RECT), ("flags", wintypes.DWORD)]

    try:                                  # measure in real pixels whatever the display scaling is
        user.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
        user.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        before = user.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
    except AttributeError:
        before = None
    try:
        window = user.FindWindowW("Chrome_WidgetWin_1", "Hippocampus")
        if not window or user.IsZoomed(window):
            return False
        info = MonitorInfo(); info.size = ctypes.sizeof(MonitorInfo)
        if not user.GetMonitorInfoW(user.MonitorFromWindow(window, 2), ctypes.byref(info)):
            return False
        work = info.work
        place = (work.left - edge, work.top - bar, work.right - work.left + 2 * edge, work.bottom - work.top + bar + edge)
        if remember:                      # so the next launch opens at this size, not at a small one that then jumps
            try:
                user.GetDpiForWindow.argtypes = [wintypes.HWND]
                scale = (user.GetDpiForWindow(window) or 96) / 96
                (remember / "window.json").write_text(json.dumps({"place": place, "scale": scale}), encoding="utf-8")
            except (OSError, AttributeError):
                pass
        # 0x0014: keep its place in the stack of windows, and do not take the keyboard
        return bool(user.SetWindowPos(window, None, *place, 0x0014))
    finally:
        if before:
            user.SetThreadDpiAwarenessContext(ctypes.c_void_p(before))


def _opening_place(data_dir: Path) -> list[str]:
    """Windows only: where the app's window should open. The place the last one was fitted to, when known (the
    browser counts in scaled units), else the size of the screen, so it never opens small and then jumps."""
    try:
        saved = json.loads((data_dir / "window.json").read_text(encoding="utf-8"))
        x, y, w, h = (round(v / float(saved["scale"])) for v in saved["place"])
        if w >= 400 and h >= 300:
            return [f"--window-position={x},{y}", f"--window-size={w},{h}"]
    except (OSError, ValueError, KeyError, TypeError, ZeroDivisionError):
        pass
    try:
        import ctypes
        user = ctypes.windll.user32
        return ["--window-position=0,0", f"--window-size={user.GetSystemMetrics(16)},{user.GetSystemMetrics(17)}"]   # the work area
    except (OSError, AttributeError):
        return ["--window-position=0,0", "--window-size=1280,800"]


def _json_file(path: Path, change) -> None:
    """Change a JSON settings file in place. Leaves it alone if it is missing, a link, or not a settings object."""
    try:
        if not path.is_file() or path.is_symlink():
            return
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            change(data)
            path.write_text(json.dumps(data), encoding="utf-8")
    except (OSError, ValueError):
        pass


def prepare_profile(profile: Path) -> None:
    """Make the app's own browser profile open just the one window asked for.

    When the browser was stopped without closing properly (a restart, a power cut, Windows ending it), it marks the
    profile as crashed and next time brings the old window back beside the new one. It is also told not to restore
    pages and not to keep running in the background after the window closes, which is how it would get stopped
    uncleanly in the first place."""
    def clean(prefs):
        prefs.setdefault("profile", {}).update({"exit_type": "Normal", "exited_cleanly": True})
        prefs.setdefault("session", {})["restore_on_startup"] = 5          # 5: start fresh, never restore
    _json_file(profile / "Default" / "Preferences", clean)
    _json_file(profile / "Local State", lambda state: state.setdefault("background_mode", {}).update({"enabled": False}))


# what the browser downloads into the window's profile for features the app never uses
_BROWSER_EXTRAS = ("optimization_guide_model_store", "component_crx_cache", "WasmTtsEngine", "OnDeviceHeadSuggestModel",
                   "GrShaderCache", "ShaderCache", "GraphiteDawnCache", "Default/Cache", "Default/Code Cache",
                   "Default/GPUCache", "Default/Download Service", "Default/Service Worker/CacheStorage")


def trim_profile(profile: Path) -> int:
    """Clear the caches and downloaded extras in the app window's own browser profile (never a memory, never
    anything of the user's). Returns how many folders were cleared. Called before the window opens."""
    cleared = 0
    try:
        root = profile.resolve()
    except OSError:
        return 0
    if profile.is_symlink() or not profile.is_dir() or profile.name != "window":
        return 0
    for name in _BROWSER_EXTRAS:
        folder = profile / name
        try:
            if folder.is_dir() and not folder.is_symlink() and root in folder.resolve().parents:
                shutil.rmtree(folder, ignore_errors=True)
                cleared += 1
        except OSError:
            continue
    return cleared


def _signed_out_window() -> bool:
    """Windows only: is a window open whose key is no longer good? The page puts it in its title (app.js, setSignedOut)."""
    if sys.platform != "win32":
        return False
    import ctypes
    from ctypes import wintypes
    find = ctypes.windll.user32.FindWindowW
    find.restype = wintypes.HWND
    return bool(find("Chrome_WidgetWin_1", "Hippocampus (signed out)"))


def focus_window() -> bool:
    """Windows only: if the app's window is already open (minimized too), bring it to the front. True if it was."""
    if sys.platform != "win32":
        return False
    import ctypes
    from ctypes import wintypes
    user = ctypes.windll.user32
    user.FindWindowW.restype = wintypes.HWND
    window = user.FindWindowW("Chrome_WidgetWin_1", "Hippocampus")    # exact title: only the app's own window
    if not window:
        return False
    if user.IsIconic(window):
        user.ShowWindow(window, 9)                                       # SW_RESTORE
    _identify(window)
    user.SetForegroundWindow(window)
    return True


def _identify(window: int) -> bool:
    """Windows only: the open window is Hippocampus to the taskbar, not the browser (see winshell). Never raises."""
    try:
        from . import winshell
        from .setup import app_command, windowless
        icon = HERE / "icon.ico"
        return winshell.mark_window(window, subprocess.list2cmdline(windowless(app_command())),
                                    str(icon) if icon.is_file() else "")
    except Exception:
        return False


def _identify_when_open() -> None:
    """Wait for the app's new window, then identify it. Runs on its own thread; never raises."""
    try:
        from . import winshell
        window = winshell.find_app_window()
        if window:
            _identify(window)
    except Exception:
        pass


def show(url: str, data_dir: Path, tab: bool = False, new: bool = False) -> None:
    """Open the app: in a window of its own that fills the screen, with no title bar, tabs or address bar; or in a
    browser tab.

    The page draws its own close button there (it is told by the ?app in the address). On Windows the page then
    asks for fit_window, which hides the title bar and leaves the taskbar showing; elsewhere it opens maximized.
    The window keeps its own small browser profile in the data folder, so it opens the same way every time and
    carries none of your extensions. Without a browser that can do this, it opens as a tab.

    `url` carries the opening key. `new` means the server has just started: a window still open from before does not
    have its cookie, so a new one opens. The same goes for a window that was signed out: its title says so, and
    focus_window does not take it for a working one. They share a browser profile, so the older window works again too.
    """
    exe = None if tab else _app_browser()
    if exe:
        there = focus_window()
        if there and not new:
            return
        if not there and not _signed_out_window():          # never tidy the profile of a browser that is using it
            trim_profile(data_dir / "window")
            prepare_profile(data_dir / "window")
        try:
            # on Windows it must not start maximized: a maximized window cannot be placed (see fit_window)
            size = _opening_place(data_dir) if sys.platform == "win32" else ["--start-maximized"]
            subprocess.Popen([exe, f"--app={url}{'&' if '?' in url else '?'}app", f"--user-data-dir={data_dir / 'window'}", *size,
                              "--no-first-run", "--no-default-browser-check", "--disable-session-crashed-bubble",
                              "--disable-component-update", "--disable-background-networking",
                              "--disable-features=OptimizationGuideModelDownloading,OptimizationHints,Translate",
                              "--hide-crash-restore-bubble"],
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             cwd=programs.safe_dir())
            if sys.platform == "win32":
                # not a daemon: when the app was already running, this process ends as soon as the window is
                # asked for, and a daemon thread would die before the window exists to be identified
                threading.Thread(target=_identify_when_open).start()
            return
        except OSError:
            pass
    webbrowser.open(url)


def run(paths: Paths, port: int = 8377, open_browser: bool = True, auto_exit: bool = False,
        idle_seconds: int = 180, demo: bool = False, tab: bool = False) -> None:
    """Serve the app. With auto_exit, stop once the page has been closed for a few minutes."""
    url = f"http://127.0.0.1:{port}/"
    seen = {"at": time.time()}
    taken = (f"Port {port} is in use by another program, or by a Hippocampus showing other data (the demo, say) or an "
             f"older version. Close it, or choose another port: hippocampus {'demo' if demo else 'ui'} --port {port + 1}")
    try:                                  # already running? then just show it
        socket.create_connection(("127.0.0.1", port), timeout=0.6).close()
        listening = True
    except OSError:
        listening = False
    if listening:
        key = _key_from_running(port, paths.data_dir)
        if key is None:                   # it may have started this moment, before it wrote its file
            time.sleep(0.5)
            key = _key_from_running(port, paths.data_dir)
        if key is None:
            raise SystemExit(taken)
        address = f"{url}?key={key}"
        if open_browser:
            show(address, paths.data_dir, tab)
        print(f"Hippocampus is already running at {url if open_browser else address}")
        return
    try:
        server = make_server(paths, port, seen, demo)
    except OSError as exc:
        raise SystemExit(taken) from exc
    keys = server.keys
    # with no window to open, the address printed here is the way in; it works once
    address = url if open_browser else f"{url}?key={keys.opening(math.inf)}"
    print(f"Hippocampus: {address}  (Ctrl+C to stop)")
    print(f"Memory folder: {paths.memory_dir}")
    if open_browser:
        threading.Timer(0.4, lambda: show(f"{url}?key={keys.opening()}", paths.data_dir, tab, new=True)).start()
    if auto_exit:
        def watch():
            while time.time() - seen["at"] < idle_seconds:
                time.sleep(5)
            server.shutdown()
        threading.Thread(target=watch, daemon=True).start()
    try:
        _write_proofs(paths.data_dir, {**_proofs(paths.data_dir), str(port): keys.proof})
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        _drop_proof(paths.data_dir, port, keys.proof)
