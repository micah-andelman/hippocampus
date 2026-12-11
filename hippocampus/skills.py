"""Every skill Claude Code can use on this machine, and the plugins the user could add.

Read-only: nothing here installs, enables or changes anything. Claude Code's folder layout is not a
published standard, so every reader skips what it does not recognise instead of failing.

    <claude>/skills/<name>/SKILL.md                          your own skills
    <claude>/skills/synced/<id>/<name>/SKILL.md              skills synced from your Claude account
    <claude>/plugins/installed_plugins.json -> installPath   plugins you installed
    <claude>/plugins/synced/<id>/<plugin>/skills/...         plugins synced from your Claude account
    <claude>/plugins/known_marketplaces.json                 marketplaces, whose catalogs list plugins to add
"""
import json
import re
from pathlib import Path

MAX_SKILL_BYTES = 200_000
MAX_DESCRIPTION = 600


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
    return {k: fields.get(k, "") for k in ("name", "description")}


def _skill(path: Path, source: str, plugin: str = "", enabled: bool = True) -> dict | None:
    meta = front_matter(path)
    name = meta.get("name") or path.parent.name
    if not name:
        return None
    description = meta.get("description", "")
    if len(description) > MAX_DESCRIPTION:
        description = description[:MAX_DESCRIPTION].rsplit(" ", 1)[0] + "…"
    return {"name": name, "command": f"{plugin}:{name}" if plugin else name, "description": description,
            "source": source, "plugin": plugin, "enabled": enabled, "path": str(path.parent)}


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
