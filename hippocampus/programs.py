"""Find and start other programs without trusting the folder Hippocampus was started in.

Claude Code starts the tools inside whatever project is open. Windows looks for a program in the current folder before
anywhere else, so a file there called claude.bat or chrome.exe would run in place of the real one.
"""
import os
import sys
from pathlib import Path

from .config import data_dir


def no_current_folder() -> None:
    """Tell Windows, for this process and what it starts, not to look for programs in the current folder."""
    os.environ["NoDefaultCurrentDirectoryInExePath"] = "1"


def safe_dir() -> str:
    """A folder to start other programs in: the data folder, or the home folder. Never the open project."""
    data = Path(os.path.abspath(data_dir()))
    return str(data if data.is_dir() else Path.home())


def _inside(path: Path, folder: Path | None) -> bool:
    return folder is not None and (path == folder or folder in path.parents)


def find(name: str) -> str | None:
    """The full path of an installed program, or None. Only full paths in PATH count, and nothing in the current
    folder does. Programs below it are refused too, unless the current folder is the home folder or above it."""
    try:
        here = Path.cwd().resolve()
    except OSError:
        here = None
    home = Path.home().resolve()
    project = None if here is None or _inside(home, here) else here
    endings = [""]
    if sys.platform == "win32":
        known = [e for e in (os.environ.get("PATHEXT") or ".COM;.EXE;.BAT;.CMD").split(os.pathsep) if e]
        endings = [""] if name.lower().endswith(tuple(e.lower() for e in known)) else known
    for entry in (os.environ.get("PATH") or os.defpath).split(os.pathsep):
        folder = Path(entry.strip('"'))
        if not entry or not folder.is_absolute():
            continue
        try:
            real = folder.resolve()
            if real == here or _inside(real, project):
                continue
            for ending in endings:
                exe = folder / (name + ending)
                if exe.is_file() and os.access(exe, os.X_OK) and not _inside(exe.resolve(), project):
                    return str(exe)
        except OSError:
            continue
    return None


def powershell() -> str:
    """Windows' own PowerShell, by its full path."""
    return str(Path(os.environ.get("SystemRoot") or "C:/Windows") / "System32/WindowsPowerShell/v1.0/powershell.exe")
