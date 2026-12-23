"""Build and refresh the SQLite full-text index over memories and session transcripts."""
import json
import os
import re
import sqlite3
import sys
import time
from pathlib import Path

from .config import encode_project, Paths, private_dir
from .store import is_plain_file, list_memories

SCHEMA = "5"          # bump to rebuild every index; the index only holds what the files already say

CHUNK = 6000          # characters per indexed row
MAX_CHUNKS = 4        # cap for one very long message
SCRUB_WAIT_MS = 2000  # how long a clean-up waits for other programs before leaving it to the next refresh
SKIP_ENTRYPOINTS = {"sdk-cli"}   # headless test runs, not real conversations
# cheap pre-filter so the huge non-message lines are never JSON-parsed
_MESSAGE_MARKS = ('"type":"user"', '"type":"assistant"', '"type": "user"', '"type": "assistant"')
_NOISE_PREFIXES = ("<local-command", "<command-name>", "<command-message>", "<task-notification>", "Caveat:")
# Typing /hippoignore (or the plugin's /hippocampus:hippoignore) keeps the whole conversation out of the index.
# Claude Code records a typed command as a user message that starts with this tag, so the marker stays in the
# transcript: the rule holds for what came before the command, what comes after, and every later refresh.
_IGNORE_COMMAND = re.compile(r"\s*(?:<command-message>[^<]*</command-message>\s*)?<command-name>/(?:hippocampus:)?hippoignore</command-name>")


def _without_reminders(text: str) -> str:
    """Drop <system-reminder> blocks. A plain scan: the regular expression took minutes on unclosed tags."""
    out, at = [], 0
    while (start := text.find("<system-reminder>", at)) >= 0:
        end = text.find("</system-reminder>", start)
        if end < 0:
            break
        out.append(text[at:start])
        at = end + len("</system-reminder>")
    return "".join(out) + text[at:]


def connect(paths: Paths) -> sqlite3.Connection:
    private_dir(paths.data_dir)
    db = sqlite3.connect(paths.db_file, timeout=30)
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA synchronous=NORMAL")
    db.execute("PRAGMA secure_delete=ON")               # removed text is overwritten, not just unlinked
    db.execute("CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT)")
    def current() -> bool:
        row = db.execute("SELECT v FROM meta WHERE k='schema'").fetchone()
        return row is not None and row[0] == SCHEMA
    rebuilt = False
    if not current():                                   # an older layout: start again from the files
        db.execute("BEGIN IMMEDIATE")                   # wait for any other process doing the same
        if not current():
            for table in ("fts", "notes", "files", "rows", "chats", "skill_uses"):
                db.execute(f"DROP TABLE IF EXISTS {table}")
            db.execute("DELETE FROM meta")
            db.execute("INSERT INTO meta VALUES ('schema', ?)", (SCHEMA,))
            _want_scrub(db)                             # the old layout's text must not stay in the file
            rebuilt = True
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
        CREATE TABLE IF NOT EXISTS left_out(id TEXT PRIMARY KEY);          -- chats the user asked to keep out
        -- for the skill list: one row per transcript read, with the skills Claude Code offered in it (only the
        -- newest chat of each project keeps that text), and one row per use of a skill or command
        CREATE TABLE IF NOT EXISTS chats(src TEXT PRIMARY KEY, project TEXT, ts TEXT, skills TEXT);
        CREATE TABLE IF NOT EXISTS skill_uses(src TEXT, name TEXT, ts TEXT, who TEXT);
        CREATE INDEX IF NOT EXISTS skill_uses_src ON skill_uses(src);
    """)
    if rebuilt:
        scrub(db)
    return db


def _want_scrub(db, what: str = "all") -> None:
    """Note, in the same transaction as a removal, that its words still have to leave the file. "notes" is the quick
    kind, for a memory that was only edited: its table is small, so the whole file need not be written again."""
    if what == "all" or not _scrub_due(db).startswith("all"):
        db.execute("INSERT OR REPLACE INTO meta VALUES ('scrub', ?)", (f"{what} {time.time_ns()}",))   # each note differs


def _scrub_due(db) -> str:
    row = db.execute("SELECT v FROM meta WHERE k='scrub'").fetchone()
    return row[0] if row else ""


def scrub(db) -> bool:
    """After something was removed: leave none of its words in the index file or beside it.
    The full-text tables keep removed words in their own pages until they are merged. When another program is using
    the index this gives up without an error: the note left by _want_scrub stays, and the next refresh tries again."""
    wait = db.execute("PRAGMA busy_timeout").fetchone()[0]
    db.execute(f"PRAGMA busy_timeout={SCRUB_WAIT_MS}")
    try:
        due = _scrub_due(db)
        if due != "log":
            quick = due.startswith("notes")
            for table in ("notes",) if quick else ("fts", "notes"):
                db.execute(f"INSERT INTO {table}({table}) VALUES ('optimize')")
            db.commit()
            if not quick:
                db.execute("VACUUM")
            # from here only the write-ahead log is left, unless another program removed something meanwhile
            db.execute("UPDATE meta SET v='log' WHERE k='scrub' AND v=?", (due,))
            db.commit()
        if db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]:
            return False                                # a reader still needs the log; SQLite says so, it does not raise
        db.execute("DELETE FROM meta WHERE k='scrub' AND v='log'")
        db.commit()
        return not _scrub_due(db)
    except sqlite3.OperationalError:
        db.rollback()
        return False
    finally:
        db.execute(f"PRAGMA busy_timeout={wait}")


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
    if table == "fts":
        db.execute("DELETE FROM chats WHERE src=?", (src,))
        db.execute("DELETE FROM skill_uses WHERE src=?", (src,))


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
    private_dir(paths.data_dir)
    clean = {key: sorted(set(exclusions.get(key, []))) for key in ("projects", "sessions")}
    draft = paths.exclude_file.with_name(paths.exclude_file.name + ".new")
    draft.write_text(json.dumps(clean, indent=2) + "\n", encoding="utf-8")
    os.replace(draft, paths.exclude_file)            # all or nothing: never a half-written list


def project_match(text: str) -> str:
    """What an excluded project is matched by: its text as Claude Code encodes paths, without the slashes and dots
    around it. A letter Claude Code cannot keep (é, 客) stays as a dash, so the match never shrinks to the rest."""
    text = re.sub(r"^[^A-Za-z0-9\u0080-\U0010ffff]+|[^A-Za-z0-9\u0080-\U0010ffff]+$", "", text)
    wanted = encode_project(text).lower()
    return wanted if wanted.strip("-") else ""


def is_excluded(path: Path, exclusions: dict) -> bool:
    """True for a transcript the user has asked to keep out of the index."""
    if path.stem in exclusions["sessions"]:
        return True
    folder = path.parent.name.lower()                   # the project path, as Claude Code encodes it
    return any(text and text in folder for text in map(project_match, exclusions["projects"]))


def _leave_out(db, session_id: str) -> None:
    """Remember, in the same transaction, that the user asked to keep this chat out."""
    if not db.execute("SELECT 1 FROM left_out WHERE id=?", (session_id,)).fetchone():
        db.execute("INSERT INTO left_out VALUES (?)", (session_id,))


def _left_out(db, exclusions: dict) -> set[str]:
    return {sid for (sid,) in db.execute("SELECT id FROM left_out")} | set(exclusions["sessions"])


def left_out_ids(paths: Paths) -> set[str]:
    """Every chat the user asked to keep out, for a program that has not opened the index."""
    exclusions = load_exclusions(paths)
    if not paths.db_file.is_file():
        return set(exclusions["sessions"])
    db = sqlite3.connect(paths.db_file, timeout=5)
    try:
        return _left_out(db, exclusions)
    except sqlite3.Error:                               # busy, or from an older version: the next refresh cleans up
        return set(exclusions["sessions"])
    finally:
        db.close()


def _forget_nightly(paths: Paths, session_ids: set[str]) -> None:
    """Take chats that were left out on purpose out of the nightly read's files too."""
    if session_ids:
        from . import digest, patterns                  # they import this module
        digest.forget(paths, session_ids)
        patterns.forget(paths, session_ids)


def apply_exclusions(paths: Paths, db) -> int:
    """Remove already-indexed transcripts that are now excluded. Returns how many were removed."""
    exclusions = load_exclusions(paths)
    removed = 0
    for (path,) in db.execute("SELECT path FROM files WHERE ref NOT LIKE 'memory:%'").fetchall():
        if is_excluded(Path(path), exclusions):
            _forget(db, path)
            _want_scrub(db)
            _leave_out(db, Path(path).stem)
            removed += 1
    db.commit()
    _forget_nightly(paths, _left_out(db, exclusions))
    if removed:
        scrub(db)
    return removed


def _changed(db, path: Path) -> bool:
    stat = path.stat()
    row = db.execute("SELECT mtime, size FROM files WHERE path=?", (str(path),)).fetchone()
    return row is None or row[0] != stat.st_mtime or row[1] != stat.st_size


def _known(db, path: Path) -> bool:
    return db.execute("SELECT 1 FROM rows WHERE src=? LIMIT 1", (str(path),)).fetchone() is not None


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
        if _known(db, path):                        # its old words have to leave the file as well
            _want_scrub(db, "notes")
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
            _want_scrub(db)
            changed += 1
    db.commit()
    return changed


# ---------- session transcripts ----------

def _clean(text: str) -> str:
    text = _without_reminders(text).strip()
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


_COMMAND = re.compile(r"\s*(?:<command-message>[^<]*</command-message>\s*)?<command-name>/([^<\s]{1,200})</command-name>")
MAX_SKILLS_LISTED = 2000
MAX_SKILL_TEXT = 1500             # characters kept of one skill's description


def _skills_offered(attachment: dict) -> dict:
    """{name: description} from the list of skills Claude Code gives Claude in a chat: "- name: description" for
    each, where a description may run over several lines. `names` says which names are in it."""
    content, names = attachment.get("content"), attachment.get("names")
    if not isinstance(content, str):
        return {}
    if not isinstance(names, list):
        names = re.findall(r"^- ([^\s:]+(?::[^\s:]+)*)(?=:\s|$)", content, re.M)
    spots, at = [], 0
    for name in [n for n in names if isinstance(n, str) and 0 < len(n) <= 200][:MAX_SKILLS_LISTED]:
        found = re.compile(r"^- " + re.escape(name) + r"(?=:\s|\s*$)", re.M).search(content, at)
        if found:
            spots.append((name, found.start(), found.end()))
            at = found.end()
    offered = {}
    for number, (name, _, end) in enumerate(spots):
        stop = spots[number + 1][1] if number + 1 < len(spots) else len(content)
        text = " ".join(content[end:stop].lstrip(":").split())
        if len(text) > 1 and text[0] == text[-1] == '"':              # a connector's words come in quotes
            text = text[1:-1]
        offered[name] = text[:MAX_SKILL_TEXT]
    return offered


def _skill_uses(record: dict) -> list[tuple[str, str]]:
    """The skills and commands one message used: [(name, "you" | "claude")]. Names only, never what was typed after."""
    if record.get("type") == "user":
        return [(m.group(1), "you") for m in map(_COMMAND.match, _texts(record) or []) if m]
    message = record.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    uses = []
    for block in content if isinstance(content, list) else []:
        if isinstance(block, dict) and block.get("type") == "tool_use" and block.get("name") == "Skill":
            name = block["input"].get("skill") if isinstance(block.get("input"), dict) else None
            if isinstance(name, str) and 0 < len(name) <= 200:
                uses.append((name.lstrip("/"), "claude"))
    return uses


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
    """Parse one transcript into {title, project, skip, messages:[(role, ts, text)], uses:[(skill, ts, who)],
    offered:{skill: description}, offered_at}."""
    title, project, skip, messages = "", "", False, []
    uses, offered, offered_at = [], {}, ""
    with open(path, encoding="utf-8", errors="replace") as handle:
        for line in _lines(handle):
            full = len(messages) >= MAX_SESSION_MESSAGES
            if full and "hippoignore" not in line:       # keep no more, but look for the command to the end
                continue
            head = line[:4000]
            is_msg = any(mark in line for mark in _MESSAGE_MARKS)
            if not is_msg and "ai-title" not in head and '"skill_listing"' not in line:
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
            if kind == "attachment":
                extra = record.get("attachment")
                if isinstance(extra, dict) and extra.get("type") == "skill_listing" and not record.get("isSidechain"):
                    offered.update(_skills_offered(extra))           # the first is the whole list, later ones add to it
                    offered_at = _text_field(record, "timestamp") or offered_at
                continue
            if _asks_to_be_left_out(record):
                skip = True
                break
            if full:
                continue
            if kind not in ("user", "assistant") or record.get("isMeta") or record.get("isSidechain"):
                continue
            if record.get("entrypoint") in SKIP_ENTRYPOINTS:
                skip = True
                break
            project = project or _text_field(record, "cwd")
            uses += [(name, _text_field(record, "timestamp"), who) for name, who in _skill_uses(record)]
            text = _message_text(record)
            if text:
                messages.append((kind, _text_field(record, "timestamp"), text[:MAX_MESSAGE_CHARS]))
    return {"title": title, "project": project, "skip": skip, "messages": messages,
            "uses": uses, "offered": offered, "offered_at": offered_at}


def _note_skills(db, path: Path, session: dict | None) -> None:
    """Keep what one transcript says about skills. A chat that was left out, or cannot be read, leaves only the mark
    that it was looked at."""
    src = str(path)
    db.execute("DELETE FROM skill_uses WHERE src=?", (src,))
    if session is None or session["skip"]:
        db.execute("INSERT OR REPLACE INTO chats VALUES (?,'','','')", (src,))
        return
    project, ts, offered = session["project"], session["offered_at"], session["offered"]
    if offered:
        if db.execute("SELECT 1 FROM chats WHERE project=? AND src<>? AND skills<>'' AND ts>? LIMIT 1", (project, src, ts)).fetchone():
            offered = {}
        else:
            db.execute("UPDATE chats SET skills='' WHERE project=? AND src<>?", (project, src))
    db.execute("INSERT OR REPLACE INTO chats VALUES (?,?,?,?)",
               (src, project, ts, json.dumps(offered, ensure_ascii=False) if offered else ""))
    db.executemany("INSERT INTO skill_uses VALUES (?,?,?,?)", [(src, *use) for use in session["uses"]])


def skills_counted(db) -> bool:
    """False until the transcripts have been read for skills: a new index, or one from before Hippocampus did that."""
    return db.execute("SELECT 1 FROM meta WHERE k='skills_read'").fetchone() is not None


def _index_session(db, path: Path) -> tuple[int, bool]:
    """Index one transcript. Returns the rows added, and whether the chat asked to be left out."""
    session = read_session(path)
    ref = path.stem
    rows = 0
    # Removing first is also the first write of this transaction, so it waits for any other process that
    # is indexing the same file and then sees what that process wrote: two indexers never leave duplicates.
    _drop(db, str(path), "fts")
    if session["skip"]:
        _leave_out(db, ref)
    else:
        db.execute("DELETE FROM left_out WHERE id=?", (ref,))       # its project is no longer excluded
        for idx, (role, ts, text) in enumerate(session["messages"]):
            for n in range(0, min(len(text), CHUNK * MAX_CHUNKS), CHUNK):
                _add(db, str(path), ref, idx, (session["title"], text[n:n + CHUNK], "session", ref, idx, role, ts,
                                    session["project"] or path.parent.name))
                rows += 1
    _note_skills(db, path, session)
    _remember(db, path, ref)
    return rows, session["skip"]


def imported_dir(paths: Paths) -> Path:
    """Conversations brought in from elsewhere (`hippocampus import`), kept in the transcript format."""
    return paths.data_dir / "imported"


def own_session_files(paths: Paths) -> list[Path]:
    """Claude Code's own transcripts. The nightly read uses only these: imported conversations are never sent."""
    return sorted(paths.projects_dir.glob("*/*.jsonl")) if paths.projects_dir.is_dir() else []


def session_files(paths: Paths) -> list[Path]:
    """Every transcript: Claude Code's own, then imported conversations."""
    files = own_session_files(paths)
    extra = imported_dir(paths)
    if extra.is_dir() and not extra.is_symlink():
        files += sorted(p for p in extra.glob("*/*.jsonl") if is_plain_file(p))
    return files


def refresh_sessions(paths: Paths, db, progress=None) -> dict:
    """Index new or changed transcripts. The first run reads everything; later runs are incremental."""
    files = session_files(paths)
    exclusions = load_exclusions(paths)
    done = rows = 0
    looked_at = {src for (src,) in db.execute("SELECT src FROM chats")}
    for path in files:
        try:
            if is_excluded(path, exclusions):
                _leave_out(db, path.stem)
                if _known(db, path):
                    _want_scrub(db)
                _forget(db, str(path))
                db.commit()
                continue
            if not _changed(db, path):
                if str(path) not in looked_at:        # indexed by a version that did not look for skills
                    _note_skills(db, path, read_session(path))
                    db.commit()
                continue
            had = _known(db, path)
            added, skipped = _index_session(db, path)
            if had and skipped:                       # a chat that has just asked to be left out
                _want_scrub(db)
            rows += added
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
                _note_skills(db, path, None)
                _remember(db, path, path.stem)
                db.commit()
            except OSError:
                db.rollback()
    # a transcript that was deleted must not stay searchable, and that holds when the whole folder is gone too
    here, current = (str(paths.projects_dir), str(imported_dir(paths))), {str(p) for p in files}
    for (path,) in db.execute("SELECT path FROM files WHERE ref NOT LIKE 'memory:%'").fetchall():
        if path not in current and path.startswith(here):
            _forget(db, path)
            _want_scrub(db)
    for table in ("chats", "skill_uses"):        # an older version of Hippocampus removes a chat without knowing these
        db.execute(f"DELETE FROM {table} WHERE src NOT IN (SELECT path FROM files)")
    db.execute("INSERT OR REPLACE INTO meta VALUES ('skills_read', '1')")
    db.execute("INSERT OR REPLACE INTO meta VALUES ('sessions_refreshed', ?)", (str(time.time()),))
    db.commit()
    # from the list in the index, so a refresh that was stopped half way is finished by the next one
    _forget_nightly(paths, _left_out(db, exclusions))
    if _scrub_due(db):                       # from this refresh, or one that found the index in use
        scrub(db)
    return {"files_seen": len(files), "files_indexed": done, "rows_added": rows}


def may_read(paths: Paths, db, session_id: str) -> bool:
    """Whether a chat may be shown. The rules are the ones search follows, checked again at the moment of reading: only
    what is in the index, nothing the user left out, and a transcript that has changed or gone is looked at first, since
    it may have asked to be left out or been deleted since it was indexed."""
    if session_id.startswith("memory:"):
        return False

    def sources():
        return [Path(src) for (src,) in db.execute("SELECT DISTINCT src FROM rows WHERE ref=?", (session_id,))]

    def stale(path: Path) -> bool:
        try:
            return _changed(db, path)
        except OSError:
            return True
    found = sources()
    if not found or any(stale(path) for path in found):
        refresh_sessions(paths, db)
        found = sources()
    exclusions = load_exclusions(paths)
    return bool(found) and session_id not in _left_out(db, exclusions) and not any(is_excluded(p, exclusions) or not p.is_file() for p in found)


def last_session_refresh(db) -> float:
    row = db.execute("SELECT v FROM meta WHERE k='sessions_refreshed'").fetchone()
    return float(row[0]) if row else 0.0


def stats(db) -> dict:
    memories = db.execute("SELECT count(*) FROM notes").fetchone()[0]
    messages = db.execute("SELECT count(*) FROM fts").fetchone()[0]
    sessions = db.execute("SELECT count(DISTINCT ref) FROM rows WHERE ref NOT LIKE 'memory:%'").fetchone()[0]
    return {"memories": memories, "session_messages": messages, "sessions": sessions}
