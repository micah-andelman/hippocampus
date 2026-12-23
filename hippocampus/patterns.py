"""Repeat requests: kinds of task the user keeps asking Claude for, which could become skills.

`hippocampus patterns scan` reads the user's typed prompts from finished sessions, and asks the user's own
`claude` command (headless, no tools, nothing saved) to sort each session into named kinds of request.
A kind counts once per session. At NOTICE sessions it is shown as a repeat; at SUGGEST it is suggested
as a skill until the user marks it made or dismisses it.

Nothing runs on its own: the scan happens only when the user (or a task they schedule) runs it.
The state lives in <data_dir>/patterns.json.
"""
import json
import os
import re
import subprocess
import time
from pathlib import Path

from . import index, programs
from .config import Paths, private_dir

NOTICE = 3
SUGGEST = 5
SETTLE_SECONDS = 2 * 3600      # a session still being used is left until it has been quiet this long
BATCH = 40                     # sessions per Claude call
PROMPTS_PER_SESSION = 8
PROMPT_CHARS = 300
MIN_PROMPT_CHARS = 12
_CONTINUED = ("This session is being continued", "[Request interrupted")
INSTRUCTIONS = """You sort a person's requests to an AI coding assistant into recurring kinds of task, so that
work they keep asking for can be turned into a reusable skill.

A kind of task is a procedure a skill could carry out the same way in different projects. Name it by the
action, not the project: "Audit a website on phone screens, fix and deploy", "List what is due
this week", "Rewrite text so it does not read as AI-written". These are NOT kinds of task:
- a project or topic ("work on the website", "the thesis project", "build the mobile app")
- open-ended building or chatting with no repeatable steps ("add features", "brainstorm ideas")
- conversation ("yes", "continue", "thanks")
Most sessions contain 0 or 1 kinds; never more than 3. Reuse an existing kind whenever it fits; create a
new one only when none does. Keep names under 10 words.

If one of the person's existing skills already does a new kind, give its name in "covered_by".

Their existing skills:
{skills}

Existing kinds (id: name):
{existing}

Sessions, each with the person's own messages in order:
{sessions}

Reply with JSON only, no prose:
{{"new": [{{"key": "n1", "name": "...", "description": "one sentence", "covered_by": ""}}],
  "assign": {{"<session key>": ["<existing id or new key>", ...]}}}}"""
MERGE = """These are kinds of task a person asks an AI assistant for. Some may be the same kind named
twice. List only groups that really are the same task, keeping the best name.

{kinds}

Reply with JSON only: {{"merge": [{{"keep": "<id>", "drop": ["<id>", ...], "name": "<best name>"}}]}}"""


class ScanError(RuntimeError):
    pass


def state_file(paths: Paths) -> Path:
    return paths.data_dir / "patterns.json"


def load(paths: Paths) -> dict:
    try:
        state = json.loads(state_file(paths).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    if not isinstance(state, dict):
        state = {}
    state.setdefault("patterns", [])
    state.setdefault("seen", {})
    return state


def _without(state: dict, gone: set[str]) -> bool:
    """Take what was typed in these chats out of `state`. True when there was any."""
    changed = False
    for pattern in state["patterns"]:
        kept = [s for s in pattern.get("sessions", []) if s["id"] not in gone]
        if len(kept) != len(pattern.get("sessions", [])):
            pattern["sessions"], changed = kept, True
    return changed


def save(paths: Paths, state: dict) -> None:
    _without(state, index.left_out_ids(paths))         # left out while a run was reading it
    private_dir(paths.data_dir)
    tmp = state_file(paths).with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, state_file(paths))


def forget(paths: Paths, session_ids) -> None:
    """Drop what was typed in chats that were left out on purpose. They stay "seen", so they are not sorted again."""
    state = load(paths)
    if _without(state, set(session_ids)):
        save(paths, state)


def count(pattern: dict) -> int:
    return len({s["id"] for s in pattern.get("sessions", [])})


def suggested(state: dict) -> list[dict]:
    """Kinds asked for in SUGGEST or more sessions that the user has not made into a skill or dismissed."""
    return [p for p in state["patterns"] if p.get("status", "open") == "open" and count(p) >= SUGGEST]


def summary(state: dict) -> list[dict]:
    """Every kind seen in two or more sessions, most frequent first, with its level."""
    rows = []
    for p in state["patterns"]:
        n = count(p)
        if n < 2:
            continue
        level = "suggest" if n >= SUGGEST else "notice" if n >= NOTICE else "seen"
        sessions = sorted(p["sessions"], key=lambda s: s.get("ts", ""), reverse=True)
        rows.append({"id": p["id"], "name": p["name"], "description": p.get("description", ""),
                     "covered_by": p.get("covered_by", ""),
                     "status": p.get("status", "open"), "count": n, "level": level,
                     "last": sessions[0].get("ts", "") if sessions else "",
                     "examples": list(dict.fromkeys(s.get("example", "") for s in sessions if s.get("example")))[:5]})
    return sorted(rows, key=lambda r: (-r["count"], r["name"]))


def set_status(paths: Paths, pattern_id: str, status: str) -> bool:
    if status not in ("open", "skill", "dismissed"):
        raise ValueError("status must be open, skill or dismissed")
    state = load(paths)
    for p in state["patterns"]:
        if p["id"] == pattern_id:
            p["status"] = status
            save(paths, state)
            return True
    return False


def _prompts(path: Path) -> tuple[list[str], str] | None:
    """The user's own substantive prompts in one transcript, and when the session started."""
    session = index.read_session(path)
    if session["skip"]:
        return None
    prompts, started = [], ""
    for role, ts, text in session["messages"]:
        if role != "user":
            continue
        started = started or ts
        text = " ".join(text.split())
        if len(text) < MIN_PROMPT_CHARS or text.startswith(_CONTINUED):
            continue
        prompts.append(text[:PROMPT_CHARS])
        if len(prompts) >= PROMPTS_PER_SESSION:
            break
    return prompts, started


def pending(paths: Paths, state: dict, now: float | None = None) -> list[Path]:
    """Finished transcripts that have not been sorted yet."""
    now = time.time() if now is None else now
    exclusions = index.load_exclusions(paths)
    out = []
    for path in sorted(index.own_session_files(paths), key=lambda p: p.stat().st_mtime):
        try:
            if path.stem in state["seen"] or index.is_excluded(path, exclusions):
                continue
            if now - path.stat().st_mtime < SETTLE_SECONDS:
                continue
        except OSError:
            continue
        out.append(path)
    return out


def claude_runner(prompt: str, model: str = "sonnet", timeout: int = 600) -> str:
    """Ask the user's own Claude Code, headless: no tools, no MCP servers, and the run is not saved."""
    exe = programs.find("claude")
    if not exe:
        raise ScanError("the `claude` command was not found")
    result = subprocess.run(
        [exe, "-p", "--model", model, "--tools", "", "--strict-mcp-config", "--no-session-persistence",
         "--output-format", "text"],
        input=prompt, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
        cwd=programs.safe_dir())                       # not the current folder, whose project settings would apply
    if result.returncode != 0:
        raise ScanError(f"claude exited {result.returncode}: {(result.stderr or result.stdout)[:300]}")
    return result.stdout


def _parse(reply: str) -> dict:
    """The first JSON object in a reply, ignoring any prose or second object around it."""
    decoder = json.JSONDecoder()
    start = reply.find("{")
    while start >= 0:
        try:
            data, _ = decoder.raw_decode(reply, start)
        except ValueError:
            start = reply.find("{", start + 1)
            continue
        if isinstance(data, dict):
            return data
        start = reply.find("{", start + 1)
    raise ScanError("the reply had no JSON object in it")


def _next_id(state: dict) -> str:
    nums = [int(m.group(1)) for p in state["patterns"] if (m := re.fullmatch(r"p(\d+)", p["id"]))]
    return f"p{max(nums, default=0) + 1}"


def _sort_batch(state: dict, batch: list[tuple[str, list[str], str]], runner, skill_names: str = "") -> int:
    """Send one batch of sessions to Claude and record which kinds each contains. Returns new kinds made."""
    keys = {f"s{i + 1}": item for i, item in enumerate(batch)}
    existing = "\n".join(f"{p['id']}: {p['name']}" for p in state["patterns"]) or "(none yet)"
    sessions = json.dumps([{"key": k, "messages": v[1]} for k, v in keys.items()], ensure_ascii=False, indent=0)
    data = _parse(runner(INSTRUCTIONS.format(skills=skill_names or "(none)", existing=existing, sessions=sessions)))
    by_id = {p["id"]: p for p in state["patterns"]}
    made = 0
    for new in data.get("new") if isinstance(data.get("new"), list) else []:
        if not isinstance(new, dict) or not isinstance(new.get("name"), str) or not new["name"].strip():
            continue
        pid = _next_id(state)
        covered = str(new.get("covered_by") or "").strip()[:80]
        pattern = {"id": pid, "name": new["name"].strip()[:120],
                   "description": str(new.get("description") or "")[:300],
                   "status": "skill" if covered else "open", "sessions": []}
        if covered:
            pattern["covered_by"] = covered
        state["patterns"].append(pattern)
        by_id[pid] = pattern
        if isinstance(new.get("key"), str):
            by_id[new["key"]] = pattern
        made += 1
    assign = data.get("assign") if isinstance(data.get("assign"), dict) else {}
    for key, (sid, prompts, ts) in keys.items():
        targets = assign.get(key) if isinstance(assign.get(key), list) else []
        for target in targets[:3]:
            pattern = by_id.get(target) if isinstance(target, str) else None
            if pattern and all(s["id"] != sid for s in pattern["sessions"]):
                pattern["sessions"].append({"id": sid, "ts": ts, "example": prompts[0][:200] if prompts else ""})
    return made


def merge_duplicates(state: dict, runner) -> int:
    """Ask Claude once whether any kinds are the same task under two names, and fold them together."""
    candidates = [p for p in state["patterns"] if count(p) >= 1]
    if len(candidates) < 2:
        return 0
    kinds = "\n".join(f"{p['id']}: {p['name']} ({count(p)} sessions)" for p in candidates)
    data = _parse(runner(MERGE.format(kinds=kinds)))
    by_id = {p["id"]: p for p in state["patterns"]}
    merged = 0
    for group in data.get("merge") if isinstance(data.get("merge"), list) else []:
        keep = by_id.get(group.get("keep")) if isinstance(group, dict) and isinstance(group.get("keep"), str) else None
        if not keep:
            continue
        for drop_id in group.get("drop") if isinstance(group.get("drop"), list) else []:
            drop = by_id.get(drop_id) if isinstance(drop_id, str) else None
            if not drop or drop is keep:
                continue
            have = {s["id"] for s in keep["sessions"]}
            keep["sessions"] += [s for s in drop["sessions"] if s["id"] not in have]
            if drop.get("status") in ("skill", "dismissed") and keep.get("status", "open") == "open":
                keep["status"] = drop["status"]
            state["patterns"].remove(drop)
            del by_id[drop_id]
            merged += 1
        if isinstance(group.get("name"), str) and group["name"].strip():
            keep["name"] = group["name"].strip()[:120]
    return merged


def scan(paths: Paths, runner=claude_runner, limit: int | None = None, progress=None) -> dict:
    """Sort every finished, unsorted session. Saves after each batch, so a failure loses at most one batch."""
    state = load(paths)
    todo = pending(paths, state)
    if limit is not None:
        todo = todo[:limit]
    batch, sorted_sessions, made, failures = [], 0, 0, []
    from . import skills as skill_list
    from .config import claude_dir
    skill_names = "\n".join(f"- {s['command']}: {s['description'][:120]}" for s in skill_list.installed(claude_dir())
                            if s["enabled"])

    def flush():
        nonlocal made, sorted_sessions
        if batch:
            try:
                made += _sort_batch(state, batch, runner, skill_names)
            except (ScanError, subprocess.TimeoutExpired) as exc:     # leave these unsorted; the next scan retries
                failures.append(str(exc)[:200])
                batch.clear()
                return
            sorted_sessions += len(batch)
        for sid, _, _ in batch:
            state["seen"][sid] = time.time()
        batch.clear()
        save(paths, state)
        if progress:
            progress(sorted_sessions, len(todo))

    for path in todo:
        got = _prompts(path)
        if not got or not got[0]:
            state["seen"][path.stem] = time.time()       # nothing typed worth sorting
            continue
        batch.append((path.stem, got[0], got[1]))
        if len(batch) >= BATCH:
            flush()
    flush()
    try:
        merged = merge_duplicates(state, runner) if made else 0
    except (ScanError, subprocess.TimeoutExpired) as exc:
        merged, _ = 0, failures.append(str(exc)[:200])
    state["last_scan"] = time.time()
    save(paths, state)
    return {"sessions": sorted_sessions, "new_kinds": made, "merged": merged, "suggested": len(suggested(state)),
            "failures": failures}
