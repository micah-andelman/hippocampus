"""Health check for the memory folder: what is stale, duplicated, unlinked or broken."""
import hashlib
import json
import os
import re
import time
from datetime import date, datetime

from .config import Paths, private_dir
from .store import inbox_on, indexed_files, list_inbox, list_memories, read_index
from .search import tokens
from . import topics

INDEX_MAX_LINES, INDEX_MAX_BYTES = 200, 25_000     # Claude Code loads no more of MEMORY.md than this
TOPIC_PAIRS_MAX = 1500                               # past this many notes the subject pass is skipped (it is n²)
NEAR_COPY = 0.2               # shared wording for a subject match to count as a near-copy that needs the user
SUBJECT_PAIR_MIN = 0.1        # two notes that only share a lead word are listed as a subject only past this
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


_PLAN = re.compile(r"\b(next|status|until|by|due|pending|planned?|plans?|waiting|not yet|to do|todo|follow up|"
                   r"starting|starts|currently|now|soon|this (?:week|month|term|semester)|deadline)\b", re.I)


def check_line(mem: dict) -> str:
    """The one statement most likely to have gone out of date, for the user to confirm or correct.

    The sentence holding the newest date wins (dated statements are the ones that expire), then one that
    talks about a plan or status, then the description.
    """
    text = re.sub(r"\*\*[^*]{1,40}:\*\*", " ", mem["body"])            # drop **Why:** style labels
    text = re.sub(r"\[\[([^\]]+)\]\]", r"\1", text)
    parts = [p.strip(" -*#>\t") for line in text.splitlines() for p in re.split(r"(?<=[.!?])\s+", line)]
    def says_something(part: str) -> bool:                 # not just a stamp like "Last updated 2026-08-12."
        rest = re.sub(r"\b(last|updated?|noted|added|checked|reviewed|status|as of|on|note|written|confirmed)\b", " ",
                      _DATE.sub(" ", part), flags=re.I)
        return len(re.findall(r"[A-Za-z]{2,}", rest)) >= 4
    parts = [p for p in parts if len(p) > 12 and says_something(p)]
    today = date.today()

    def newest(part: str):
        found = []
        for y, m, d in _DATE.findall(part):
            try:
                found.append(date(int(y), int(m), int(d)))
            except ValueError:
                pass
        past = [d for d in found if d <= today]
        return max(past) if past else None
    dated = [(newest(p), p) for p in parts]
    dated = [x for x in dated if x[0]]
    pick = max(dated, key=lambda x: x[0])[1] if dated else next((p for p in parts if _PLAN.search(p)), "")
    pick = pick or mem["description"]
    return pick if len(pick) <= 220 else pick[:217].rsplit(" ", 1)[0] + "..."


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
    private_dir(paths.data_dir)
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


def _apart_file(paths: Paths):
    return paths.data_dir / "kept-apart.json"


def overlap_key(a: str, b: str) -> str:
    return "\x00".join(sorted((a.lower(), b.lower())))


def kept_apart(paths: Paths) -> set[str]:
    """Pairs the user said are separate subjects, so the overlap check stops asking about them."""
    try:
        got = json.loads(_apart_file(paths).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    return {k for k in got if isinstance(k, str)} if isinstance(got, list) else set()


def keep_apart(paths: Paths, a: str, b: str) -> None:
    pairs = kept_apart(paths) | {overlap_key(a, b)}
    private_dir(paths.data_dir)
    draft = _apart_file(paths).with_name("kept-apart.json.new")
    draft.write_text(json.dumps(sorted(pairs), ensure_ascii=False), encoding="utf-8")
    os.replace(draft, _apart_file(paths))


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


def forget_note(paths: Paths, name: str) -> None:
    """A deleted note must not live on in a sentence about what it disagreed with."""
    state = load_disagreements(paths)
    gone = [f for f in state["found"] if name in (f.get("a"), f.get("b"))]
    if gone:
        state["found"] = [f for f in state["found"] if f not in gone]
        for f in gone:
            state["asked"].pop(str(f.get("key")), None)
        save_disagreements(paths, state)


def review(paths: Paths, today: date | None = None, leave_out: set[str] = frozenset()) -> dict:
    """The health report. `leave_out` holds file names (lower case, no .md) of notes it must not mention at all."""
    today = today or date.today()
    everything = list_memories(paths)
    memories = [m for m in everything if m["path"].stem.lower() not in leave_out]
    names = {m["name"] for m in everything} | {m["path"].stem for m in everything}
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
                          "description": mem["description"], "check": check_line(mem)})
    stale.sort(key=lambda s: -s["age_days"])

    overlaps, apart = [], kept_apart(paths)
    for i, a in enumerate(memories):
        for b in memories[i + 1:]:
            score = _similar(a, b)
            if score >= 0.34 and overlap_key(a["name"], b["name"]) not in apart:
                overlaps.append({"a": a["name"], "b": b["name"], "similarity": round(score, 2)})
    # Near-copies found by the subject matcher: a similar name or description AND real shared wording. A shared lead
    # word alone (chem101-... beside chem101-...) is not a near-copy: those are listed once per subject, below.
    paired = {overlap_key(o["a"], o["b"]) for o in overlaps} | apart
    for mem in memories if len(memories) <= TOPIC_PAIRS_MAX else []:
        for other in topics.related(mem["name"], mem["description"], memories)[:1]:
            key = overlap_key(mem["name"], other["name"])
            b = next(m for m in memories if m["name"] == other["name"])
            score = _similar(mem, b)
            if key not in paired and score >= NEAR_COPY and not other["why"].startswith("both names start"):
                paired.add(key)
                overlaps.append({"a": mem["name"], "b": other["name"], "similarity": round(score, 2),
                                 "why": other["why"]})
    overlaps.sort(key=lambda o: -o["similarity"])

    subjects = subject_groups(memories, apart)
    # stale notes on one subject are one question ("are the chem101 notes still true?"), not one per note
    stale_subjects: dict[str, int] = {}
    for s in stale:
        s["subject"] = topics.subject_of(s["name"])
        stale_subjects[s["subject"]] = stale_subjects.get(s["subject"], 0) + 1
    for s in stale:
        if stale_subjects.get(s["subject"], 0) < 2:
            s["subject"] = ""
    stale_asks = len({s["subject"] for s in stale if s["subject"]}) + sum(1 for s in stale if not s["subject"])

    report = {
        "checked": time.strftime("%Y-%m-%d %H:%M"),
        "total": len(memories),
        "inbox": len(list_inbox(paths)),
        "index_load": index_load(paths),
        "stale": stale,
        "possible_overlaps": overlaps,
        "disagreements": disagreements(paths, memories),
        "not_in_index": sorted(m["file"] for m in memories if m["file"] not in indexed),
        "index_points_to_missing": sorted(f for f in indexed if not (paths.memory_dir / f).exists()
                                          and f.removesuffix(".md").lower() not in leave_out),
        "broken_links": sorted({f"{m['name']} -> [[{link}]]" for m in memories for link in m["links"]
                                if link not in names and link.lower() not in leave_out}),
        "missing_description": sorted(m["file"] for m in memories if not m["description"]),
        "subjects": subjects,
    }
    report["stale_asks"] = stale_asks
    # the nightly read tidies up by itself only when it runs at all, and not while the inbox asks about every change
    from .digest import load as nightly_state
    report["tidied"] = bool(nightly_state(paths).get("last_run")) and not inbox_on(paths)
    report["needs_you"] = needs_you(report)
    return report


def needs_you(report: dict) -> int:
    """How many things need the user. Only notes that contradict each other, plus what the nightly tidy-up cannot
    fix by itself (a note with no description, MEMORY.md too long). Near-copies and notes on one subject are merged
    by `hippocampus consolidate`, MEMORY.md lines and broken links are fixed by it, and out-of-date notes are a
    question for when there is time: none of those are counted. Without the nightly read nothing gets fixed by itself,
    so then all but the out-of-date notes are."""
    by_hand = [] if report.get("tidied") else ("possible_overlaps", "not_in_index", "index_points_to_missing", "broken_links")
    return (sum(len(report[kind]) for kind in by_hand) + len(report.get("disagreements", [])) + len(report["missing_description"])
            + (1 if (report.get("index_load") or {}).get("state", "ok") != "ok" else 0))


def subject_key(subject: str, size: int) -> str:
    return f"\x01subject:{subject}:{size}"


def _subjects_left(apart: set[str]) -> dict[str, int]:
    """Subjects the user said to leave as they are, with how many notes the subject had then."""
    out = {}
    for key in apart:
        if key.startswith("\x01subject:"):
            subject, _, size = key[len("\x01subject:"):].rpartition(":")
            if size.isdigit():
                out[subject] = max(out.get(subject, 0), int(size))
    return out


def keep_subject(paths: Paths, subject: str, size: int) -> None:
    """Stop listing a subject until it gains another note."""
    pairs = kept_apart(paths) | {subject_key(subject, size)}
    private_dir(paths.data_dir)
    draft = _apart_file(paths).with_name("kept-apart.json.new")
    draft.write_text(json.dumps(sorted(pairs), ensure_ascii=False), encoding="utf-8")
    os.replace(draft, _apart_file(paths))


def subject_groups(memories: list[dict], apart: set[str] | None = None) -> list[dict]:
    """Subjects whose notes are spread over several files (chem101-a, chem101-b, ...), one entry per subject.

    Three or more notes always count; two only when they also share some wording (otherwise 'chat-handoff' and
    'chat-vs-code' would pair up just for starting with the same word). Each entry names its closest pair, the
    natural first merge.
    """
    apart = apart or set()
    left = _subjects_left(apart)
    by_subject: dict[str, list[dict]] = {}
    for mem in memories:
        subject = topics.subject_of(mem["name"])
        if subject:
            by_subject.setdefault(subject, []).append(mem)
    out = []
    for subject, mems in by_subject.items():
        if len(mems) < 2 or len(mems) <= left.get(subject, 0):
            continue
        pairs = [(_similar(a, b), a["name"], b["name"]) for i, a in enumerate(mems) for b in mems[i + 1:]]
        score, a, b = max(pairs)
        if len(mems) == 2:                     # two notes: they must share wording beyond the lead word itself
            beyond = _similar(*({**m, "name": m["name"][len(subject):], "description": re.sub(
                rf"\b{re.escape(subject)}\b", " ", m["description"], flags=re.I)} for m in mems))
            if beyond < SUBJECT_PAIR_MIN or overlap_key(a, b) in apart:
                continue
        out.append({"subject": subject, "notes": sorted(m["name"] for m in mems),
                    "closest": {"a": a, "b": b, "similarity": round(score, 2)}})
    out.sort(key=lambda g: (-len(g["notes"]), g["subject"]))
    return out


def format_review(report: dict) -> str:
    lines = [f"Memory health, {report['checked']}: {report['total']} memories, "
             f"{report['inbox']} waiting in the inbox. Needs the user: {report.get('needs_you', needs_you(report))}."]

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
    stale_rows, done = [], set()
    for s in report["stale"]:
        subject = s.get("subject", "")
        if not subject:
            stale_rows.append(f"{s['name']} ({s['type']}): {s['age_days']} days since its newest date; {s['why']}")
        elif subject not in done:
            done.add(subject)
            group = [x["name"] for x in report["stale"] if x.get("subject") == subject]
            stale_rows.append(f"{subject} ({len(group)} notes, ask once for all of them): {', '.join(group)}")
    section("NOTES THAT DISAGREE (ask the user which is right, then fix the other):",
            [f"{d['a']} <-> {d['b']}: {d['what']}" for d in report.get("disagreements", [])])
    section("POSSIBLY STALE (not urgent; ask only if the user wants to go through old notes):", stale_rows)
    tidied = report.get("tidied")
    section("NEAR-COPIES (the nightly tidy-up merges these by itself; do not raise them):" if tidied
            else "NEAR-COPIES (offer to merge them):",
            [f"{o['a']} <-> {o['b']} ({o.get('why') or 'similarity ' + str(o['similarity'])})"
             for o in report["possible_overlaps"]])
    section("NOT LISTED IN MEMORY.md" + (" (the nightly tidy-up lists these):" if tidied else ":"), report["not_in_index"])
    section("MEMORY.md POINTS TO MISSING FILES" + (" (the nightly tidy-up removes these lines):" if tidied else ":"),
            report["index_points_to_missing"])
    section("BROKEN [[LINKS]]" + (" (the nightly tidy-up undoes these):" if tidied else ":"), report["broken_links"])
    section("NO DESCRIPTION:", report["missing_description"])
    section("SUBJECTS SPREAD OVER SEVERAL NOTES " + ("(the nightly tidy-up merges those that are one topic; do not raise):"
                                                     if tidied else "(not urgent; not a fault in itself):"),
            [f"{g['subject']}: {len(g['notes'])} notes, closest pair {g['closest']['a']} + {g['closest']['b']}"
             for g in report.get("subjects", [])])
    if len(lines) == 1:
        lines.append("Nothing to fix.")
    return "\n".join(lines)
