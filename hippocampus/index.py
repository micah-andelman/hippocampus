"""Build and refresh the SQLite full-text index over memories and session transcripts."""
import json
import os
import re
import sqlite3
import sys
import time
from pathlib import Path

from .config import Paths, encode_project
from .store import is_plain_file, list_memories

SCHEMA = "4"          # bump to rebuild every index; the index only holds what the files already say

CHUNK = 6000          # characters per indexed row
MAX_CHUNKS = 4        # cap for one very long message
SKIP_ENTRYPOINTS = {"sdk-cli"}   # headless test runs, not real conversations
_REMINDER = re.compile(r"<system-reminder>.*?</system-reminder>", re.S)
# cheap pre-filter so the huge non-message lines are never JSON-parsed
_MESSAGE_MARKS = ('"type":"user"', '"type":"assistant"', '"type": "user"', '"type": "assistant"')
_NOISE_PREFIXES = ("<local-command", "<command-name>", "<task-notification>", "Caveat:")
# Typing /hippoignore (or the plugin's /hippocampus:hippoignore) keeps the whole conversation out of the index.
# Claude Code records a typed command as a user message that starts with this tag, so the marker stays in the
# transcript: the rule holds for what came before the command, what comes after, and every later refresh.
_IGNORE_COMMAND = re.compile(r"\s*<command-name>/(?:hippocampus:)?hippoignore</command-name>")


def connect(paths: Paths) -> sqlite3.Connection:
    paths.data_dir.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(paths.db_file, timeout=30)
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA synchronous=NORMAL")
    db.execute("CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT)")
    def current() -> bool:
        row = db.execute("SELECT v FROM meta WHERE k='schema'").fetchone()
        return row is not None and row[0] == SCHEMA
    if not current():                                   # an older layout: start again from the files
        db.execute("BEGIN IMMEDIATE")                   # wait for any other process doing the same
        if not current():
            for table in ("fts", "notes", "files", "rows"):
                db.execute(f"DROP TABLE IF EXISTS {table}")
            db.execute("DELETE FROM meta")
            db.execute("INSERT INTO meta VALUES ('schema', ?)", (SCHEMA,))
        db.commit()
    columns = ("title, text, kind UNINDEXED, ref UNINDEXED, idx UNINDEXED, role UNINDEXED, "
               "ts UNINDEXED, project UNINDEXED, tokenize='porter unicode61'")
    db.executescript(f"""
        CREATE VIRTUAL TABLE IF NOT EXISTS fts USING fts5({columns});      -- session messages
        CREATE VIRTUAL TABLE IF NOT EXISTS notes USING fts5({columns});    -- memories, kept apart so a
                                                                           -- search of one never reads the other
        CREATE TABLE IF NOT EXISTS files(path TEXT PRIMARY KEY, mtime REAL, size INTEGER, ref TEXT);
        CREATE TABLE IF NOT EXISTS rows(src TEXT, ref TEXT, idx INTEGER, id INTEGER);  -- src: the file
        CREATE INDEX IF NOT EXISTS rows_src ON rows(src);
        CREATE INDEX IF NOT EXISTS rows_ref ON rows(ref, idx);
    """)
    return db


def table_of(ref: str) -> str:
    return "notes" if ref.startswith("memory:") else "fts"


def _add(db, src: str, ref: str, idx: int, values: tuple) -> None:
    """Insert one searchable row and note where it is, so a file's rows can be found and removed without a scan."""
    cursor = db.execute(f"INSERT INTO {table_of(ref)} VALUES (?,?,?,?,?,?,?,?)", values)
    db.execute("INSERT INTO rows VALUES (?,?,?,?)", (src, ref, idx, cursor.lastrowid))


def _drop(db, src: str, table: str) -> None:
    """Remove the rows that came from one file. Rows are owned by the file, never by a session id alone:
    two project folders can hold transcripts with the same name, and one must not erase the other."""
    db.execute(f"DELETE FROM {table} WHERE rowid IN (SELECT id FROM rows WHERE src=?)", (src,))
    db.execute("DELETE FROM rows WHERE src=?", (src,))


# ---------- what to leave out ----------

class ExclusionError(Exception):
    """The list of what to leave out exists but cannot be read. Nothing is indexed until it is fixed."""


def load_exclusions(paths: Paths) -> dict:
    """{'projects': [text matched against the project path], 'sessions': [session ids]}

    No file means nothing is excluded. A file that cannot be read or understood is an error, not an empty
    list: guessing "nothing excluded" would index exactly what the user asked to keep out.
    """
    if not paths.exclude_file.exists() and not paths.exclude_file.is_symlink():
        return {"projects": [], "sessions": []}
    try:
        data = json.loads(paths.exclude_file.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("not an object")
        out = {}
        for key in ("projects", "sessions"):
            values = data.get(key, [])
            if not isinstance(values, list):
                raise ValueError(f"'{key}' is not a list")
            out[key] = [str(v) for v in values if str(v).strip()]
        return out
    except (OSError, ValueError) as exc:
        raise ExclusionError(f"{paths.exclude_file} cannot be read ({exc}). Fix or remove it; "
                             "no sessions are indexed until then.") from exc


def save_exclusions(paths: Paths, exclusions: dict) -> None:
    paths.data_dir.mkdir(parents=True, exist_ok=True)
    clean = {key: sorted(set(exclusions.get(key, []))) for key in ("projects", "sessions")}
    draft = paths.exclude_file.with_name(paths.exclude_file.name + ".new")
    draft.write_text(json.dumps(clean, indent=2) + "\n", encoding="utf-8")
    os.replace(draft, paths.exclude_file)            # all or nothing: never a half-written list


def is_excluded(path: Path, exclusions: dict) -> bool:
    """True for a transcript the user has asked to keep out of the index."""
    if path.stem in exclusions["sessions"]:
        return True
    folder = path.parent.name.lower()                   # the project path, as Claude Code encodes it
    return any(encode_project(text).lower() in folder for text in exclusions["projects"])


def apply_exclusions(paths: Paths, db) -> int:
    """Remove already-indexed transcripts that are now excluded. Returns how many were removed."""
    exclusions = load_exclusions(paths)
    removed = 0
    for (path,) in db.execute("SELECT path FROM files WHERE ref NOT LIKE 'memory:%'").fetchall():
        if is_excluded(Path(path), exclusions):
            _forget(db, path)
            removed += 1
    db.commit()
    return removed


def _changed(db, path: Path) -> bool:
    stat = path.stat()
    row = db.execute("SELECT mtime, size FROM files WHERE path=?", (str(path),)).fetchone()
    return row is None or row[0] != stat.st_mtime or row[1] != stat.st_size


def _forget(db, path: str) -> None:
    row = db.execute("SELECT ref FROM files WHERE path=?", (path,)).fetchone()
    if row:
        _drop(db, path, table_of(row[0]))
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
        _drop(db, str(path), "notes")
        _add(db, str(path), ref, 0, (f"{mem['name']} {mem['description']}", mem["body"], "memory", ref, 0,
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


def _texts(record: dict) -> list[str] | None:
    """The text parts of a record's message, or None when it has none in a shape we know."""
    message = record.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if isinstance(content, str):
        return [content]
    if isinstance(content, list):
        return [b["text"] for b in content
                if isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("text"), str)]
    return None


def _asks_to_be_left_out(record: dict) -> bool:
    """True for the user's own /hippoignore command (not a mention of it in a reply, a tool result or a paste)."""
    if record.get("type") != "user":
        return False
    return any(_IGNORE_COMMAND.match(t) for t in _texts(record) or [])


def _message_text(record: dict) -> str:
    """The human-readable text of a transcript record (tool calls and tool results are skipped)."""
    texts = _texts(record)
    return _clean("\n".join(t for t in texts if t)) if texts else ""


def _text_field(record: dict, key: str) -> str:
    value = record.get(key)
    return value if isinstance(value, str) else ""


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
            if not isinstance(record, dict):                # a record in a shape we do not know: skip it
                continue
            kind = record.get("type")
            if kind == "ai-title":
                title = _text_field(record, "aiTitle") or title
                continue
            if _asks_to_be_left_out(record):
                skip = True
                break
            if kind not in ("user", "assistant") or record.get("isMeta") or record.get("isSidechain"):
                continue
            if record.get("entrypoint") in SKIP_ENTRYPOINTS:
                skip = True
                break
            project = project or _text_field(record, "cwd")
            text = _message_text(record)
            if text:
                messages.append((kind, _text_field(record, "timestamp"), text[:MAX_MESSAGE_CHARS]))
    return {"title": title, "project": project, "skip": skip, "messages": messages}


def _index_session(db, path: Path) -> int:
    session = read_session(path)
    ref = path.stem
    rows = 0
    # Removing first is also the first write of this transaction, so it waits for any other process that
    # is indexing the same file and then sees what that process wrote: two indexers never leave duplicates.
    _drop(db, str(path), "fts")
    if not session["skip"]:
        for idx, (role, ts, text) in enumerate(session["messages"]):
            for n in range(0, min(len(text), CHUNK * MAX_CHUNKS), CHUNK):
                _add(db, str(path), ref, idx, (session["title"], text[n:n + CHUNK], "session", ref, idx, role, ts,
                                    session["project"] or path.parent.name))
                rows += 1
    _remember(db, path, ref)
    return rows


def imported_dir(paths: Paths) -> Path:
    """Conversations brought in from elsewhere (`hippocampus import`), kept in the transcript format."""
    return paths.data_dir / "imported"


def session_files(paths: Paths) -> list[Path]:
    """Every transcript: Claude Code's own, then imported conversations."""
    files = sorted(paths.projects_dir.glob("*/*.jsonl")) if paths.projects_dir.is_dir() else []
    extra = imported_dir(paths)
    if extra.is_dir() and not extra.is_symlink():
        files += sorted(p for p in extra.glob("*/*.jsonl") if is_plain_file(p))
    return files


def refresh_sessions(paths: Paths, db, progress=None) -> dict:
    """Index new or changed transcripts. The first run reads everything; later runs are incremental."""
    files = session_files(paths)
    exclusions = load_exclusions(paths)
    done = rows = 0
    for path in files:
        try:
            if is_excluded(path, exclusions):
                _forget(db, str(path))
                continue
            if not _changed(db, path):
                continue
            rows += _index_session(db, path)
            db.commit()                      # one transcript per transaction: other sessions are never kept waiting long
            done += 1
            if progress and done % 20 == 0:
                progress(done, len(files))
        except OSError:                      # locked or vanished: try again next time
            db.rollback()
            continue
        except Exception as exc:             # anything else about this one file: skip it until it changes
            db.rollback()
            print(f"hippocampus: skipped {path.name}: {exc}", file=sys.stderr)
            try:
                _drop(db, str(path), "fts")
                _remember(db, path, path.stem)
                db.commit()
            except OSError:
                db.rollback()
    # a transcript that was deleted must not stay searchable, and that holds when the whole folder is gone too
    here, current = (str(paths.projects_dir), str(imported_dir(paths))), {str(p) for p in files}
    for (path,) in db.execute("SELECT path FROM files WHERE ref NOT LIKE 'memory:%'").fetchall():
        if path not in current and path.startswith(here):
            _forget(db, path)
    db.execute("INSERT OR REPLACE INTO meta VALUES ('sessions_refreshed', ?)", (str(time.time()),))
    db.commit()
    return {"files_seen": len(files), "files_indexed": done, "rows_added": rows}


def last_session_refresh(db) -> float:
    row = db.execute("SELECT v FROM meta WHERE k='sessions_refreshed'").fetchone()
    return float(row[0]) if row else 0.0


def stats(db) -> dict:
    memories = db.execute("SELECT count(*) FROM notes").fetchone()[0]
    messages = db.execute("SELECT count(*) FROM fts").fetchone()[0]
    sessions = db.execute("SELECT count(DISTINCT ref) FROM rows WHERE ref NOT LIKE 'memory:%'").fetchone()[0]
    return {"memories": memories, "session_messages": messages, "sessions": sessions}
