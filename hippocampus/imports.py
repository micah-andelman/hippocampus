"""Bring conversations from claude.ai (which Claude Duet shares) into the search index.

claude.ai can export your data (Settings, Privacy, Export data): a zip with a `conversations.json` in it.
`hippocampus import <that zip>` rewrites each conversation as a transcript in the data folder, in the same
shape as Claude Code's own, so search sees it. Nothing is uploaded: the conversations stay on this
computer, the nightly read leaves them alone, and only the conversations file is read from the export.

Importing a newer export again updates what changed and adds what is new.
"""
import io
import json
import re
import zipfile
from pathlib import Path

from . import index
from .config import Paths

SOURCE = "claude-ai"
LABEL = "claude.ai"                  # shown as the project of every imported conversation
MAX_EXPORT_BYTES = 200_000_000       # unpacked; a small zip can hold a file that would fill the memory


class ImportError_(ValueError):
    pass


def _conversations(source: Path) -> list:
    """The list of conversations in an export: a zip, the folder it unpacks to, or conversations.json itself."""
    if source.is_dir():
        source = source / "conversations.json"
    if not source.is_file():
        raise ImportError_(f"{source} was not found. Give the export zip, or the conversations.json inside it.")
    if source.stat().st_size > MAX_EXPORT_BYTES:
        raise ImportError_("that export is too large to read")
    if zipfile.is_zipfile(source):
        with zipfile.ZipFile(source) as archive:
            names = [n for n in archive.namelist() if n.rsplit("/", 1)[-1] == "conversations.json"]
            if not names:
                raise ImportError_("that zip has no conversations.json in it; is it a claude.ai export?")
            if archive.getinfo(names[0]).file_size > MAX_EXPORT_BYTES:
                raise ImportError_("that export is too large to read")
            raw = io.TextIOWrapper(archive.open(names[0]), encoding="utf-8", errors="replace").read()
    else:
        raw = source.read_text(encoding="utf-8", errors="replace")
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise ImportError_(f"conversations.json could not be read: {exc}") from exc
    if isinstance(data, dict):                         # tolerate {"conversations": [...]}
        data = data.get("conversations")
    if not isinstance(data, list):
        raise ImportError_("conversations.json is not a list of conversations")
    return data


def _text(message: dict) -> str:
    """What was said in one exported message: its text blocks, else its plain text field."""
    parts = []
    content = message.get("content")
    if isinstance(content, list):
        parts = [b["text"] for b in content
                 if isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("text"), str)]
    text = "\n".join(p for p in parts if p.strip())
    if not text and isinstance(message.get("text"), str):
        text = message["text"]
    return text.strip()


def _records(conversation: dict) -> list[dict]:
    """One conversation as transcript records (the shape index.read_session reads)."""
    records = []
    title = conversation.get("name")
    if isinstance(title, str) and title.strip():
        records.append({"type": "ai-title", "aiTitle": title.strip()[:200]})
    messages = conversation.get("chat_messages")
    for message in messages if isinstance(messages, list) else []:
        if not isinstance(message, dict):
            continue
        role = {"human": "user", "user": "user", "assistant": "assistant"}.get(message.get("sender"))
        text = _text(message)
        if not role or not text:
            continue
        stamp = message.get("created_at") if isinstance(message.get("created_at"), str) else ""
        records.append({"type": role, "timestamp": stamp, "cwd": LABEL,
                        "message": {"content": [{"type": "text", "text": text}]}})
    return records


def run(paths: Paths, source: Path | str) -> dict:
    """Import an export. Returns {found, added, updated, unchanged, empty}."""
    folder = index.imported_dir(paths) / SOURCE
    if folder.is_symlink():
        raise ImportError_("the import folder is a link; refusing to write through it")
    result = {"found": 0, "added": 0, "updated": 0, "unchanged": 0, "empty": 0}
    for conversation in _conversations(Path(source).expanduser()):
        if not isinstance(conversation, dict):
            continue
        result["found"] += 1
        uuid = re.sub(r"[^A-Za-z0-9-]", "", str(conversation.get("uuid", "")))[:64]
        records = _records(conversation)
        if not uuid or not any(r["type"] in ("user", "assistant") for r in records):
            result["empty"] += 1
            continue
        text = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records)
        target = folder / f"chat-{uuid}.jsonl"
        if target.is_symlink():
            continue
        if target.exists():
            if target.read_text(encoding="utf-8", errors="replace") == text:
                result["unchanged"] += 1
                continue
            result["updated"] += 1
        else:
            result["added"] += 1
        folder.mkdir(parents=True, exist_ok=True)
        target.write_bytes(text.encode("utf-8"))
    return result


def count(paths: Paths) -> int:
    folder = index.imported_dir(paths) / SOURCE
    return sum(1 for _ in folder.glob("*.jsonl")) if folder.is_dir() else 0
