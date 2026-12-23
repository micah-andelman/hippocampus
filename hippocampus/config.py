"""Where things live, and how the memory folder is found.

Claude Code keeps auto-memory in one folder per project:
    ~/.claude/projects/<project path with every non-alphanumeric character turned into "-">/memory/
unless the `autoMemoryDirectory` setting points every session at one shared folder.

The memory folder is chosen in this order:
    1. an explicit path (command line)
    2. the HIPPOCAMPUS_MEMORY_DIR environment variable
    3. `autoMemoryDirectory` in ~/.claude/settings.json
    4. `memory_dir` in Hippocampus's own settings (~/.hippocampus/settings.json). Setup writes it for
       people without Claude Code (the Claude desktop app, ChatGPT), so their notes live in a plain
       folder, ~/Hippocampus/memory, instead of one named after wherever the app started the server.
    5. the memory folder of the project in the current directory (used by the MCP server).
       Claude Code keys this by the git repository, so every folder inside a repository shares one.
       A project with no memories yet gets its own empty folder, never another project's.
    6. the most recently changed memory folder on this machine (the app and the command line)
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
    def exclude_file(self) -> Path:
        return self.data_dir / "exclude.json"

    @property
    def settings_file(self) -> Path:
        return self.data_dir / "settings.json"

    @property
    def project(self) -> str:
        """The project this memory folder belongs to (its folder name under projects_dir); "" for any other folder."""
        folder, projects = Path(os.path.abspath(self.memory_dir)), Path(os.path.abspath(self.projects_dir))
        return folder.parent.name if folder.name == "memory" and folder.parent.parent == projects else ""

    # Old versions are kept apart by project: two projects can each have a note of the same name.
    @property
    def rejected_dir(self) -> Path:
        return self.data_dir / "rejected" / self.project

    @property
    def replaced_dir(self) -> Path:
        return self.data_dir / "replaced" / self.project


def claude_dir() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")


def encode_project(path: Path | str) -> str:
    """The folder name Claude Code uses for a project path."""
    return re.sub(r"[^A-Za-z0-9]", "-", str(path))


def _worktree_owner(folder: Path, marker: Path) -> Path | None:
    """For a `.git` FILE: the main repository if this really is one of its worktrees, else None.

    The file's word is not taken for it: the repository must list this folder back. Otherwise a stray
    `.git` file in a parent folder could point a session at some other project's memories.
    """
    text = marker.read_text(encoding="utf-8", errors="replace")[:4000].strip()
    if not text.startswith("gitdir:"):
        return None
    target = Path(text[len("gitdir:"):].strip())
    if not target.is_absolute():
        target = folder / target
    target = target.resolve()
    if target.parent.name != "worktrees" or target.parent.parent.name != ".git" or not target.is_dir():
        return None
    back = (target / "gitdir").read_text(encoding="utf-8", errors="replace").strip()
    if Path(back).resolve() != marker.resolve():
        return None
    return target.parent.parent.parent


def project_root(cwd: Path | str) -> Path:
    """The folder Claude Code treats as the project: the git repository holding `cwd`, else `cwd` itself."""
    cwd = Path(cwd)
    for folder in (cwd, *cwd.parents):
        marker = folder / ".git"
        try:
            if marker.is_symlink():
                return cwd
            if marker.is_dir():
                return folder
            if marker.is_file():                      # a worktree shares the main repository's memory
                return _worktree_owner(folder, marker) or folder
        except OSError:
            return cwd
    return cwd


def project_memory_dir(projects_dir: Path, cwd: Path | str) -> Path:
    """The memory folder for the project at `cwd`: one per repository. It may not exist yet."""
    return projects_dir / encode_project(project_root(cwd)) / "memory"


def session_memory_dir(projects_dir: Path, transcript: Path, cwd: str) -> Path:
    """The memory folder of the project a session ran in. `cwd` is what the transcript says; it counts only when it
    fits the folder Claude Code filed the transcript under."""
    if cwd and encode_project(cwd).lower() == transcript.parent.name.lower():
        return project_memory_dir(projects_dir, cwd)
    return transcript.parent / "memory"


def setting_memory_dir() -> Path | None:
    try:
        settings = json.loads((claude_dir() / "settings.json").read_text(encoding="utf-8"))
        value = settings.get("autoMemoryDirectory")
        return Path(value).expanduser() if value else None
    except (OSError, ValueError, AttributeError):
        return None


def data_dir() -> Path:
    return Path(os.environ.get("HIPPOCAMPUS_DATA_DIR") or Path.home() / ".hippocampus")


def private_dir(folder: Path) -> Path:
    """Make a folder only its owner can open (macOS, Linux), also when an earlier version made it readable by all."""
    folder.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        folder.chmod(0o700)
    return folder


def standalone_memory_dir() -> Path:
    """Where setup puts the memory folder when Claude Code is not installed."""
    return Path.home() / "Hippocampus" / "memory"


def own_memory_dir(data: Path | None = None) -> Path | None:
    """The memory folder chosen in Hippocampus's own settings, if any."""
    try:
        settings = json.loads(((data or data_dir()) / "settings.json").read_text(encoding="utf-8"))
        value = settings.get("memory_dir")
        return Path(value).expanduser() if isinstance(value, str) and value else None
    except (OSError, ValueError, AttributeError):
        return None


def set_own_memory_dir(folder: Path, data: Path | None = None) -> None:
    """Remember `folder` as the memory folder, keeping every other setting."""
    file = (data or data_dir()) / "settings.json"
    try:
        settings = json.loads(file.read_text(encoding="utf-8"))
        if not isinstance(settings, dict):
            settings = {}
    except (OSError, ValueError):
        settings = {}
    settings["memory_dir"] = str(folder)
    private_dir(file.parent)
    file.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")


def shared_memory_dir(given: Path | str | None = None, data: Path | None = None) -> Path | None:
    """The one memory folder in use for every project, when the user has chosen one; None when each project has its own."""
    chosen = given or os.environ.get("HIPPOCAMPUS_MEMORY_DIR") or setting_memory_dir() or own_memory_dir(data)
    return Path(chosen).expanduser() if chosen else None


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
    for shared in (setting_memory_dir(), own_memory_dir()):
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
    data = data_dir()
    chosen = shared_memory_dir(memory_dir, data)
    if not chosen and cwd is not None:
        chosen = project_memory_dir(projects_dir, cwd)   # Claude Code creates it on first save
    if not chosen:
        found = discover_memory_dirs(projects_dir)
        chosen = found[0] if found else projects_dir / encode_project(Path.cwd()) / "memory"
    return Paths(memory_dir=Path(chosen).expanduser(), projects_dir=projects_dir, data_dir=data)
