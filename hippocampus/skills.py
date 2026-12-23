"""Every skill Claude Code can use on this machine, and the plugins the user could add.

Nothing here installs, enables or changes a skill; the one file it writes is the user's list of favourites, in
Hippocampus's own data folder. Claude Code's folder layout is not a
published standard, so every reader skips what it does not recognise instead of failing.

Three places say which skills there are:
  - the folders below, for skills that are files on this computer;
  - `.claude/skills` and `.claude/commands` in the projects the user has worked in;
  - the list Claude Code itself writes into each chat, for skills that are not files (built in, or from a connector).
The chats also say when each one was used. `index.py` reads both from the transcripts.

    <claude>/skills/<name>/SKILL.md                          your own skills
    <claude>/commands/<name>.md                              your own commands, called the same way
    <claude>/skills/synced/<id>/<name>/SKILL.md              skills synced from your Claude account
    <claude>/plugins/installed_plugins.json -> installPath   plugins you installed
    <claude>/plugins/synced/<id>/<plugin>/skills/...         plugins synced from your Claude account
    <claude>/plugins/known_marketplaces.json                 marketplaces, whose catalogs list plugins to add
"""
import json
import math
import os
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

MAX_SKILL_BYTES = 200_000
MAX_DESCRIPTION = 1500        # what Claude reads to choose a skill is long, and its last words are often the useful ones
MAX_PROJECTS = 300
LISTED_DAYS = 30              # a skill that is only known from chats is shown when a chat this recent had it


def _json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def front_matter(path: Path) -> dict:
    """name and description from a SKILL.md's front matter (plain, quoted, or `|` / `>` blocks)."""
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            text = handle.read(MAX_SKILL_BYTES)
    except OSError:
        return {}
    match = re.match(r"﻿?---\r?\n(.*?)\r?\n---", text, re.S)
    if not match:
        return {}
    fields, key, block = {}, None, []
    for line in match.group(1).splitlines():
        top = re.match(r"([A-Za-z_-]+):\s*(.*)$", line)
        if top and not line.startswith((" ", "\t")):
            if key:
                fields[key] = " ".join(block).strip()
            key, value = top.group(1), top.group(2).strip()
            block = [] if value in ("|", ">", "|-", ">-") else [value.strip("\"'")]
        elif key:
            block.append(line.strip())
    if key:
        fields[key] = " ".join(block).strip()
    return {k: fields.get(k, "") for k in ("name", "description", "user-invocable")}


def _entry(name: str, description: str, source: str, plugin: str = "", enabled: bool = True, path: str = "",
           command: str = "", typed: bool = True) -> dict:
    """typed: whether the user can type /command. A skill for Claude alone is asked for in words."""
    if len(description) > MAX_DESCRIPTION:
        description = description[:MAX_DESCRIPTION].rsplit(" ", 1)[0] + "…"
    return {"name": name, "command": command or (f"{plugin}:{name}" if plugin else name), "description": description,
            "source": source, "plugin": plugin, "enabled": enabled, "path": path, "typed": typed}


def _skill(path: Path, source: str, plugin: str = "", enabled: bool = True) -> dict | None:
    meta = front_matter(path)
    name = meta.get("name") or path.parent.name
    if not name:
        return None
    return _entry(name, meta.get("description", ""), source, plugin, enabled, str(path.parent),
                  typed=meta.get("user-invocable", "").lower() != "false")


def _commands(folder: Path, source: str) -> list[dict]:
    """Commands kept as single files. One in a subfolder is called /subfolder:name."""
    found = []
    for path in [*sorted(folder.glob("*.md")), *sorted(folder.glob("*/*.md"))] if folder.is_dir() else []:
        parts = path.relative_to(folder).with_suffix("").parts
        found.append(_entry(parts[-1], front_matter(path).get("description", ""), source, path=str(path), command=":".join(parts)))
    return found


def _plugin_skills(root: Path, plugin: str, source: str, enabled: bool) -> list[dict]:
    found = []
    for path in sorted(root.glob("skills/*/SKILL.md")):
        skill = _skill(path, source, plugin, enabled)
        if skill:
            found.append(skill)
    return found


def installed(claude: Path) -> list[dict]:
    """Skills you can use now: your own, account-synced ones, and those in installed plugins."""
    skills: list[dict] = []
    own = claude / "skills"
    if own.is_dir():
        for path in sorted(own.glob("*/SKILL.md")):
            skill = _skill(path, "yours")
            if skill:
                skills.append(skill)
    skills += _commands(claude / "commands", "yours")
    if own.is_dir():
        for path in sorted(own.glob("synced/*/*/SKILL.md")):
            skill = _skill(path, "account")
            if skill:
                skills.append(skill)
    settings = _json(claude / "settings.json") or {}
    switches = settings.get("enabledPlugins") if isinstance(settings.get("enabledPlugins"), dict) else {}
    plugins = (_json(claude / "plugins" / "installed_plugins.json") or {}).get("plugins")
    for key, entries in (plugins.items() if isinstance(plugins, dict) else []):
        if not isinstance(entries, list) or not entries or not isinstance(entries[-1], dict):
            continue
        root = Path(str(entries[-1].get("installPath", "")))
        if root.is_dir():
            skills += _plugin_skills(root, key.split("@")[0], "plugin", switches.get(key) is not False)
    synced = claude / "plugins" / "synced"
    if synced.is_dir():
        for root in sorted(p for p in synced.glob("*/*") if p.is_dir()):
            manifest = _json(root / ".claude-plugin" / "plugin.json") or {}
            name = manifest.get("name") if isinstance(manifest.get("name"), str) else root.name
            skills += _plugin_skills(root, name, "account plugin", True)
    seen, unique = set(), []
    for skill in skills:                       # the same skill can arrive by two routes
        if skill["command"] not in seen:
            seen.add(skill["command"])
            unique.append(skill)
    return unique


def in_projects(claude: Path, folders: list[str]) -> list[dict]:
    """Skills kept inside the projects the user has worked in; they only work there."""
    from .config import project_root
    found, looked = [], set()
    for folder in folders[:MAX_PROJECTS]:
        if not folder or folder.startswith(("\\\\", "//")):          # never reach out to another computer to look
            continue
        here = Path(folder)
        if not here.is_absolute():
            continue
        try:
            for root in (here, project_root(here)):
                home = root / ".claude"
                if root in looked or not home.is_dir():
                    continue
                looked.add(root)
                if home.resolve() == claude.resolve():                # the user's own folder, already listed
                    continue
                skills = [_skill(path, "project") for path in sorted(home.glob("skills/*/SKILL.md"))]
                for skill in [s for s in skills if s] + _commands(home / "commands", "project"):
                    found.append({**skill, "project": root.name})
        except OSError:
            continue
    return found


def _from_chats(rows: list[tuple[str, str]], have: list[dict]) -> list[dict]:
    """Skills that are not files here: built into Claude Code, or served by a connector. `rows` is (time, list) of the
    newest chat of each project, newest first. Changes `have` in one way: an account skill gets the name it is called by."""
    commands = {s["command"] for s in have}
    plugins = {s["plugin"] for s in have if s["plugin"]}
    account = {s["name"]: s for s in have if s["source"] == "account"}
    oldest = (datetime.now(timezone.utc) - timedelta(days=LISTED_DAYS)).strftime("%Y-%m-%dT%H:%M:%S")
    found = {}
    for number, (ts, text) in enumerate(rows):
        try:
            offered = json.loads(text)
        except ValueError:
            continue
        if ts < oldest or not isinstance(offered, dict):
            continue
        for command, description in offered.items():
            group, _, name = command.rpartition(":")
            connector = group.startswith("claude_ai_")
            if command in commands or command in found or not isinstance(description, str):
                continue
            if group == "anthropic-skills" and name in account:
                account[name]["command"] = command
                commands.add(command)
                continue
            if number and not connector and group not in plugins:      # gone from the newest chat: removed since, most likely
                continue
            if connector:
                found[command] = _entry(name, description, "connector", group[len("claude_ai_"):].replace("_", " "),
                                        command=command, typed=False)
            elif group in plugins:
                found[command] = _entry(name, description, "plugin", group)
            elif group and group != "anthropic-skills":
                found[command] = _entry(name, description, "connector", group, command=command, typed=False)
            else:
                found[command] = _entry(name, description, "built in", command=command)
    return list(found.values())


def _add_uses(skills: list[dict], uses: list[tuple[str, int, str]]) -> None:
    """How often each skill was used and when last. A name typed without its plugin counts when only one skill has it."""
    by_command, by_name = {}, {}
    for skill in skills:
        skill["count"], skill["last"] = 0, ""
        by_command.setdefault(skill["command"], []).append(skill)
        by_name.setdefault(skill["name"], []).append(skill)
    for name, count, last in uses:
        match = by_command.get(name)
        if not match and (":" not in name or name.startswith("anthropic-skills:")):
            match = by_name.get(name.rpartition(":")[2])
            match = match if match and len(match) == 1 else None
        for skill in match or []:
            skill["count"] += count
            skill["last"] = max(skill["last"], last or "")


# ---------- favourites, when a skill helps, and skills that look alike ----------

def key_of(skill: dict) -> str:
    """What a favourite is remembered by. Not the command: an account skill's can change with the chats that were read."""
    return ":".join((skill["source"], skill.get("project", ""), skill["plugin"], skill["name"]))


def favourites(data_dir: Path) -> list[str]:
    kept = _json(data_dir / "skills.json")
    kept = kept.get("favourites") if isinstance(kept, dict) else None
    return [key for key in kept if isinstance(key, str)] if isinstance(kept, list) else []


def set_favourite(data_dir: Path, key: str, on: bool) -> None:
    from .config import private_dir
    if not key or len(key) > 500:
        raise ValueError("no such skill")
    kept = [k for k in favourites(data_dir) if k != key] + ([key] if on else [])
    private_dir(data_dir)
    tmp = data_dir / "skills.tmp"
    tmp.write_text(json.dumps({"favourites": kept}, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, data_dir / "skills.json")


_WHEN = re.compile(r"\b(?:use|read|call|invoke|load|trigger)\b[^.]{0,60}?\b(?:when|whenever|for|if|before|after|any time)\b", re.I)


def helps(description: str, length: int = 170) -> str:
    """One line on when a skill helps, in its author's own words: the sentence that says so, or else the first one."""
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", description) if s.strip()]
    line = next((s for s in sentences if _WHEN.search(s)), sentences[0] if sentences else "")
    return line if len(line) <= length else line[:length].rsplit(" ", 1)[0].rstrip(",;:") + "…"


ALIKE = 0.42                  # how much of their uncommon words two descriptions share before they are called alike
MOST_ALIKE = 3


def _add_alike(skills: list[dict]) -> None:
    """Mark skills that may do the same job: the same name in two places, or descriptions made of the same uncommon
    words. This compares words, not what the skills do, so the page says "may"."""
    on = [s for s in skills if s["enabled"]]
    words = [{_root(w) for w in _words(s["name"] + " " + s["description"])[:80] if w not in _FILLER and len(w) > 2} for s in on]
    seen: dict[str, int] = {}
    for bag in words:
        for word in bag:
            seen[word] = seen.get(word, 0) + 1
    weight = {word: math.log((len(on) + 1) / n) for word, n in seen.items()}
    size = [sum(weight[w] for w in bag) for bag in words]
    for skill in skills:
        skill["alike"] = []
    for i, one in enumerate(on):
        for j in range(i + 1, len(on)):
            two = on[j]
            same_name = one["name"].lower() == two["name"].lower()
            shared = words[i] & words[j]
            close = sum(weight[w] for w in shared) / math.sqrt(size[i] * size[j]) if size[i] and size[j] else 0
            if same_name or (close >= ALIKE and len(shared) >= 4):
                one["alike"].append((close + same_name, key_of(two), same_name))
                two["alike"].append((close + same_name, key_of(one), same_name))
    for skill in on:
        skill["alike"] = [{"key": key, "same_name": same} for _, key, same in sorted(skill["alike"], reverse=True)[:MOST_ALIKE]]


def for_page(skills: list[dict], data_dir: Path) -> list[dict]:
    """The catalog with what only the app shows."""
    liked = set(favourites(data_dir))
    _add_alike(skills)
    for skill in skills:
        skill["key"] = key_of(skill)
        skill["favourite"] = skill["key"] in liked
        skill["helps"] = helps(skill["description"])
    return skills


def catalog(claude: Path, db=None, project: str = "") -> list[dict]:
    """Every skill there is, with its uses. `db` is the session index (without it: files only, no uses); `project` is
    the folder the asker is in, which is looked at even if no chat there has been indexed."""
    rows, uses, folders = [], [], [project] if project else []
    if db is not None:
        try:
            rows = db.execute("SELECT ts, skills FROM chats WHERE skills<>'' ORDER BY ts DESC").fetchall()
            folders += [p for (p,) in db.execute("SELECT project FROM chats WHERE project<>'' GROUP BY project ORDER BY max(ts) DESC")]
            # a chat that was continued or copied holds the same messages again: the same moment counts once
            uses = db.execute("SELECT name, count(DISTINCT ts), max(ts) FROM skill_uses GROUP BY name").fetchall()
        except sqlite3.Error:
            pass                                                       # busy: the list still works, without uses
    skills = installed(claude) + in_projects(claude, folders)
    skills += _from_chats(rows, skills)
    _add_uses(skills, uses)
    return skills


# ---------- finding one: app.js has the same rules, so the app and Claude give the same answer ----------

_FILLER = set("a an and any are can could do does for from have how i in is it me my of on or skill skills some that the "
              "there this to use want what which with you".split())


def _words(text: str) -> list[str]:
    return re.findall(r"[^\W_]+", text.lower())


def _root(word: str) -> str:
    """The part of a searched word that its other forms share: plots, plotting -> plot; summaries -> summar."""
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3]
    for end in ("ing", "ed"):
        if word.endswith(end) and len(word) - len(end) >= 3:
            word = word[:-len(end)]
            return word[:-1] if len(word) > 3 and word[-1] == word[-2] and word[-1] not in "ls" else word
    return word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word


def search(skills: list[dict], query: str) -> tuple[list[dict], bool]:
    """(best first, whether every word matched). A match in the name counts most, then where it comes from, then the
    description. When nothing has every word, the closest few are given instead."""
    asked = _words(query)
    wanted = list(dict.fromkeys(_root(w) for w in asked if w not in _FILLER)) or asked
    if not wanted:
        return skills, True
    scored = []
    for skill in skills:
        name, text = _words(skill["name"]), _words(skill["description"])
        origin = _words(f"{skill['plugin']} {skill.get('project', '')} {skill['source']}")
        joined, hits, score = "".join(name), 0, 0
        for word in wanted:
            points = (12 if word in name else 8 if any(w.startswith(word) for w in name)
                      else 5 if len(word) > 2 and word in joined else 4 if any(w.startswith(word) for w in origin)
                      else 3 if any(w.startswith(word) for w in text[:20])
                      else 2 if any(w.startswith(word) for w in text) else 0)
            hits += points > 0
            score += points
        if hits:
            scored.append((hits, score, skill))
    whole = [s for s in scored if s[0] == len(wanted)]
    best = whole or [s for s in scored if s[0] == max(h for h, _, _ in scored)]
    best.sort(key=lambda s: (-s[1], not s[2]["enabled"], -s[2].get("count", 0), s[2]["command"]))
    return [skill for _, _, skill in (best if whole else best[:8])], bool(whole)


def origin(skill: dict) -> str:
    """Where a skill comes from, in a few words."""
    return {"yours": "yours", "account": "from your Claude account", "built in": "comes with Claude Code",
            "plugin": f"plugin {skill['plugin']}", "account plugin": f"plugin {skill['plugin']}",
            "connector": f"connector {skill['plugin']}",
            "project": f"only in the project {skill.get('project', '')}"}.get(skill["source"], skill["source"])


def line(skill: dict, length: int = 0) -> str:
    """One skill as text, for Claude and the command line."""
    call = f"/{skill['command']}" if skill["typed"] else skill["command"]
    notes = [origin(skill)]
    if not skill["enabled"]:
        notes.append("turned off")
    if skill.get("count"):
        notes.append(f"used {skill['count']} time{'' if skill['count'] == 1 else 's'}, last {skill['last'][:10] or 'at an unknown time'}")
    text = skill["description"]
    if length and len(text) > length:
        text = text[:length].rsplit(" ", 1)[0] + "…"
    return f"{call} [{'; '.join(notes)}]" + (f": {text}" if text else "")


def answer(skills: list[dict], query: str, limit: int = 8) -> str:
    """What the skill_search tool replies."""
    if not query.strip():
        groups: dict[str, list[str]] = {}
        for skill in skills:
            groups.setdefault(origin(skill), []).append(skill["command"] + ("" if skill["enabled"] else " (off)"))
        return f"{len(skills)} skills.\n" + "\n".join(f"- {where}: {', '.join(names)}" for where, names in groups.items())
    found, whole = search(skills, query)
    if not found:
        return (f"None of the {len(skills)} skills matches \"{query}\". Try other words for it before telling the user they "
                "have none.")
    head = (f"{len(found)} of {len(skills)} skills match" if whole else "No skill has all of those words. The closest")
    more = f"\n({len(found) - limit} more: narrow the search.)" if len(found) > limit else ""
    return (f"{head}:\n" + "\n".join("- " + line(s, 400) for s in found[:limit]) + more
            + "\nA name with a slash can be typed by the user; Claude can use the others when asked to.")


def available(claude: Path) -> list[dict]:
    """Plugins listed by the marketplaces you added, with the command that installs each one."""
    known = _json(claude / "plugins" / "known_marketplaces.json") or {}
    have = set(((_json(claude / "plugins" / "installed_plugins.json") or {}).get("plugins") or {}).keys())
    found = []
    for market, info in known.items() if isinstance(known, dict) else []:
        where = info.get("installLocation") if isinstance(info, dict) else None
        catalog = _json(Path(where) / ".claude-plugin" / "marketplace.json") if where else None
        for plugin in (catalog or {}).get("plugins") or []:
            if not isinstance(plugin, dict) or not isinstance(plugin.get("name"), str):
                continue
            key = f"{plugin['name']}@{market}"
            description = plugin.get("description") if isinstance(plugin.get("description"), str) else ""
            found.append({"name": plugin["name"], "marketplace": market,
                          "description": description[:MAX_DESCRIPTION],
                          "category": plugin.get("category") if isinstance(plugin.get("category"), str) else "",
                          "installed": key in have, "install": f"/plugin install {key}"})
    return found
