"""Health check for the memory folder: what is stale, duplicated, unlinked or broken."""
import re
import time
from datetime import date, datetime

from .config import Paths
from .store import indexed_files, list_inbox, list_memories
from .search import tokens

STALE_DAYS = {"project": 30, "reference": 120, "user": 180, "feedback": 180}
_DATE = re.compile(r"\b(20\d\d)-(\d\d)-(\d\d)\b")


def newest_date(mem: dict) -> date:
    """Latest date the memory mentions; falls back to the file's modified time."""
    found = []
    for y, m, d in _DATE.findall(mem["description"] + " " + mem["body"] + " " + mem["modified"]):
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


def review(paths: Paths, today: date | None = None) -> dict:
    today = today or date.today()
    memories = list_memories(paths)
    names = {m["name"] for m in memories} | {m["path"].stem for m in memories}
    indexed = indexed_files(paths)

    stale = []
    for mem in memories:
        age = (today - newest_date(mem)).days
        limit = STALE_DAYS.get(mem["type"], 90)
        flagged = "stale" in mem["description"].lower()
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
        "stale": stale,
        "possible_overlaps": overlaps,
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

    section("POSSIBLY STALE (confirm with the user or update):",
            [f"{s['name']} ({s['type']}): {s['age_days']} days since its newest date; {s['why']}"
             for s in report["stale"]])
    section("POSSIBLE OVERLAPS (same topic; check for contradictions or merge):",
            [f"{o['a']} <-> {o['b']} (similarity {o['similarity']})" for o in report["possible_overlaps"]])
    section("NOT LISTED IN MEMORY.md (never loaded):", report["not_in_index"])
    section("MEMORY.md POINTS TO MISSING FILES:", report["index_points_to_missing"])
    section("BROKEN [[LINKS]]:", report["broken_links"])
    section("NO DESCRIPTION:", report["missing_description"])
    if len(lines) == 1:
        lines.append("Nothing to fix.")
    return "\n".join(lines)
