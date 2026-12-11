"""Health check for the memory folder: what is stale, duplicated, unlinked or broken."""
import hashlib
import json
import os
import re
import time
from datetime import date, datetime

from .config import Paths
from .store import indexed_files, list_inbox, list_memories, read_index
from .search import tokens

INDEX_MAX_LINES, INDEX_MAX_BYTES = 200, 25_000     # Claude Code loads no more of MEMORY.md than this
STALE_DAYS = {"project": 30, "reference": 120, "user": 180, "feedback": 180}
_DATE = re.compile(r"\b(20\d\d)-(\d\d)-(\d\d)\b")


def newest_date(mem: dict) -> date:
    """Latest date the memory mentions; falls back to the file's modified time."""
    found = []
    for y, m, d in _DATE.findall(" ".join((mem["description"], mem["body"], mem["modified"], mem.get("reviewed", "")))):
        try:
            found.append(date(int(y), int(m), int(d)))
        except ValueError:
            pass
    today = date.today()
    past = [d for d in found if d <= today]
    if past:
        return max(past)
    return datetime.fromtimestamp(mem["mtime"]).date()


def _similar(a: dict, b: dict) -> float:
    ta = set(tokens(a["name"].replace("-", " ") + " " + a["description"]))
    tb = set(tokens(b["name"].replace("-", " ") + " " + b["description"]))
    return len(ta & tb) / max(1, len(ta | tb))


def index_load(paths: Paths) -> dict:
    """How much of the MEMORY.md load limit is used. Past the limit, Claude Code silently stops reading."""
    text = read_index(paths)                              # bounded; a link elsewhere reads as empty
    try:
        size = paths.index_file.stat().st_size if text else 0
    except OSError:
        size = 0
    lines = text.count("\n") + (1 if text and not text.endswith("\n") else 0)
    used = max(lines / INDEX_MAX_LINES, size / INDEX_MAX_BYTES)
    return {"lines": lines, "bytes": size, "max_lines": INDEX_MAX_LINES, "max_bytes": INDEX_MAX_BYTES,
            "state": "over" if used > 1 else "near" if used >= 0.8 else "ok"}


def _disagreements_file(paths: Paths):
    return paths.data_dir / "contradictions.json"


def load_disagreements(paths: Paths) -> dict:
    """{asked: {pair key: when}, found: [{key, a, b, what, dismissed?}], checked}. Filled by `hippocampus nightly`."""
    try:
        state = json.loads(_disagreements_file(paths).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    if not isinstance(state, dict):
        state = {}
    state["asked"] = state["asked"] if isinstance(state.get("asked"), dict) else {}
    state["found"] = [f for f in state.get("found", []) if isinstance(f, dict)] if isinstance(state.get("found"), list) else []
    return state


def save_disagreements(paths: Paths, state: dict) -> None:
    paths.data_dir.mkdir(parents=True, exist_ok=True)
    draft = _disagreements_file(paths).with_name("contradictions.json.new")
    draft.write_text(json.dumps(state, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(draft, _disagreements_file(paths))


def dismiss_disagreement(paths: Paths, key: str) -> bool:
    state = load_disagreements(paths)
    hit = [f for f in state["found"] if f.get("key") == key]
    for f in hit:
        f["dismissed"] = True
    if hit:
        save_disagreements(paths, state)
    return bool(hit)


def disagreements(paths: Paths, memories: list[dict]) -> list[dict]:
    """Pairs of notes Claude judged to state different things, while both notes are still as they were then."""
    by_name = {m["name"]: m for m in memories}
    out = []
    for f in load_disagreements(paths)["found"]:
        a, b = by_name.get(f.get("a")), by_name.get(f.get("b"))
        if not a or not b or f.get("dismissed"):
            continue
        key = hashlib.sha256((a["raw"] + "\x00" + b["raw"]).encode("utf-8")).hexdigest()[:24]
        if key == f.get("key"):
            out.append({"key": key, "a": a["name"], "b": b["name"], "what": str(f.get("what", ""))})
    return out


def review(paths: Paths, today: date | None = None) -> dict:
    today = today or date.today()
    memories = list_memories(paths)
    names = {m["name"] for m in memories} | {m["path"].stem for m in memories}
    indexed = indexed_files(paths)

    stale = []
    for mem in memories:
        age = (today - newest_date(mem)).days
        limit = STALE_DAYS.get(mem["type"], 90)
        flagged = "stale" in mem["description"].lower() and not mem.get("reviewed")
        if age > limit or flagged:
            stale.append({"name": mem["name"], "type": mem["type"], "age_days": age, "limit_days": limit,
                          "why": "marked stale in its description" if flagged and age <= limit
                          else f"nothing dated in the last {limit} days",
                          "description": mem["description"]})
    stale.sort(key=lambda s: -s["age_days"])

    overlaps = []
    for i, a in enumerate(memories):
        for b in memories[i + 1:]:
            score = _similar(a, b)
            if score >= 0.34:
                overlaps.append({"a": a["name"], "b": b["name"], "similarity": round(score, 2)})
    overlaps.sort(key=lambda o: -o["similarity"])

    return {
        "checked": time.strftime("%Y-%m-%d %H:%M"),
        "total": len(memories),
        "inbox": len(list_inbox(paths)),
        "index_load": index_load(paths),
        "stale": stale,
        "possible_overlaps": overlaps,
        "disagreements": disagreements(paths, memories),
        "not_in_index": sorted(m["file"] for m in memories if m["file"] not in indexed),
        "index_points_to_missing": sorted(f for f in indexed if not (paths.memory_dir / f).exists()),
        "broken_links": sorted({f"{m['name']} -> [[{link}]]" for m in memories for link in m["links"]
                                if link not in names}),
        "missing_description": sorted(m["file"] for m in memories if not m["description"]),
    }


def format_review(report: dict) -> str:
    lines = [f"Memory health, {report['checked']}: {report['total']} memories, "
             f"{report['inbox']} waiting in the inbox."]

    def section(title, rows):
        if rows:
            lines.append("")
            lines.append(title)
            lines.extend(f"- {row}" for row in rows)

    load = report.get("index_load") or {"state": "ok"}
    if load["state"] != "ok":
        size = (f"{load['lines']} lines, {load['bytes'] / 1000:.1f} KB; Claude Code loads the first "
                f"{load['max_lines']} lines or {load['max_bytes'] // 1000} KB")
        section("MEMORY.md IS OVER THE LOAD LIMIT (the end of it is never read; shorten it):"
                if load["state"] == "over" else "MEMORY.md IS CLOSE TO THE LOAD LIMIT:", [size])
    section("POSSIBLY STALE (confirm with the user or update):",
            [f"{s['name']} ({s['type']}): {s['age_days']} days since its newest date; {s['why']}"
             for s in report["stale"]])
    section("NOTES THAT DISAGREE (ask the user which is right, then fix the other):",
            [f"{d['a']} <-> {d['b']}: {d['what']}" for d in report.get("disagreements", [])])
    section("POSSIBLE OVERLAPS (same topic; check for contradictions or merge):",
            [f"{o['a']} <-> {o['b']} (similarity {o['similarity']})" for o in report["possible_overlaps"]])
    section("NOT LISTED IN MEMORY.md (never loaded):", report["not_in_index"])
    section("MEMORY.md POINTS TO MISSING FILES:", report["index_points_to_missing"])
    section("BROKEN [[LINKS]]:", report["broken_links"])
    section("NO DESCRIPTION:", report["missing_description"])
    if len(lines) == 1:
        lines.append("Nothing to fix.")
    return "\n".join(lines)
