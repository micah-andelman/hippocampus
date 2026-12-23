"""Memory files: read them, save new ones, and (with the inbox turned on) queue, approve or reject them.

Rejected proposals and replaced memories are moved to holding folders under the data dir. The one
exception is `delete`, which the user asks for in the app with two confirmations: it removes a memory for
good, along with its line in MEMORY.md and its old copies in holding.
"""
import json
import re
import shutil
from datetime import date, datetime
from pathlib import Path

from .config import Paths, private_dir

TYPES = ("user", "feedback", "project", "reference")
_LINK = re.compile(r"\[\[([^\]|#]+)")


def slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    if not slug:
        raise ValueError("name must contain letters or digits")
    return slug[:80]


MAX_FILE_BYTES = 1_000_000        # a memory is a note; anything bigger is read up to here
MAX_BODY_CHARS = 20_000           # limits on what a tool call may queue
MAX_LINE_CHARS = 400


def is_plain_file(path: Path) -> bool:
    """A real file in its folder. Links are skipped so nothing outside the memory folder is read or written."""
    return path.is_file() and not path.is_symlink()


def _plain_newlines(text: str) -> str:
    """Windows (\r\n) and old Mac (\r) line endings as plain \n, so nothing doubles them on the next save."""
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _read_text(path: Path) -> str:
    """Up to MAX_FILE_BYTES of a text file: a leading byte order mark dropped, line endings made plain."""
    with open(path, "rb") as handle:
        return _plain_newlines(handle.read(MAX_FILE_BYTES).decode("utf-8-sig", errors="replace"))


def _write_text(path: Path, text: str) -> None:
    """Write UTF-8 with \n line endings on every system (write_text would turn \n into \r\n on Windows)."""
    path.write_bytes(_plain_newlines(text).encode("utf-8"))


def _split(raw: str) -> tuple[dict, str]:
    """Frontmatter fields and body of a memory's text."""
    meta, body = {}, raw
    if raw.startswith("---"):
        end = raw.find("\n---", 3)
        if end != -1:
            for line in raw[3:end].splitlines():
                if ":" not in line:
                    continue
                key, _, value = line.strip().partition(":")
                value = value.strip()
                if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                    value = value[1:-1]
                if value:
                    meta[key.strip()] = value
            body = raw[end + 4:].lstrip("\n")
    return meta, body


def parse_memory(path: Path) -> dict:
    """Read one memory file. Frontmatter is simple `key: value` with one nested `metadata:` block."""
    raw = _read_text(path)
    meta, body = _split(raw)
    return {
        "name": meta.get("name", path.stem),
        "description": meta.get("description", ""),
        "type": meta.get("type", ""),
        "modified": meta.get("modified", ""),
        "proposed": meta.get("proposed", ""),
        "reviewed": meta.get("reviewed", ""),
        "reason": meta.get("reason", ""),
        "body": body,
        "raw": raw,
        "file": path.name,
        "path": path,
        "mtime": path.stat().st_mtime,
        "links": sorted(set(m.strip() for m in _LINK.findall(body))),
    }


def list_memories(paths: Paths) -> list[dict]:
    if not paths.memory_dir.is_dir():
        return []
    return [parse_memory(p) for p in sorted(paths.memory_dir.glob("*.md"))
            if p.name != "MEMORY.md" and is_plain_file(p)]


def find_memory(paths: Paths, name: str) -> dict | None:
    """The memory whose file is `name` (with or without .md), else the first whose `name:` field is `name`. The
    file comes first: another note's frontmatter may carry the same name, and a file name is never ambiguous."""
    wanted = name.strip().removesuffix(".md").lower()
    memories = list_memories(paths)
    return (next((m for m in memories if m["path"].stem.lower() == wanted), None)
            or next((m for m in memories if m["name"].lower() == wanted), None))


def list_inbox(paths: Paths) -> list[dict]:
    if not paths.inbox_dir.is_dir():
        return []
    items = []
    for p in sorted(paths.inbox_dir.glob("*.md")):
        if not is_plain_file(p):
            continue
        item = parse_memory(p)
        existing = find_memory(paths, item["name"])
        item["replaces"] = existing["file"] if existing else ""
        items.append(item)
    return items


def render(name: str, description: str, mem_type: str, body: str, extra: dict | None = None) -> str:
    desc = description.replace('"', "'").replace("\n", " ").strip()
    lines = ["---", f"name: {name}", f'description: "{desc}"', "metadata:", f"  type: {mem_type}"]
    for key, value in (extra or {}).items():
        if value:
            clean = str(value).replace('"', "'").replace("\n", " ").strip()
            lines.append(f'  {key}: "{clean}"')
    lines += ["---", "", body.strip(), ""]
    return "\n".join(lines)


def inbox_on(paths: Paths) -> bool:
    """Whether memories Claude saves wait for approval. Off by default: they go straight into the folder."""
    try:
        return bool(json.loads(paths.settings_file.read_text(encoding="utf-8")).get("inbox", False))
    except (OSError, ValueError, AttributeError):
        return False


def set_inbox(paths: Paths, on: bool) -> None:
    try:
        settings = json.loads(paths.settings_file.read_text(encoding="utf-8"))
        settings = settings if isinstance(settings, dict) else {}
    except (OSError, ValueError):
        settings = {}
    settings["inbox"] = bool(on)
    private_dir(paths.data_dir)
    paths.settings_file.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")


def save(paths: Paths, name: str, description: str, mem_type: str, body: str, section: str = "",
         title: str = "") -> Path:
    """Write a memory straight into the folder and MEMORY.md. A memory of the same name is replaced; the old
    version is kept in the holding folder. A new memory needs one of MEMORY.md's sections (if it has any)."""
    slug = _check(name, description, mem_type, body)
    existing = find_memory(paths, slug)
    placed = index_map(paths).get(existing["path"].name) if existing else None
    sections = index_sections(paths)
    if placed:
        section = placed["section"]
    elif sections and section.strip() not in sections:
        raise ValueError("say which section of MEMORY.md it belongs under; the sections are: " + "; ".join(sections))
    # Written directly, not through the inbox, so a proposal of the same name waiting there is left alone.
    return _install(paths, slug, description[:MAX_LINE_CHARS], mem_type, body, section.strip(),
                    title.strip() or (placed or {}).get("title") or None)


def _check(name: str, description: str, mem_type: str, body: str) -> str:
    """The slug for a memory Claude sends, once its fields pass the limits."""
    slug = slugify(name)
    if mem_type not in TYPES:
        raise ValueError(f"type must be one of {', '.join(TYPES)}")
    if not description.strip() or not body.strip():
        raise ValueError("description and body are required")
    if len(body) > MAX_BODY_CHARS:
        raise ValueError(f"body is too long ({len(body)} characters; the limit is {MAX_BODY_CHARS}). "
                         "A memory is a short note: split it or cut it down.")
    return slug


def propose(paths: Paths, name: str, description: str, mem_type: str, body: str, reason: str = "") -> Path:
    """Queue a candidate memory for the user to approve. Never touches the live memory files. A proposal of the
    same name already waiting is moved to the holding folder first."""
    slug = _check(name, description, mem_type, body)
    description, reason = description[:MAX_LINE_CHARS], reason[:MAX_LINE_CHARS]
    if paths.inbox_dir.is_symlink():
        raise ValueError("the inbox folder is a link; refusing to write through it")
    paths.inbox_dir.mkdir(parents=True, exist_ok=True)
    target = paths.inbox_dir / f"{slug}.md"
    if target.is_symlink():
        raise ValueError(f"'{target.name}' in the inbox is a link; refusing to write through it")
    text = render(slug, description, mem_type, body, {"proposed": date.today().isoformat(), "reason": reason})
    if target.exists():                      # an earlier proposal: keep it in holding
        shutil.move(str(target), str(_holding_path(paths.replaced_dir, f"{slug}.queued")))
    _write_text(target, text)
    return target


# ---------- MEMORY.md index ----------

def read_index(paths: Paths) -> str:
    """The text of MEMORY.md, up to MAX_FILE_BYTES. Empty when it is missing or is a link to somewhere else."""
    if not is_plain_file(paths.index_file):
        return ""
    return _read_text(paths.index_file)


def index_sections(paths: Paths) -> list[str]:
    return [line[3:].strip() for line in read_index(paths).splitlines() if line.startswith("## ")]


def index_map(paths: Paths) -> dict[str, dict]:
    """For every file MEMORY.md points to: which section it is under and its display title."""
    out, section = {}, ""
    for line in read_index(paths).splitlines():
        if line.startswith("## "):
            section = line[3:].strip()
            continue
        found = re.findall(r"\[([^\]]+)\]\(([^)]+\.md)\)", line)
        group = ""
        if len(found) > 1:                 # "- Robot (club): [a](a.md) · [b](b.md)" -> titles "Robot: a", "Robot: b"
            group = re.split(r"[(:\[]", line.lstrip("- "), maxsplit=1)[0].strip()
        for title, file_name in found:
            title = title.strip()
            out.setdefault(file_name, {"section": section, "title": f"{group}: {title}" if group else title})
    return out


def indexed_files(paths: Paths) -> set[str]:
    return set(re.findall(r"\]\(([^)]+\.md)\)", read_index(paths)))


def add_index_line(paths: Paths, section: str, title: str, file_name: str, hook: str) -> None:
    """Add (or replace) the one-line pointer for a memory under a `## section` of MEMORY.md."""
    hook = " ".join(hook.split())
    # One line each: a newline in a section or title must not be able to add lines of its own to MEMORY.md.
    section = " ".join(section.split()).lstrip("#").strip()
    title = " ".join(re.sub(r"[\[\]]", "", title).split()).lstrip("#").strip() or file_name.removesuffix(".md")
    new_line = f"- [{title}]({file_name}) — {hook}"
    if paths.index_file.is_symlink():
        raise ValueError("MEMORY.md is a link to another file; refusing to write through it")
    if paths.index_file.exists() and paths.index_file.stat().st_size > MAX_FILE_BYTES:
        raise ValueError("MEMORY.md is too large to edit safely; shorten it first")
    lines = read_index(paths).splitlines()

    for i, line in enumerate(lines):          # already indexed: refresh the hook in place
        if line.startswith("- [") and f"]({file_name})" in line and line.count("](") == 1:
            lines[i] = new_line
            break
    else:
        if f"]({file_name})" in "\n".join(lines):   # indexed inside a grouped line: leave it alone
            return
        header = next((i for i, l in enumerate(lines) if l.strip() == f"## {section}"), None) if section else None
        if not section:                      # a flat index with no sections: add to the end
            lines.append(new_line)
        elif header is None:
            if lines and lines[-1].strip():
                lines.append("")
            lines += [f"## {section}", new_line]
        else:
            insert_at = header + 1
            for j in range(header + 1, len(lines)):
                if lines[j].startswith("## "):
                    break
                if lines[j].startswith("- "):
                    insert_at = j + 1
            lines.insert(insert_at, new_line)
    _write_text(paths.index_file, "\n".join(lines) + "\n")


def list_in_index(paths: Paths, name: str, section: str = "") -> Path:
    """Give a memory that is in the folder but not in MEMORY.md its line there, so Claude loads it. The file is
    not changed. The line's hook is the description, or the first line of the text when there is none (as
    `create` does). Like `save`, it needs one of MEMORY.md's sections when there are any."""
    mem = find_memory(paths, name)
    if mem is None:
        raise FileNotFoundError(f"no memory called '{name}'")
    if mem["file"] in indexed_files(paths):
        return mem["path"]
    sections = index_sections(paths)
    if sections and section.strip() not in sections:
        raise ValueError("say which section of MEMORY.md it belongs under; the sections are: " + "; ".join(sections))
    hook = mem["description"] or next((line.strip(" #\t") for line in mem["body"].splitlines() if line.strip(" #\t")), "")
    if not hook:
        raise ValueError("this memory is empty; open it and write something before listing it")
    add_index_line(paths, section.strip() if sections else "", _title_from(mem["name"].replace("_", " ")),
                   mem["file"], hook[:200])
    return mem["path"]


def unlist_missing(paths: Paths, file_name: str) -> None:
    """Take a file that is no longer there out of MEMORY.md. MEMORY.md as it was is kept in holding."""
    if file_name not in indexed_files(paths):
        raise FileNotFoundError(f"MEMORY.md does not list '{file_name}'")
    if (paths.memory_dir / file_name).exists():
        raise ValueError(f"'{file_name}' is in the folder, so its line in MEMORY.md is right")
    if not is_plain_file(paths.index_file):
        raise ValueError("MEMORY.md is a link to another file; refusing to write through it")
    shutil.copy2(str(paths.index_file), str(_holding_path(paths.replaced_dir, "MEMORY")))
    remove_index_line(paths, file_name)


def _title_from(name: str) -> str:
    return name.replace("-", " ").strip().capitalize()


def _holding_path(folder: Path, stem: str) -> Path:
    """A new file name in a holding folder. Never one that exists, so an older copy is never written over,
    however quickly two versions arrive."""
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    candidate, n = folder / f"{stem}.{stamp}.md", 1
    while candidate.exists() or candidate.is_symlink():
        candidate, n = folder / f"{stem}.{stamp}-{n}.md", n + 1
    return candidate


def _queued(paths: Paths, name: str) -> tuple[Path, bool]:
    """The queued file for `name`: its exact file name in the inbox ("My Note.md", as the app sends it), else the
    file its name slugifies to. The flag says whether it was found by its file name."""
    if name.endswith(".md") and name == Path(name).name and name not in (".md", "..md"):
        exact = paths.inbox_dir / name
        if exact.exists() or exact.is_symlink():
            return exact, True
    return paths.inbox_dir / f"{slugify(name)}.md", False


def approve(paths: Paths, name: str, section: str, text: str | None = None, title: str | None = None) -> Path:
    """Move a queued proposal into the live memory folder and index it."""
    source, by_file = _queued(paths, name)
    slug = source.stem
    if not is_plain_file(source):
        raise FileNotFoundError(f"nothing queued under '{slug}'")
    if text is not None and text.strip():
        if len(text) > MAX_BODY_CHARS + 2000:
            raise ValueError("the memory text is too long")
        meta, body = _split(_plain_newlines(text.removeprefix("\ufeff")))
        if not meta.get("description") or not body.strip():   # checked before the queued file is touched
            raise ValueError("the memory needs a description line and some text before it can be approved")
        _write_text(source, text.removeprefix("\ufeff"))
    item = parse_memory(source)
    if not item["description"] or not item["body"].strip():
        raise ValueError("the memory needs a description line and some text before it can be approved")
    if by_file:                                    # it goes live under its name, the one the Inbox showed it replacing
        slug = slugify(item["name"])
    if not title:                                  # replacing a memory: keep the title MEMORY.md already gives it
        existing = find_memory(paths, slug)
        title = (index_map(paths).get(existing["path"].name) or {}).get("title") if existing else None
    return _install(paths, slug, item["description"], item["type"] or "project", item["body"], section,
                    title, source=source, name=item["name"])


def _install(paths: Paths, slug: str, description: str, mem_type: str, body: str, section: str,
             title: str | None, source: Path | None = None, name: str | None = None) -> Path:
    """Make a memory live and index it. A memory it replaces is kept in holding; a `source` proposal is moved
    into place (so it becomes the memory) rather than left behind or deleted."""
    existing = find_memory(paths, slug)
    target = existing["path"] if existing else paths.memory_dir / f"{slug}.md"
    if target.exists() or target.is_symlink():          # keep the old version in holding
        shutil.move(str(target), str(_holding_path(paths.replaced_dir, target.stem)))
    paths.memory_dir.mkdir(parents=True, exist_ok=True)
    clean = render(name or slug, description, mem_type, body)
    if source is not None:
        shutil.move(str(source), str(target))    # the proposal becomes the memory...
    _write_text(target, clean)                    # ...minus its queue-only fields
    add_index_line(paths, section, title or _title_from(slug), target.name, description)
    return target


def create(paths: Paths, title: str, description: str, mem_type: str, body: str, section: str = "") -> Path:
    """A memory the user writes themselves in the app: live at once, and never over an existing one."""
    title = re.sub(r"[\[\]\n\r]", "", title).strip()[:120]
    if not title:
        raise ValueError("give the memory a title")
    try:
        slug = slugify(title)
    except ValueError:                       # "日本語", "!!!": nothing in it can go in a file name
        raise ValueError("the title needs at least one letter from a to z or a digit, because the memory's "
                         "file is named after it") from None
    if find_memory(paths, slug) or (paths.memory_dir / f"{slug}.md").exists():
        raise ValueError(f"there is already a memory called '{slug}'. Open it and press Edit, or pick another title")
    if (paths.inbox_dir / f"{slug}.md").exists():
        raise ValueError(f"a suggestion called '{slug}' is waiting in the inbox. Approve it there, or pick another title")
    description = description.replace("\r", "").replace("\n", " ").strip() or body.strip().split("\n")[0][:200]
    return save(paths, slug, description, mem_type, body.replace("\r\n", "\n"), section, title)


def _set_description(raw: str, description: str) -> str:
    """Change only the description line of a memory's frontmatter; every other line stays as the user wrote it."""
    line = f'description: "{description}"'
    if raw.startswith("---"):
        end = raw.find("\n---", 3)
        if end != -1:
            head = raw[3:end].split("\n")
            for i, old in enumerate(head):
                if re.match(r"description\s*:", old):
                    head[i] = line
                    break
            else:
                at = next((i + 1 for i, old in enumerate(head) if re.match(r"name\s*:", old)), 1)
                head.insert(at, line)
            return "---" + "\n".join(head) + raw[end:]
    return f"---\n{line}\n---\n\n{raw}"


def edit(paths: Paths, name: str, description: str | None, body: str, title: str | None = None,
         mtime: float | None = None) -> Path:
    """Change a live memory in place: its description, its body and (when MEMORY.md has a plain line for it) its
    title. The rest of the frontmatter is kept. The old version goes to the holding folder first. With `mtime`,
    refuse if the file changed on disk since the page read it, so an edit made elsewhere is not overwritten.

    A `description` of None changes the text only: the frontmatter stays exactly as it is, with or without a
    description (like `mark_reviewed`, a change to one part of a note leaves the rest alone). A description
    that is given must not be empty."""
    mem = find_memory(paths, name)
    if mem is None:
        raise FileNotFoundError(f"no memory called '{name}'")
    target = mem["path"]
    if not is_plain_file(target):
        raise ValueError(f"'{target.name}' is a link; refusing to write through it")
    if mtime is not None and abs(target.stat().st_mtime - float(mtime)) > 0.001:
        raise ValueError("this memory changed on disk since you opened it, so nothing was saved. Copy your text, then open the memory again to see the new version")
    text_only = description is None
    if not text_only:
        description = str(description).replace('"', "'").replace("\r", "").replace("\n", " ").strip()[:MAX_LINE_CHARS]
    body = body.replace("\r\n", "\n").strip()
    if not body:
        raise ValueError("a memory needs some text")
    if not text_only and not description:
        raise ValueError("a memory needs a description and some text")
    if len(body) > MAX_BODY_CHARS:
        raise ValueError(f"the text is too long ({len(body)} characters; the limit is {MAX_BODY_CHARS})")

    raw = mem["raw"]
    end = raw.find("\n---", 3) if raw.startswith("---") else -1
    head = raw[:end + 4] if end != -1 else ""
    if text_only:
        text = (head + "\n\n" if head else "") + body + "\n"
    else:
        text = _set_description(head, description) + "\n\n" + body + "\n" if head else _set_description(body + "\n", description)

    shutil.copy2(str(target), str(_holding_path(paths.replaced_dir, target.stem)))
    _write_text(target, text)
    if title is not None and title.strip():
        rename_index_title(paths, target.name, title)
    return target


def rename_index_title(paths: Paths, file_name: str, title: str) -> bool:
    """Change a memory's title in MEMORY.md, when it has a line of its own there. Grouped lines are left alone."""
    title = re.sub(r"[\[\]\n\r]", "", title).strip()[:120]
    if not title or not is_plain_file(paths.index_file):
        return False
    lines = read_index(paths).splitlines()
    for i, line in enumerate(lines):
        if line.count("](") == 1 and f"]({file_name})" in line:
            new = re.sub(r"\[[^\]]*\]\(" + re.escape(file_name) + r"\)", lambda _: f"[{title}]({file_name})", line, count=1)
            if new != line:
                lines[i] = new
                _write_text(paths.index_file, "\n".join(lines) + "\n")
            return True
    return False


def reject(paths: Paths, name: str) -> Path:
    """Move a queued proposal to the rejected holding folder."""
    source, _ = _queued(paths, name)
    if not source.exists() and not source.is_symlink():
        raise FileNotFoundError(f"nothing queued under '{source.stem}'")
    target = _holding_path(paths.rejected_dir, source.stem)
    shutil.move(str(source), str(target))
    return target


# ---------- still true, and earlier versions ----------

def mark_reviewed(paths: Paths, name: str, today: date | None = None) -> Path:
    """Record that the user looked at a memory today and it is still true (`reviewed:` in its frontmatter), so
    the health check stops calling it stale. Nothing else in the file changes."""
    mem = find_memory(paths, name)
    if mem is None:
        raise FileNotFoundError(f"no memory called '{name}'")
    target = mem["path"]
    if not is_plain_file(target):
        raise ValueError(f"'{target.name}' is a link; refusing to write through it")
    line = f'  reviewed: "{(today or date.today()).isoformat()}"'
    raw = mem["raw"]
    end = raw.find("\n---", 3) if raw.startswith("---") else -1
    if end == -1:
        text = f"---\nname: {target.stem}\nmetadata:\n{line}\n---\n\n{raw.lstrip()}"
    else:
        head = raw[3:end].split("\n")
        for i, old in enumerate(head):
            if re.match(r"\s*reviewed\s*:", old):
                head[i] = line
                break
        else:
            at = next((i + 1 for i, old in enumerate(head) if re.match(r"\s+type\s*:", old)), None)
            if at is None:
                at = next((i + 1 for i, old in enumerate(head) if re.match(r"metadata\s*:", old)), None)
            if at is None:
                head += ["metadata:", line]
            else:
                head.insert(at, line)
        text = "---" + "\n".join(head) + raw[end:]
    _write_text(target, text)
    return target


def history(paths: Paths, name: str) -> list[dict]:
    """Earlier versions of a memory kept in the holding folder, newest first: [{id, when, description, body}]."""
    mem = find_memory(paths, name)
    if mem is None:
        raise FileNotFoundError(f"no memory called '{name}'")
    pattern = re.compile(rf"{re.escape(mem['path'].stem)}\.(\d{{8}})-(\d{{6}})-\d{{6}}(?:-\d+)?\.md", re.IGNORECASE)
    out = []
    folder = paths.replaced_dir
    if folder.is_dir() and not folder.is_symlink():
        for p in folder.iterdir():
            m = pattern.fullmatch(p.name)
            if not m or not is_plain_file(p):
                continue
            old = parse_memory(p)
            if old["raw"] == mem["raw"]:
                continue
            d, t = m.group(1), m.group(2)
            out.append({"id": p.name, "when": f"{d[:4]}-{d[4:6]}-{d[6:]} {t[:2]}:{t[2:4]}",
                        "description": old["description"], "body": old["body"]})
    return sorted(out, key=lambda v: v["id"], reverse=True)


def first_seen(paths: Paths, memories: list[dict]) -> dict[str, str]:
    """The earliest day each memory's file can show it existed, as {file: "2026-01-31"}: when the file was made (where
    the system keeps that), when it was last changed, or the oldest earlier version kept in holding."""
    kept = {}
    folder = paths.replaced_dir
    if folder.is_dir() and not folder.is_symlink():
        for p in folder.iterdir():
            m = re.fullmatch(r"(.+)\.(\d{4})(\d\d)(\d\d)-\d{6}-\d{6}(?:-\d+)?\.md", p.name)
            if m:
                stem, day = m.group(1).lower(), "-".join(m.group(2, 3, 4))
                kept[stem] = min(day, kept.get(stem, day))
    out = {}
    for mem in memories:
        made = getattr(mem["path"].stat(), "st_birthtime", mem["mtime"])
        day = datetime.fromtimestamp(min(made, mem["mtime"])).date().isoformat()
        out[mem["file"]] = min(day, kept.get(mem["path"].stem.lower(), day))
    return out


def restore(paths: Paths, name: str, version: str) -> Path:
    """Put an earlier version back. The version it replaces is kept in holding, so this can be undone too."""
    mem = find_memory(paths, name)
    if mem is None:
        raise FileNotFoundError(f"no memory called '{name}'")
    if not any(v["id"] == version for v in history(paths, name)):
        raise ValueError("that earlier version was not found")
    target = mem["path"]
    if not is_plain_file(target):
        raise ValueError(f"'{target.name}' is a link; refusing to write through it")
    text = _read_text(paths.replaced_dir / version)
    shutil.copy2(str(target), str(_holding_path(paths.replaced_dir, target.stem)))
    _write_text(target, text)
    placed = index_map(paths).get(target.name)
    description = _split(text)[0].get("description", "")
    if placed and description:
        add_index_line(paths, placed["section"], placed["title"], target.name, description)
    return target


# ---------- merging two notes into one ----------

def _relink(text: str, old: set[str], new: str | None) -> str:
    """Point every [[old]] link (also [[old|words]] and [[old#part]]) at `new`; with `new` None, keep only the words."""
    def swap(m: re.Match) -> str:
        if m.group(1).strip().lower() not in old:
            return m.group(0)
        if new is None:
            return (m.group(3) or "").strip() or m.group(1).strip()
        return f"[[{new}{m.group(2) or ''}{'|' + m.group(3) if m.group(3) is not None else ''}]]"
    return re.sub(r"\[\[([^\]|#]+)(#[^\]|]*)?(?:\|([^\]]*))?\]\]", swap, text)


def merge(paths: Paths, keep: str, drop: str, body: str, description: str,
          keep_mtime: float | None = None, drop_mtime: float | None = None) -> dict:
    """Make two notes one. `keep` gets the merged text and description (its old version goes to holding, so
    History can undo it). `drop` is moved to holding, not deleted, and its MEMORY.md line goes. Links to `drop`
    in other notes are pointed at `keep`. With the mtimes, refuse if either note changed since the page read it."""
    a, b = find_memory(paths, keep), find_memory(paths, drop)
    if a is None or b is None:
        raise FileNotFoundError(f"no memory called '{keep if a is None else drop}'")
    if a["path"] == b["path"]:
        raise ValueError("pick two different memories to merge")
    for mem, mtime in ((a, keep_mtime), (b, drop_mtime)):
        if not is_plain_file(mem["path"]):
            raise ValueError(f"'{mem['file']}' is a link; refusing to write through it")
        if mtime is not None and abs(mem["path"].stat().st_mtime - float(mtime)) > 0.001:
            raise ValueError(f"{mem['file']} changed on disk since you opened it, so nothing was merged. Copy your text, then open the page again and merge")
    old_names = {b["name"].lower(), b["path"].stem.lower()}
    body = _relink(body.replace("\r\n", "\n"), old_names, None)       # a link from the note to itself is just words
    target = edit(paths, a["file"], description, body)
    placed = index_map(paths).get(a["file"])
    if placed and description.strip():                                # its MEMORY.md hook follows the new description
        add_index_line(paths, placed["section"], placed["title"], a["file"], description.strip())
    held = _holding_path(paths.replaced_dir, b["path"].stem)
    shutil.move(str(b["path"]), str(held))
    unindexed = remove_index_line(paths, b["file"])
    keep_name = find_memory(paths, a["file"])["name"]
    relinked = 0
    for mem in list_memories(paths):
        if mem["path"] == target:
            continue
        new = _relink(mem["raw"], old_names, keep_name)
        if new != mem["raw"] and is_plain_file(mem["path"]):
            shutil.copy2(str(mem["path"]), str(_holding_path(paths.replaced_dir, mem["path"].stem)))
            _write_text(mem["path"], new)
            relinked += 1
    return {"file": target.name, "dropped": b["file"], "held_at": str(held), "unindexed": unindexed, "relinked": relinked}


# ---------- deleting for good ----------

_STAMP = r"\d{8}-\d{6}-\d{6}(?:-\d+)?"


def held_copies(paths: Paths, stem: str) -> list[Path]:
    """Old versions of a memory kept in the holding folders: replaced versions, earlier proposals and rejected
    ones of the same name. Matched by the exact names `_holding_path` gives them, so nothing else is caught."""
    pattern = re.compile(rf"{re.escape(stem)}(?:\.queued)?\.{_STAMP}\.md", re.IGNORECASE)
    found = []
    for folder in (paths.replaced_dir, paths.rejected_dir):
        if folder.is_dir() and not folder.is_symlink():
            found += [p for p in sorted(folder.iterdir()) if pattern.fullmatch(p.name) and is_plain_file(p)]
    return found


def delete_plan(paths: Paths, name: str) -> dict:
    """What `delete` would remove, so the page can show it before anything happens."""
    mem = find_memory(paths, name)
    if mem is None:
        raise FileNotFoundError(f"no memory called '{name}'")
    if not is_plain_file(mem["path"]):
        raise ValueError(f"'{mem['file']}' is a link; refusing to delete through it")
    return {"name": mem["name"], "file": mem["file"], "mtime": mem["mtime"],
            "indexed": mem["file"] in indexed_files(paths),
            "copies": len(held_copies(paths, mem["path"].stem))}


def remove_index_line(paths: Paths, file_name: str) -> bool:
    """Take a memory out of MEMORY.md. A line of its own goes; inside a grouped line only its link goes."""
    if not is_plain_file(paths.index_file):
        return False
    link = re.compile(r"\[[^\]]*\]\(" + re.escape(file_name) + r"\)")
    lines, changed = read_index(paths).splitlines(), False
    for i, line in enumerate(lines):
        if not link.search(line):
            continue
        changed = True
        if line.count("](") == 1:
            lines[i] = None
            continue
        rest = link.sub("", line, count=1)
        rest = re.sub(r"\s*·\s*·\s*", " · ", rest)              # the separator either side of it
        rest = re.sub(r"(:\s*)·\s*", r"\1", rest)
        lines[i] = re.sub(r"\s*·\s*$", "", rest).rstrip()
    if changed:
        _write_text(paths.index_file, "\n".join(l for l in lines if l is not None) + "\n")
    return changed


def delete(paths: Paths, name: str, mtime: float | None = None) -> dict:
    """Remove a memory for good: its file, its line in MEMORY.md and its old copies in holding. Nothing is kept.
    With `mtime`, refuse if the file changed since the user confirmed, so they never delete a version they did
    not see. A suggestion of the same name waiting in the inbox is left alone."""
    plan = delete_plan(paths, name)
    target = paths.memory_dir / plan["file"]
    if mtime is not None and abs(target.stat().st_mtime - float(mtime)) > 0.001:
        raise ValueError("this memory changed on disk since you opened it; reload and look again before deleting")
    copies = held_copies(paths, target.stem)
    target.unlink()
    unindexed = remove_index_line(paths, plan["file"])
    for copy in copies:
        copy.unlink()
    return {"file": plan["file"], "unindexed": unindexed, "copies": len(copies)}
