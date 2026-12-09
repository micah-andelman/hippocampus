"""Where things live, and how the memory folder is found.

Claude Code keeps auto-memory in one folder per project:
    ~/.claude/projects/<project path with every non-alphanumeric character turned into "-">/memory/
unless the `autoMemoryDirectory` setting points every session at one shared folder.

The memory folder is chosen in this order:
    1. an explicit path (command line)
    2. the HIPPOCAMPUS_MEMORY_DIR environment variable
    3. `autoMemoryDirectory` in ~/.claude/settings.json
    4. the memory folder of the project in the current directory (used by the MCP server)
    5. the most recently changed memory folder on this machine
"""
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Paths:
    memory_dir: Path    # the memory folder being viewed and searched
    projects_dir: Path  # Claude Code session transcripts: <projects_dir>/<project>/<session>.jsonl
    data_dir: Path      # search index + holding folders

    @property
    def index_file(self) -> Path:
        return self.memory_dir / "MEMORY.md"

    @property
    def inbox_dir(self) -> Path:
        return self.memory_dir / "_inbox"

    @property
    def db_file(self) -> Path:
        return self.data_dir / "index.db"

    @property
    def rejected_dir(self) -> Path:
        return self.data_dir / "rejected"

    @property
    def replaced_dir(self) -> Path:
        return self.data_dir / "replaced"


def claude_dir() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")


def encode_project(path: Path | str) -> str:
    """The folder name Claude Code uses for a project path."""
    return re.sub(r"[^A-Za-z0-9]", "-", str(path))


def setting_memory_dir() -> Path | None:
    try:
        settings = json.loads((claude_dir() / "settings.json").read_text(encoding="utf-8"))
        value = settings.get("autoMemoryDirectory")
        return Path(value).expanduser() if value else None
    except (OSError, ValueError, AttributeError):
        return None


def _has_memories(folder: Path) -> bool:
    try:
        return folder.is_dir() and any(folder.glob("*.md"))
    except OSError:
        return False


def _latest_change(folder: Path) -> float:
    try:
        return max((p.stat().st_mtime for p in folder.glob("*.md")), default=0.0)
    except OSError:
        return 0.0


def discover_memory_dirs(projects_dir: Path | None = None) -> list[Path]:
    """Every memory folder on this machine that holds at least one file, most recently changed first."""
    projects_dir = projects_dir or claude_dir() / "projects"
    found = []
    shared = setting_memory_dir()
    if shared and _has_memories(shared):
        found.append(shared)
    if projects_dir.is_dir():
        folders = [p / "memory" for p in projects_dir.iterdir() if _has_memories(p / "memory")]
        found += sorted(folders, key=_latest_change, reverse=True)
    unique, seen = [], set()
    for folder in found:
        key = str(folder.resolve()).lower()
        if key not in seen:
            seen.add(key)
            unique.append(folder)
    return unique


def load_paths(memory_dir: Path | str | None = None, cwd: Path | None = None) -> Paths:
    projects_dir = Path(os.environ.get("HIPPOCAMPUS_PROJECTS_DIR") or claude_dir() / "projects")
    data_dir = Path(os.environ.get("HIPPOCAMPUS_DATA_DIR") or Path.home() / ".hippocampus")
    chosen = memory_dir or os.environ.get("HIPPOCAMPUS_MEMORY_DIR") or setting_memory_dir()
    if not chosen and cwd is not None:
        chosen = projects_dir / encode_project(cwd) / "memory"   # Claude Code creates it on first save
    if not chosen:
        found = discover_memory_dirs(projects_dir)
        chosen = found[0] if found else projects_dir / encode_project(Path.cwd()) / "memory"
    return Paths(memory_dir=Path(chosen).expanduser(), projects_dir=projects_dir, data_dir=data_dir)
