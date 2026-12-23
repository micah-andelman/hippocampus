"""`hippocampus setup` connects everything in one go; `hippocampus doctor` checks it and says how to fix it."""
import json
import os
import re
import shlex
import shutil
import socket
import sqlite3
import struct
import subprocess
import sys
import dataclasses
import time
import urllib.request
from pathlib import Path

from . import __version__, index, programs, review, store
from .config import (Paths, claude_dir, discover_memory_dirs, own_memory_dir, private_dir, set_own_memory_dir,
                     setting_memory_dir, standalone_memory_dir)
from .store import is_plain_file

PORT = 8377
RULE = "Before saying you don't know something about me or my earlier work, search with memory_search."
REPO = Path(__file__).resolve().parent.parent
OLD_FORM = "started the way versions before 0.3.8 did, which can run code from the project that is open"


# ---------- how this copy is started ----------

def server_command() -> list[str]:
    """The command Claude Code should run to start the tools, for however Hippocampus was installed."""
    if (REPO / "run.py").is_file() and (REPO / "pyproject.toml").is_file():     # running from a clone
        return [sys.executable, "-E", "-X", "utf8", str(REPO / "run.py"), "serve"]
    # Python itself, not the `hippocampus` launcher that pip writes: it works when the scripts folder is
    # not on PATH, and Windows application control can block that launcher while allowing Python.
    # -E: ignore PYTHONPATH, which could name the open project's folder.
    return [sys.executable, "-E", "-X", "utf8", str(Path(__file__).resolve().with_name("launch.py")), "serve"]


def app_command() -> list[str]:
    command = server_command()
    return command[:-1] + ["ui", "--auto-exit"]


def windowless(command: list[str]) -> list[str]:
    """Windows: the same command with pythonw in place of python, so no console window sits behind the app."""
    exe = Path(command[0])
    quiet = exe.with_name("pythonw.exe")
    if exe.name.lower() == "python.exe" and quiet.is_file():
        return [str(quiet), *command[1:]]
    return list(command)


def claude(*args: str, runner=subprocess.run) -> tuple[int, str]:
    """Run the `claude` command. Returns (exit code, output); (127, '') when it is not installed."""
    exe = programs.find("claude")
    if not exe:
        return 127, ""
    try:
        done = runner([exe, *args], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
                      cwd=programs.safe_dir())
        return done.returncode, (done.stdout or "") + (done.stderr or "")
    except (OSError, subprocess.SubprocessError) as exc:
        return 1, str(exc)


def registered(runner=subprocess.run) -> str | None:
    """The command Claude Code has on file for the tools, or None if they are not connected."""
    code, out = claude("mcp", "get", "hippocampus", runner=runner)
    if code != 0 or "No MCP server" in out:
        return None
    command = args = ""
    for line in out.splitlines():
        key, _, value = line.strip().partition(":")
        if key == "Command":
            command = value.strip()
        elif key == "Args":
            args = value.strip()
    return f"{command} {args}".strip() or "(connected)"


def registered_parts(runner=subprocess.run) -> list[str]:
    """The registered command as separate words, for putting it back. Claude Code prints the arguments joined
    by spaces, so a path with a space in it is put together again by checking which run of words is a real path."""
    code, out = claude("mcp", "get", "hippocampus", runner=runner)
    command, words = "", []
    for line in out.splitlines() if code == 0 else []:
        key, _, value = line.strip().partition(":")
        if key == "Command":
            command = value.strip()
        elif key == "Args":
            words = value.split()
    parts, i = ([command] if command else []), 0
    while i < len(words):
        for j in range(len(words), i, -1):
            piece = " ".join(words[i:j])
            if j - i == 1 or Path(piece).exists():
                parts.append(piece)
                i = j
                break
    return parts


def is_ours(current: str) -> bool:
    """True when a registered command is a Hippocampus server (this copy or another), not something else
    that happens to use the name."""
    if str(REPO / "run.py").replace("\\", "/").lower() in current.replace("\\", "/").lower():
        return True                                        # this clone, whatever its folder is called
    words = current.replace("\\", "/").replace('"', "").lower().split()
    return bool(words) and words[-1] == "serve" and any("hippocampus" in word for word in words[:-1])


def is_old_form(current: str) -> bool:
    """True for a registration made before 0.3.8, which could run code from whatever project was open."""
    words = current.replace("\\", "/").replace('"', "").split()
    python = any(word.rsplit("/", 1)[-1].lower().startswith("python") for word in words)
    return is_ours(current) and python and ("-m" in words or not {"-E", "-I"} & set(words))


def is_this_copy(current: str) -> bool:
    wanted = server_command()
    key = wanted[-2].replace("\\", "/").lower()            # run.py of this clone, or launch.py of this install
    return is_ours(current) and not is_old_form(current) and key in current.replace("\\", "/").lower()


def show_command(parts: list[str]) -> str:
    """A command line that is safe to paste into this system's shell."""
    return subprocess.list2cmdline(parts) if sys.platform == "win32" else shlex.join(parts)


def private_backup(config: Path) -> Path:
    """Copy a settings file beside itself before changing it. It can hold other tools' keys, so the copy keeps the
    file's own permissions, and an earlier backup is never overwritten."""
    base, n = config.name + ".bak-hippocampus", 1
    backup = config.with_name(base)
    while backup.exists() or backup.is_symlink():
        n += 1
        backup = config.with_name(f"{base}-{n}")
    shutil.copy2(config, backup)
    return backup


# ---------- ChatGPT: Codex keeps its tool servers in ~/.codex/config.toml ----------

def codex_config() -> Path:
    return Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "config.toml"


def codex_present() -> bool:
    return bool(programs.find("codex")) or codex_config().parent.is_dir()


def _codex_block(lines: list[str]) -> tuple[int, int] | None:
    """Where `[mcp_servers.hippocampus]` and its sub-tables sit in the file, as (first line, line after)."""
    start = next((i for i, l in enumerate(lines) if l.strip() == "[mcp_servers.hippocampus]"), None)
    if start is None:
        return None
    end = start + 1
    while end < len(lines):
        head = lines[end].strip()
        if head.startswith("[") and not head.startswith("[mcp_servers.hippocampus."):
            break
        end += 1
    while end > start + 1 and not lines[end - 1].strip():      # leave the blank line before the next table
        end -= 1
    return start, end


def codex_registered(config: Path | None = None) -> str | None:
    """The command Codex has on file for Hippocampus, as one line of text, or None if it has none."""
    config = config or codex_config()
    if not is_plain_file(config):
        return None
    lines = config.read_text(encoding="utf-8", errors="replace").splitlines()
    where = _codex_block(lines)
    if where is None:
        return None
    words = []
    for line in lines[where[0] + 1:where[1]]:
        key, _, value = line.partition("=")
        if key.strip() in ("command", "args"):
            words += re.findall(r'"((?:[^"\\]|\\.)*)"|\'([^\']*)\'', value)
    return " ".join((a or b).replace("\\\\", "\\") for a, b in words) or "(connected)"


def codex_connect(config: Path | None = None) -> Path | None:
    """Add (or point at this copy) the Hippocampus server in Codex's config. A backup of the file is kept
    beside it. Returns the backup, or None when the file was new."""
    config = config or codex_config()
    if config.is_symlink():
        raise ValueError(f"{config} is a link; refusing to write through it")
    command = server_command()
    toml = lambda text: json.dumps(text)                     # a JSON string is a valid TOML basic string
    block = ["[mcp_servers.hippocampus]", f"command = {toml(command[0])}",
             f"args = [{', '.join(toml(a) for a in command[1:])}]"]
    backup = None
    lines = []
    if config.is_file():
        text = config.read_text(encoding="utf-8")
        backup = private_backup(config)
        lines = text.splitlines()
    where = _codex_block(lines)
    if where:
        lines[where[0]:where[1]] = block
    else:
        if lines and lines[-1].strip():
            lines.append("")
        lines += block
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return backup


# ---------- the Claude desktop app keeps its tool servers in claude_desktop_config.json ----------

def desktop_config() -> Path | None:
    """The Claude desktop app's config file (it may not exist yet), or None when the app is not installed."""
    if os.environ.get("HIPPOCAMPUS_DESKTOP_CONFIG"):              # for tests, or an install somewhere unusual
        wanted = Path(os.environ["HIPPOCAMPUS_DESKTOP_CONFIG"])
        return wanted if wanted.parent.is_dir() else None
    home, name = Path.home(), "claude_desktop_config.json"
    if sys.platform == "win32":
        local, roaming = Path(os.environ.get("LOCALAPPDATA") or home / "AppData/Local"), Path(os.environ.get("APPDATA") or home / "AppData/Roaming")
        # newer Store installs keep their data in Claude-Data, older ones in the package's own folder, the
        # downloaded installer in Roaming\Claude
        folders = sorted((local / "Claude-Data").glob("claude_*")) + sorted(
            p / "LocalCache/Roaming/Claude" for p in (local / "Packages").glob("Claude_*")) + [roaming / "Claude"]
    elif sys.platform == "darwin":
        folders = [home / "Library/Application Support/Claude"]
    else:
        folders = [Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config") / "Claude"]
    found = [f / name for f in folders if (f / name).is_file()]
    if found:
        return max(found, key=lambda f: f.stat().st_mtime)
    return next((f / name for f in folders if f.is_dir()), None)


def desktop_registered(config: Path | None = None) -> str | None:
    config = config or desktop_config()
    if not config or not is_plain_file(config):
        return None
    try:
        entry = json.loads(config.read_text(encoding="utf-8")).get("mcpServers", {}).get("hippocampus")
    except (ValueError, AttributeError):
        return None
    if not isinstance(entry, dict):
        return None
    return " ".join([str(entry.get("command", ""))] + [str(a) for a in entry.get("args", [])]).strip() or "(connected)"


def desktop_connect(config: Path | None = None) -> Path | None:
    """Add (or point at this copy) Hippocampus in the Claude desktop app's config, keeping every other setting.
    A backup is kept beside it. Returns the backup, or None when the file was new."""
    config = config or desktop_config()
    if config is None:
        raise ValueError("the Claude desktop app was not found")
    if config.is_symlink():
        raise ValueError(f"{config} is a link; refusing to write through it")
    data, backup = {}, None
    if config.is_file():
        text = config.read_text(encoding="utf-8")
        data = json.loads(text) if text.strip() else {}
        if not isinstance(data, dict):
            raise ValueError(f"{config} is not a settings object; leaving it alone")
        backup = private_backup(config)
    command = server_command()
    servers = data.get("mcpServers") if isinstance(data.get("mcpServers"), dict) else {}
    servers["hippocampus"] = {"command": command[0], "args": command[1:]}
    data["mcpServers"] = servers
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return backup


# ---------- which apps to connect ----------

TARGETS = {"claude": "Claude Code", "desktop": "the Claude desktop app", "chatgpt": "ChatGPT (desktop app and Codex)"}
ALIASES = {"claude": {"claude"}, "code": {"claude"}, "claude-code": {"claude"}, "desktop": {"desktop"},
           "claude-desktop": {"desktop"}, "chatgpt": {"chatgpt"}, "codex": {"chatgpt"},
           "both": {"claude", "chatgpt"}, "all": set(TARGETS)}


def parse_targets(text: str) -> set[str]:
    """'claude,chatgpt' or 'all' -> the targets it names. Raises ValueError on a name it does not know."""
    picked = set()
    for word in re.split(r"[,\s]+", text.strip().lower()):
        if word:
            if word not in ALIASES:
                raise ValueError(f"unknown app '{word}'; use claude, desktop, chatgpt, both or all")
            picked |= ALIASES[word]
    return picked


def installed_targets() -> list[str]:
    return [t for t, there in (("claude", bool(programs.find("claude"))), ("desktop", desktop_config() is not None),
                               ("chatgpt", codex_present())) if there]


def ask_targets(ask: "Asker", found: list[str]) -> set[str]:
    """Pick from the apps found. The default is the Claude ones; ChatGPT is connected only when picked, since it
    sends what the tools return to another company."""
    default = {t for t in found if t != "chatgpt"} or set(found)
    if ask.auto or len(found) < 2:
        return default
    menu = "  ".join(f"{i}) {TARGETS[t].removeprefix('the ')}" for i, t in enumerate(found, 1))
    keys = " ".join(str(found.index(t) + 1) for t in found if t in default)
    try:
        answer = ask.reader(f"   Connect the tools to: {menu}\n   Type the numbers, e.g. 1 3 [{keys}] ").strip()
    except EOFError:
        return default
    picked = {found[int(n) - 1] for n in re.findall(r"\d+", answer) if 0 < int(n) <= len(found)}
    return picked or default


# ---------- setup ----------

class Asker:
    """Yes/no questions. With `yes`, takes each default without asking (and when there is nobody to ask)."""

    def __init__(self, yes: bool = False, reader=input):
        self.auto = yes or not (sys.stdin and sys.stdin.isatty())
        self.reader = reader

    def confirm(self, question: str, default: bool = True) -> bool:
        if self.auto:
            return default
        try:
            answer = self.reader(f"{question} [{'Y/n' if default else 'y/N'}] ").strip().lower()
        except EOFError:
            return default
        return default if not answer else answer.startswith("y")


def make_launcher(command: list[str] | None = None, desktop: Path | None = None) -> Path | None:
    """Put something to double-click where the person will find it. Returns the file, or None if it failed."""
    command = command or app_command()
    try:
        if sys.platform == "win32":
            desktop = desktop or _windows_desktop()
            target = _free_name(desktop, "Hippocampus", ".lnk", _shortcut_is_ours)
            fresh = not target.exists()
            exe, *rest = windowless(command)
            arguments = subprocess.list2cmdline(rest)
            icon = Path(__file__).resolve().parent / "icon.ico"
            script = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:HIPPO_LNK);"
                      "$s.TargetPath=$env:HIPPO_EXE;$s.Arguments=$env:HIPPO_ARGS;"
                      "if($env:HIPPO_ICON){$s.IconLocation=$env:HIPPO_ICON};"
                      "$s.Description='Hippocampus: see what Claude Code remembers';$s.Save()")
            env = {**os.environ, "HIPPO_LNK": str(target), "HIPPO_EXE": str(exe), "HIPPO_ARGS": arguments,
                   "HIPPO_ICON": str(icon) if icon.is_file() else ""}
            subprocess.run([programs.powershell(), "-NoProfile", "-NonInteractive", "-Command", script],
                           env=env, check=True, capture_output=True, timeout=60, cwd=programs.safe_dir())
            if fresh:                                               # never one that was there before: it may be pinned
                from . import winshell
                winshell.mark_new_shortcut(target)
            return target
        if any("\n" in part or "\r" in part for part in command):
            return None                                             # no safe way to write that into a launcher
        quoted = " ".join(_sh_quote(part) for part in command)
        if sys.platform == "darwin":
            return _mac_app(quoted, (desktop / "Applications") if desktop else Path.home() / "Applications",
                            desktop or Path.home() / "Desktop")
        folder = desktop or Path.home() / ".local" / "share" / "applications"
        folder.mkdir(parents=True, exist_ok=True)
        target = _free_name(folder, "hippocampus", ".desktop", _text_is_ours)
        target.write_text("[Desktop Entry]\nType=Application\nName=Hippocampus\n"
                          "Comment=See what Claude Code remembers\n"
                          f"Exec={' '.join(_desktop_quote(part) for part in command)}\n"
                          "Terminal=false\nCategories=Utility;\n", encoding="utf-8")
        target.chmod(0o755)
        return target
    except (OSError, subprocess.SubprocessError):
        return None


MAC_PLIST = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>Hippocampus</string>
  <key>CFBundleDisplayName</key><string>Hippocampus</string>
  <key>CFBundleIdentifier</key><string>io.github.hippocampus-memory.launcher</string>
  <key>CFBundleExecutable</key><string>Hippocampus</string>
  <key>CFBundleIconFile</key><string>Hippocampus</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>{version}</string>
  <key>CFBundleVersion</key><string>{version}</string>
  <key>LSUIElement</key><true/>
  <key>NSHighResolutionCapable</key><true/>
</dict>
</plist>
"""


def _icns() -> bytes:
    """The app icon as a macOS .icns, made from the 256-pixel PNG inside icon.ico. Empty if there is none."""
    try:
        ico = Path(__file__).with_name("icon.ico").read_bytes()
        for i in range(struct.unpack("<H", ico[4:6])[0]):
            width, _, _, _, _, _, size, offset = struct.unpack("<BBBBHHII", ico[6 + 16 * i:22 + 16 * i])
            png = ico[offset:offset + size]
            if width == 0 and png.startswith(b"\x89PNG\r\n\x1a\n"):      # a width of 0 means 256
                return b"icns" + struct.pack(">I", 16 + len(png)) + b"ic08" + struct.pack(">I", 8 + len(png)) + png
    except (OSError, struct.error):
        pass
    return b""


def _mac_app(quoted: str, apps: Path, desk: Path) -> Path:
    """Hippocampus.app in the person's own Applications folder (Spotlight and Launchpad find it there, and no
    password is needed), with a link to it on the desktop. The app is a folder holding a two-line script."""
    apps.mkdir(parents=True, exist_ok=True)
    target, n = apps / "Hippocampus.app", 2
    while (target.exists() or target.is_symlink()) and not _text_is_ours(target / "Contents" / "MacOS" / "Hippocampus"):
        target = apps / f"Hippocampus {n}.app"                     # an app of that name that is not ours is left alone
        n += 1
    (target / "Contents" / "MacOS").mkdir(parents=True, exist_ok=True)
    (target / "Contents" / "Resources").mkdir(parents=True, exist_ok=True)
    (target / "Contents" / "Info.plist").write_text(MAC_PLIST.format(version=__version__), encoding="utf-8")
    script = target / "Contents" / "MacOS" / "Hippocampus"
    # Started in the background so the app itself ends at once: macOS will not start an app that is still
    # running, and each double-click has to reach Hippocampus to bring its window back.
    script.write_text(f"#!/bin/sh\n# Hippocampus launcher\nnohup {quoted} >/dev/null 2>&1 &\n", encoding="utf-8")
    script.chmod(0o755)
    icon = _icns()
    if icon:
        (target / "Contents" / "Resources" / "Hippocampus.icns").write_bytes(icon)
    os.utime(target)                                               # Finder redraws the icon when the folder changes
    try:
        old = desk / "Hippocampus.command"                         # the launcher earlier versions made
        if old.is_file() and not old.is_symlink() and _text_is_ours(old):
            old.unlink()
        link = desk / "Hippocampus"
        if link.is_symlink() and Path(os.readlink(link)).name.startswith("Hippocampus"):
            link.unlink()
        if desk.is_dir() and not link.exists() and not link.is_symlink():
            link.symlink_to(target, target_is_directory=True)
    except OSError:
        pass                                                       # the app is made; the desktop link is a nicety
    return target


def _text_is_ours(path: Path) -> bool:
    try:
        return "hippocampus" in path.read_text(encoding="utf-8", errors="replace")[:4000].lower()
    except OSError:
        return False


def _shortcut_is_ours(path: Path) -> bool:
    try:
        done = subprocess.run(
            [programs.powershell(), "-NoProfile", "-NonInteractive", "-Command",
             "$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:HIPPO_LNK);$s.TargetPath+' '+$s.Arguments"],
            env={**os.environ, "HIPPO_LNK": str(path)}, capture_output=True, text=True, timeout=60,
            cwd=programs.safe_dir())
        return "hippocampus" in done.stdout.lower()
    except (OSError, subprocess.SubprocessError):
        return False


def _free_name(folder: Path, stem: str, suffix: str, ours) -> Path:
    """`stem+suffix` in `folder`, unless a file of that name exists that we did not make: then a free name."""
    target, n = folder / f"{stem}{suffix}", 2
    while (target.exists() or target.is_symlink()) and not (target.is_file() and not target.is_symlink() and ours(target)):
        target = folder / f"{stem} {n}{suffix}"
        n += 1
    return target


def _windows_desktop() -> Path:
    done = subprocess.run([programs.powershell(), "-NoProfile", "-NonInteractive", "-Command",
                           "[Environment]::GetFolderPath('Desktop')"], capture_output=True, text=True, timeout=60,
                          cwd=programs.safe_dir())
    found = done.stdout.strip()
    return Path(found) if found else Path.home() / "Desktop"


def _desktop_quote(text: str) -> str:
    """Quote one argument for the Exec line of a .desktop file, which has its own rules (not the shell's)."""
    for char in ("\\", '"', "`", "$"):
        text = text.replace(char, "\\" + char)
    return '"' + text.replace("%", "%%") + '"'


def _sh_quote(text: str) -> str:
    return "'" + text.replace("'", "'\\''") + "'"


def add_rule(target: Path | None = None) -> bool:
    """Add the 'search before saying you don't know' line to the user's own CLAUDE.md. False if already there."""
    target = target or claude_dir() / "CLAUDE.md"
    existing = target.read_text(encoding="utf-8", errors="replace") if target.is_file() else ""
    if "memory_search" in existing:
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    with open(target, "a", encoding="utf-8") as out:
        out.write(("" if not existing or existing.endswith("\n\n") else "\n" if existing.endswith("\n") else "\n\n")
                  + f"- {RULE}\n")
    return True


IGNORE_SKILL = Path(__file__).with_name("skills") / "hippoignore" / "SKILL.md"


OPEN_SKILL = Path(__file__).with_name("skills") / "openhippo" / "SKILL.md"
# For someone whose memories so far live in Claude's chat app, not in a folder: pasted into a chat once the tools are connected
FIRST_MEMORIES = ("Save what you already know about me into Hippocampus. Go through everything you remember about me from our "
                  "past chats (who I am, how I like to work, my projects, the people and tools I mention, decisions I have made) "
                  "and call the memory_save tool once for each separate topic, with a short name, a one-line description and "
                  "the details. Search with memory_search first so nothing is saved twice. When you are done, tell me how many "
                  "memories you saved and call open_app so I can see them.")


def install_open_command(target: Path | None = None) -> str:
    """Install /openhippo as a personal Claude Code skill, with this copy's own command written in."""
    return install_ignore_command(target or claude_dir() / "skills" / "openhippo" / "SKILL.md",
                                  OPEN_SKILL.read_text(encoding="utf-8").replace("{command}", show_command(app_command())))


def install_ignore_command(target: Path | None = None, wanted: str | None = None) -> str:
    """Install /hippoignore (or the skill text given) as a personal Claude Code skill.
    Returns 'added', 'updated', 'current' or 'theirs'."""
    target = target or claude_dir() / "skills" / "hippoignore" / "SKILL.md"
    wanted = wanted if wanted is not None else IGNORE_SKILL.read_text(encoding="utf-8")
    if target.is_file():
        existing = target.read_text(encoding="utf-8", errors="replace")
        if existing == wanted:
            return "current"
        if "Hippocampus" not in existing:              # someone else's skill by that name: leave it alone
            return "theirs"
    target.parent.mkdir(parents=True, exist_ok=True)
    state = "updated" if target.is_file() else "added"
    target.write_text(wanted, encoding="utf-8")
    return state


def setup(paths: Paths, yes: bool = False, out=print, asker: Asker | None = None, runner=subprocess.run,
          clients: str | set | None = None, chosen: bool = False) -> int:
    ask = asker or Asker(yes)
    try:                                         # a mistyped --for is caught before anything changes
        picked = parse_targets(clients) if isinstance(clients, str) else set(clients) if clients else None
    except ValueError as exc:
        out(f"hippocampus setup --for: {exc}")
        return 2
    out("Hippocampus setup. Four steps; each one says what it will change before it does it.\n")

    # 1. the memory folder
    out("1. Your memory folder")
    folders = discover_memory_dirs(paths.projects_dir)
    count = len(store.list_memories(paths))
    if setting_memory_dir() or own_memory_dir(paths.data_dir) or chosen:
        if paths.memory_dir == standalone_memory_dir() and paths.memory_dir.is_dir():
            private_dir(paths.memory_dir)                          # an earlier version left it readable by all
        if chosen and not setting_memory_dir() and not programs.find("claude"):
            set_own_memory_dir(paths.memory_dir, paths.data_dir)   # so the tools find it without the flag
        out(f"   One shared folder for every project: {paths.memory_dir} ({count} memories).")
    elif not folders and not programs.find("claude"):
        # No Claude Code, so nothing will make a memory folder for these notes: make a plain one and remember it
        folder = standalone_memory_dir()
        private_dir(folder)
        if not (folder / "MEMORY.md").exists():
            (folder / "MEMORY.md").write_text("# Memory index\n", encoding="utf-8")
        set_own_memory_dir(folder, paths.data_dir)
        paths = dataclasses.replace(paths, memory_dir=folder)
        count = len(store.list_memories(paths))
        out(f"   Claude Code is not installed, so your memories live in a plain folder: {folder}")
        out("   Claude saves notes there from the Claude desktop app (or ChatGPT), and you can open and edit")
        out("   them like any text file. To use another folder: hippocampus --memory-dir <folder> setup")
    elif folders:
        out(f"   Claude Code keeps one memory folder per project. Found {len(folders)}; the most recent is")
        out(f"   {paths.memory_dir} ({count} memories). The app has a picker for the others, and the")
        out("   tools Claude calls always use the folder of the project you are working in.")
    else:
        out("   No memories yet. That is fine: Claude Code creates the folder the first time it saves one.")
        out("   To see the app with content now, run: hippocampus demo")

    # 2. the tools: ask only when more than one app is installed; otherwise connect the one that is
    found = installed_targets()
    want = picked if picked is not None else ask_targets(ask, found or ["claude"])
    listed = [TARGETS[t] for t in TARGETS if t in want]
    out(f"\n2. Connect the search tools to {' and '.join(listed) if len(listed) < 3 else ', '.join(listed[:-1]) + ' and ' + listed[-1]}")
    wanted = server_command()
    if "claude" in want:
        current = registered(runner)
        if not programs.find("claude"):
            out("   The `claude` command was not found, so this step is skipped. Install Claude Code, then run")
            out("   `hippocampus setup` again. The app itself works without it.")
        elif current and is_this_copy(current):
            out("   Already connected.")
        elif current and not is_ours(current):
            out("   Claude Code already has a different server named `hippocampus`. It is left alone.")
            out("   To use this one instead: claude mcp remove --scope user hippocampus, then run setup again.")
        elif ask.confirm("   Claude Code starts Hippocampus the way an earlier version did, which is not safe. Update it?"
                         if current and is_old_form(current) else
                         "   Claude Code is connected to another copy of Hippocampus. Point it at this one?" if current else
                         "   Add the tools for every project (claude mcp add --scope user hippocampus)?"):
            before = registered_parts(runner) if current else []
            if current:
                claude("mcp", "remove", "--scope", "user", "hippocampus", runner=runner)
            code, text = claude("mcp", "add", "--scope", "user", "hippocampus", "--", *wanted, runner=runner)
            if code == 0:
                out("   Connected. New Claude Code sessions will have them.")
            else:
                out(f"   That did not work: {text.strip()[:300]}")
                if current:                                  # put back what was there
                    back, _ = claude("mcp", "add", "--scope", "user", "hippocampus", "--", *before, runner=runner) if before else (1, "")
                    out(f"   The earlier connection was put back. Check it with `claude mcp get hippocampus`; it was: {current}"
                        if back == 0 else f"   The earlier connection could not be put back. It was: {current}")
                out("   Run `hippocampus doctor` for the command to try by hand.")
        else:
            out("   Skipped.")
    if "desktop" in want:
        current = desktop_registered()
        if desktop_config() is None:
            out("   The Claude desktop app was not found. Install it, then run `hippocampus setup --for desktop`.")
        elif current and is_this_copy(current):
            out("   Claude desktop app: already connected.")
        elif current and not is_ours(current):
            out(f"   The Claude desktop app already has a different server named `hippocampus` ({desktop_config()}). It is left alone.")
        else:
            try:
                backup = desktop_connect()
                out(f"   Claude desktop app: connected in {desktop_config()}" + (f" (old copy kept as {backup.name})." if backup else "."))
                out("   Quit and reopen the app (from the tray too) to load the tools.")
            except (OSError, ValueError) as exc:
                out(f"   Could not update the Claude desktop app's settings: {exc}")
    if "chatgpt" in want:
        current = codex_registered()
        if current and is_this_copy(current):
            out("   ChatGPT and Codex: already connected.")
        elif current and not is_ours(current):
            out(f"   Codex already has a different server named `hippocampus` in {codex_config()}. It is left alone.")
        else:
            try:
                backup = codex_connect()
                out(f"   ChatGPT and Codex: connected in {codex_config()}" + (f" (old copy kept as {backup.name})." if backup else "."))
                out("   Restart ChatGPT or Codex to load the tools. The ChatGPT website cannot reach tools on your computer.")
            except (OSError, ValueError) as exc:
                out(f"   Could not write {codex_config()}: {exc}")
    elif "chatgpt" in found:
        out("   You also have ChatGPT or Codex. To use these tools there too: hippocampus setup --for chatgpt")

    # The slash commands live in Claude Code's own folder. The desktop app's Code tab uses that folder too, with no
    # `claude` command on the PATH, so this does not wait for the command.
    if programs.find("claude") or claude_dir().is_dir():
        target = claude_dir() / "skills" / "hippoignore" / "SKILL.md"
        state = install_ignore_command()
        out({"added": f"   Added the /hippoignore command ({target}). Type it in a chat to keep that chat out of",
             "updated": f"   Updated the /hippoignore command ({target}). Type it in a chat to keep that chat out of",
             "current": "   The /hippoignore command is installed. Type it in a chat to keep that chat out of",
             "theirs": f"   You already have a different skill called hippoignore ({target}); it is left alone."}[state])
        if state != "theirs":
            out("   the search index and stop Claude saving memories from it.")
        opener = install_open_command()
        out("   You already have a different skill called openhippo; it is left alone." if opener == "theirs"
            else "   The /openhippo command is installed. Type it in Claude Code to open the app.")

    # 3. the index
    out("\n3. Index your past sessions so they can be searched")
    db = index.connect(paths)
    index.refresh_memories(paths, db)
    started = time.time()

    def progress(done, total):
        out(f"   {done} of about {total} transcripts...")
    result = index.refresh_sessions(paths, db, progress=progress)
    totals = index.stats(db)
    db.close()
    out(f"   Done in {time.time() - started:.0f} s: {totals['memories']} memories and {totals['sessions']} sessions "
        f"({totals['session_messages']} messages) are searchable. {result['files_indexed']} transcripts were new.")
    out("   To keep one chat out, type /hippoignore in it. To keep a project out: hippocampus exclude <part of its path>")

    # 4. conveniences
    out("\n4. Optional")
    made = None
    if ask.confirm("   Put Hippocampus where you open apps (the desktop; Applications on a Mac; the app menu on Linux)?"):
        made = make_launcher()
        out((f"   Created {made}, with a link on your desktop. Spotlight finds it as Hippocampus." if sys.platform == "darwin"
             else f"   Created {made}") if made else "   Could not create it. Start the app with: hippocampus ui")
    if "claude" in want and programs.find("claude") and ask.confirm(
            "   Add one line to your CLAUDE.md telling Claude to search before saying it does not know?", default=False):
        out(f"   Added to {claude_dir() / 'CLAUDE.md'}" if add_rule() else "   It was already there.")

    out("\nAll set. To open the app:")
    if made:
        out("   - double-click Hippocampus " + ("in Applications or on your desktop" if sys.platform == "darwin"
            else "on your desktop" if sys.platform == "win32" else "in your app menu"))
    if programs.find("claude") or claude_dir().is_dir():
        out("   - type /openhippo in Claude Code (in a new session)")
    if "desktop" in want and desktop_config() is not None:
        out('   - ask Claude in the desktop app to "open Hippocampus" (quit and reopen the app first)')
    out(f"   - or run: {show_command(app_command())}")
    out("Check things any time with `hippocampus doctor`.")
    if not store.list_memories(paths):
        out("\nYour memory is empty so far. What Claude's chat app remembers about you is kept by Claude, not in a folder")
        out("on this computer, so nothing was there to read. To bring it over, paste this into a Claude chat once the")
        out("app has been reopened:\n")
        out(f"   {FIRST_MEMORIES}")
    return 0


# ---------- doctor ----------

def _port_state(port: int = PORT) -> str:
    """'ours' (the app is running), 'free', or 'taken' (something else is using it)."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ping", timeout=0.6) as res:
            return "ours" if b'"ok"' in res.read(200) else "taken"
    except OSError:
        pass
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(0.4)
        return "taken" if probe.connect_ex(("127.0.0.1", port)) == 0 else "free"


def _server_answers() -> bool:
    """Start this copy's server the way Claude Code would and see that it says hello."""
    hello = ('{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18",'
             '"capabilities":{},"clientInfo":{"name":"doctor","version":"1"}}}\n')
    try:
        done = subprocess.run(server_command(), input=hello.encode(), capture_output=True, timeout=60,
                              cwd=programs.safe_dir())
        return b'"serverInfo"' in done.stdout and b"hippocampus" in done.stdout
    except (OSError, subprocess.SubprocessError):
        return False


def checks(paths: Paths, runner=subprocess.run) -> list[tuple[str, str, str, str]]:
    """Every check as (state, name, what was found, how to fix). state: ok, warn or fail."""
    found = []

    def add(state, name, detail, fix=""):
        found.append((state, name, detail, fix))

    version = ".".join(str(n) for n in sys.version_info[:3])
    if sys.version_info >= (3, 10):
        add("ok", "Python", version)
    else:
        add("fail", "Python", f"{version} is too old", "Install Python 3.10 or newer from python.org.")
    try:
        sqlite3.connect(":memory:").execute("CREATE VIRTUAL TABLE t USING fts5(x)")
        add("ok", "Search engine", f"SQLite {sqlite3.sqlite_version} with full-text search")
    except sqlite3.Error:
        add("fail", "Search engine", "this Python's SQLite has no full-text search (FTS5)",
            "Use the Python from python.org, which includes it.")

    count = len(store.list_memories(paths))
    if paths.memory_dir.is_dir():
        add("ok", "Memory folder", f"{paths.memory_dir} ({count} memories)")
    else:
        add("warn", "Memory folder", f"{paths.memory_dir} does not exist yet",
            "Run `hippocampus setup`, which makes one if Claude Code will not. Try `hippocampus demo` meanwhile.")
    load = review.index_load(paths)
    if count and not store.read_index(paths):
        add("warn", "MEMORY.md", "missing or unreadable, so Claude loads none of these memories",
            "Ask Claude to rebuild MEMORY.md from the files in the memory folder.")
    elif load["state"] != "ok":
        add("warn", "MEMORY.md", f"{load['lines']} lines, {load['bytes'] / 1000:.1f} KB: "
            + ("over" if load["state"] == "over" else "close to") + " what Claude Code loads (200 lines or 25 KB)",
            "Shorten the one-line hooks or merge entries.")
    elif count:
        add("ok", "MEMORY.md", f"{load['lines']} lines, well inside what Claude Code loads")

    if not programs.find("claude"):
        add("warn", "Claude Code", "the `claude` command was not found",
            "Install Claude Code. The app works without it; the search tools need it.")
    else:
        add("ok", "Claude Code", programs.find("claude"))
        current = registered(runner)
        by_hand = "claude mcp add --scope user hippocampus -- " + show_command(server_command())
        if not current:
            add("fail", "Search tools", "not connected to Claude Code", f"Run `hippocampus setup`, or: {by_hand}")
        else:
            missing = [part for part in current.replace('"', "").split()
                       if part.lower().endswith(("run.py", ".exe")) and os.sep in os.path.normpath(part)
                       and not Path(part).exists()]
            if not is_ours(current):
                add("fail", "Search tools", "Claude Code has a server named `hippocampus` that is not this program",
                    f"Remove it with `claude mcp remove --scope user hippocampus`, then: {by_hand}")
            elif missing:
                add("fail", "Search tools", "connected to a copy that no longer exists",
                    f"Run `hippocampus setup` to reconnect, or: {by_hand}")
            elif is_old_form(current):
                add("fail", "Search tools", OLD_FORM, "Run `hippocampus setup`, then restart Claude Code.")
            elif not is_this_copy(current):
                add("warn", "Search tools", "connected to a different copy of Hippocampus than the one you just ran",
                    "Fine if that is what you want. To switch to this copy, run `hippocampus setup`.")
            elif not _server_answers():
                add("fail", "Search tools", "connected, but the server does not start",
                    "Run `hippocampus serve` in a terminal to see the error (Ctrl+C to stop).")
            else:
                add("ok", "Search tools", "connected, and the server starts")

    for label, current, where, flag in (("Claude desktop", desktop_registered(), desktop_config(), "desktop"),
                                        ("ChatGPT/Codex", codex_registered(), codex_config(), "chatgpt")):
        if current is None:
            continue                                     # not connected there: nothing to report
        if not is_ours(current):
            add("warn", label, f"has a server named `hippocampus` that is not this program ({where})")
        elif is_old_form(current):
            add("fail", label, OLD_FORM, f"Run `hippocampus setup --for {flag}`, then restart the app.")
        elif not is_this_copy(current):
            add("warn", label, "connected to a different copy of Hippocampus",
                f"Run `hippocampus setup --for {flag}` to point it at this one.")
        else:
            add("ok", label, f"connected ({where})")

    try:
        excluded = index.load_exclusions(paths)
        left_out = len(excluded["projects"]) + len(excluded["sessions"])
        add("ok", "Exclusions", f"{left_out} left out of the index" if left_out else "nothing excluded")
    except index.ExclusionError as exc:
        add("fail", "Exclusions", str(exc), f"Open {paths.exclude_file} and repair it, or move it away.")
    if not paths.db_file.exists():
        add("warn", "Index", "not built yet", "Run `hippocampus index` (or `hippocampus setup`).")
    else:
        try:
            db = index.connect(paths)
            totals, refreshed = index.stats(db), index.last_session_refresh(db)
            db.close()
            age = (time.time() - refreshed) / 86400 if refreshed else None
            detail = f"{totals['sessions']} sessions, {totals['session_messages']} messages, {totals['memories']} memories"
            if age is None:
                add("warn", "Index", detail + "; past sessions not indexed yet", "Run `hippocampus index`.")
            elif age > 14:
                add("warn", "Index", detail + f"; last refreshed {age:.0f} days ago",
                    "Run `hippocampus index`. It also refreshes itself whenever Claude searches.")
            else:
                add("ok", "Index", detail)
        except sqlite3.Error as exc:
            add("fail", "Index", f"cannot be opened ({exc})",
                f"Move {paths.db_file} aside and run `hippocampus index`; it is rebuilt from your files.")

    port = _port_state()
    if port == "taken":
        add("warn", "App", f"another program is using port {PORT}", f"Start the app on another port: hippocampus ui --port {PORT + 1}")
    else:
        add("ok", "App", "running now" if port == "ours" else f"ready to start on port {PORT}")
    return found


def doctor(paths: Paths, out=print, runner=subprocess.run) -> int:
    results = checks(paths, runner)
    marks = {"ok": "ok  ", "warn": "note", "fail": "FAIL"}
    width = max(len(name) for _, name, _, _ in results)
    for state, name, detail, fix in results:
        out(f"{marks[state]}  {name.ljust(width)}  {detail}")
        if fix:
            out(f"      {' ' * width}  -> {fix}")
    failed = sum(1 for state, *_ in results if state == "fail")
    notes = sum(1 for state, *_ in results if state == "warn")
    out("")
    out("Everything works." if not failed and not notes else
        f"{failed} thing(s) to fix, {notes} note(s)." if failed else f"Working. {notes} note(s) above.")
    return 1 if failed else 0
