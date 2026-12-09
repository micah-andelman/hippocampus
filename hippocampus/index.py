"""Build and refresh the SQLite full-text index over memories and session transcripts."""
import json
import re
import sqlite3
import time
from pathlib import Path

from .config import Paths
from .store import list_memories

CHUNK = 6000          # characters per indexed row
MAX_CHUNKS = 4        # cap for one very long message
SKIP_ENTRYPOINTS = {"sdk-cli"}   # headless test runs, not real conversations
_REMINDER = re.compile(r"<system-reminder>.*?</system-reminder>", re.S)
# cheap pre-filter so the huge non-message lines are never JSON-parsed
_MESSAGE_MARKS = ('"type":"user"', '"type":"assistant"', '"type": "user"', '"type": "assistant"')
_NOISE_PREFIXES = ("<local-command", "<command-name>", "<task-notification>", "Caveat:")


def connect(paths: Paths) -> sqlite3.Connection:
    paths.data_dir.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(paths.db_file, timeout=30)
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript("""
        CREATE VIRTUAL TABLE IF NOT EXISTS fts USING fts5(
            title, text,
            kind UNINDEXED, ref UNINDEXED, idx UNINDEXED, role UNINDEXED,
            ts UNINDEXED, project UNINDEXED,
            tokenize='porter unicode61');
        CREATE TABLE IF NOT EXISTS files(path TEXT PRIMARY KEY, mtime REAL, size INTEGER, ref TEXT);
        CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
    """)
    return db


def _changed(db, path: Path) -> bool:
    stat = path.stat()
    row = db.execute("SELECT mtime, size FROM files WHERE path=?", (str(path),)).fetchone()
    return row is None or row[0] != stat.st_mtime or row[1] != stat.st_size


def _forget(db, path: str) -> None:
    row = db.execute("SELECT ref FROM files WHERE path=?", (path,)).fetchone()
    if row:
        db.execute("DELETE FROM fts WHERE ref=?", (row[0],))
        db.execute("DELETE FROM files WHERE path=?", (path,))


def _remember(db, path: Path, ref: str) -> None:
    stat = path.stat()
    db.execute("INSERT OR REPLACE INTO files VALUES (?,?,?,?)", (str(path), stat.st_mtime, stat.st_size, ref))


# ---------- memories ----------

def refresh_memories(paths: Paths, db) -> int:
    """Cheap enough to run before every search (a few dozen small files)."""
    changed = 0
    seen = set()
    vault = str(paths.memory_dir)
    for mem in list_memories(paths):
        path = mem["path"]
        seen.add(str(path))
        if not _changed(db, path):
            continue
        _forget(db, str(path))
        ref = f"memory:{vault}:{path.stem}"
        db.execute("INSERT INTO fts VALUES (?,?,?,?,?,?,?,?)",
                   (f"{mem['name']} {mem['description']}", mem["body"], "memory", ref, 0,
                    mem["type"], time.strftime("%Y-%m-%d", time.localtime(mem["mtime"])), vault))
        _remember(db, path, ref)
        changed += 1
    known = db.execute("SELECT path FROM files WHERE ref LIKE 'memory:%'").fetchall()
    for (path,) in known:
        if path not in seen and Path(path).parent == paths.memory_dir:
            _forget(db, path)
            changed += 1
    db.commit()
    return changed


# ---------- session transcripts ----------

def _clean(text: str) -> str:
    text = _REMINDER.sub("", text).strip()
    if text.startswith(_NOISE_PREFIXES):
        return ""
    return text


def _message_text(record: dict) -> str:
    """The human-readable text of a transcript record (tool calls and tool results are skipped)."""
    content = (record.get("message") or {}).get("content")
    if isinstance(content, str):
        return _clean(content)
    if isinstance(content, list):
        parts = [b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text"]
        return _clean("\n".join(p for p in parts if p))
    return ""


MAX_LINE_CHARS = 4_000_000        # one transcript record; longer ones (pasted files, images) are skipped
MAX_MESSAGE_CHARS = 100_000       # text kept from one message
MAX_SESSION_MESSAGES = 20_000     # messages kept from one transcript


def _lines(handle):
    """Lines of a file, never holding more than MAX_LINE_CHARS of one line in memory."""
    while True:
        line = handle.readline(MAX_LINE_CHARS)
        if not line:
            return
        if len(line) == MAX_LINE_CHARS and not line.endswith("\n"):
            while True:                                   # throw the rest of an oversized line away
                rest = handle.readline(MAX_LINE_CHARS)
                if not rest or rest.endswith("\n"):
                    break
            continue
        yield line


def read_session(path: Path) -> dict:
    """Parse one transcript into {title, project, skip, messages:[(role, ts, text)]}."""
    title, project, skip, messages = "", "", False, []
    with open(path, encoding="utf-8", errors="replace") as handle:
        for line in _lines(handle):
            if len(messages) >= MAX_SESSION_MESSAGES:
                break
            head = line[:4000]
            is_msg = any(mark in line for mark in _MESSAGE_MARKS)
            if not is_msg and "ai-title" not in head:
                continue
            try:
                record = json.loads(line)
            except ValueError:
                continue
            kind = record.get("type")
            if kind == "ai-title":
                title = record.get("aiTitle") or title
                continue
            if kind not in ("user", "assistant") or record.get("isMeta") or record.get("isSidechain"):
                continue
            if record.get("entrypoint") in SKIP_ENTRYPOINTS:
                skip = True
                break
            project = project or record.get("cwd", "")
            text = _message_text(record)
            if text:
                messages.append((kind, record.get("timestamp", ""), text[:MAX_MESSAGE_CHARS]))
    return {"title": title, "project": project, "skip": skip, "messages": messages}


def _index_session(db, path: Path) -> int:
    session = read_session(path)
    ref = path.stem
    rows = 0
    if not session["skip"]:
        for idx, (role, ts, text) in enumerate(session["messages"]):
            for n in range(0, min(len(text), CHUNK * MAX_CHUNKS), CHUNK):
                db.execute("INSERT INTO fts VALUES (?,?,?,?,?,?,?,?)",
                           (session["title"], text[n:n + CHUNK], "session", ref, idx, role, ts,
                            session["project"] or path.parent.name))
                rows += 1
    _remember(db, path, ref)
    return rows


def refresh_sessions(paths: Paths, db, progress=None) -> dict:
    """Index new or changed transcripts. The first run reads everything; later runs are incremental."""
    files = sorted(paths.projects_dir.glob("*/*.jsonl")) if paths.projects_dir.is_dir() else []
    done = rows = 0
    for path in files:
        try:
            if not _changed(db, path):
                continue
            _forget(db, str(path))
            rows += _index_session(db, path)
            done += 1
            if done % 20 == 0:
                db.commit()
                if progress:
                    progress(done, len(files))
        except OSError:
            continue
    db.execute("INSERT OR REPLACE INTO meta VALUES ('sessions_refreshed', ?)", (str(time.time()),))
    db.commit()
    return {"files_seen": len(files), "files_indexed": done, "rows_added": rows}


def last_session_refresh(db) -> float:
    row = db.execute("SELECT v FROM meta WHERE k='sessions_refreshed'").fetchone()
    return float(row[0]) if row else 0.0


def stats(db) -> dict:
    counts = dict(db.execute("SELECT kind, count(*) FROM fts GROUP BY kind").fetchall())
    sessions = db.execute("SELECT count(DISTINCT ref) FROM fts WHERE kind='session'").fetchone()[0]
    return {"memories": counts.get("memory", 0), "session_messages": counts.get("session", 0),
            "sessions": sessions}
