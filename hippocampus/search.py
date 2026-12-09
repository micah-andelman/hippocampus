"""Ranked keyword search over the index (word-stemmed, best matches first)."""
import re

STOPWORDS = set("""a an and are as at be but by did do does for from had has have how i if in is it its me my
of on or our so that the their them then there these they this to was we were what when where which who why
will with you your about can could would should""".split())


def tokens(query: str) -> list[str]:
    words = re.findall(r"[^\W_]+", query.lower())
    kept = [w for w in words if w not in STOPWORDS and len(w) > 1]
    return kept or words


def _match(words: list[str], joiner: str) -> str:
    return joiner.join(f'"{w}"' for w in words)


def _run(db, match: str, kind: str, limit: int, project: str, since: str, exact_project: str = "") -> list[dict]:
    sql = ("SELECT kind, ref, idx, role, ts, project, title, "
           "snippet(fts, 1, '[', ']', ' … ', 28), bm25(fts, 5.0, 1.0) AS score "
           "FROM fts WHERE fts MATCH ? AND kind = ?")
    args = [match, kind]
    if exact_project:
        sql += " AND project = ?"
        args.append(exact_project)
    if project:
        sql += " AND project LIKE ?"
        args.append(f"%{project}%")
    if since:
        sql += " AND ts >= ?"
        args.append(since)
    sql += " ORDER BY score LIMIT ?"
    args.append(limit)
    keys = ("kind", "ref", "idx", "role", "ts", "project", "title", "snippet", "score")
    return [dict(zip(keys, row)) for row in db.execute(sql, args).fetchall()]


def search(db, query: str, scope: str = "all", limit: int = 8, project: str = "", since: str = "",
           vault: str = "") -> dict:
    """Return {'memories': [...], 'sessions': [...]}.

    Tries to match every word first; if that finds too little, tops up with
    results that match any of the words.
    """
    words = tokens(query)
    out = {"memories": [], "sessions": []}
    if not words:
        return out
    wanted = {"all": ("memory", "session"), "memories": ("memory",), "sessions": ("session",)}.get(scope)
    if wanted is None:
        raise ValueError("scope must be all, memories or sessions")

    for kind in wanted:
        per_session_cap = 2
        fetch = limit if kind == "memory" else limit * 6
        only = vault if kind == "memory" else ""
        hits = _run(db, _match(words, " AND "), kind, fetch,
                    project if kind == "session" else "", since if kind == "session" else "", only)
        if len(hits) < limit and len(words) > 1:
            seen = {(h["ref"], h["idx"]) for h in hits}
            extra = _run(db, _match(words, " OR "), kind, fetch,
                         project if kind == "session" else "", since if kind == "session" else "", only)
            hits += [h for h in extra if (h["ref"], h["idx"]) not in seen]
        if kind == "session":            # don't let one long session fill the whole list
            counts, spread = {}, []
            for hit in hits:
                counts[hit["ref"]] = counts.get(hit["ref"], 0) + 1
                if counts[hit["ref"]] <= per_session_cap:
                    spread.append(hit)
            hits = spread
        out["memories" if kind == "memory" else "sessions"] = hits[:limit]
    return out


def session_excerpt(db, session_id: str, around: int = 0, window: int = 6) -> list[dict]:
    """Messages of one session near message number `around` (window = how many each side)."""
    rows = db.execute(
        "SELECT idx, role, ts, text, title, project FROM fts WHERE kind='session' AND ref=? "
        "AND idx BETWEEN ? AND ? ORDER BY idx, rowid",
        (session_id, max(0, around - window), around + window)).fetchall()
    merged: dict[int, dict] = {}
    for idx, role, ts, text, title, project in rows:
        if idx in merged:
            merged[idx]["text"] += text
        else:
            merged[idx] = {"idx": idx, "role": role, "ts": ts, "text": text, "title": title, "project": project}
    return list(merged.values())


def memory_name(ref: str) -> str:
    """'memory:<folder>:<file stem>' -> '<file stem>'"""
    return ref.rsplit(":", 1)[-1]


def format_results(results: dict, query: str) -> str:
    lines = []
    if results["memories"]:
        lines.append("MEMORIES (saved facts; open one with memory_read)")
        for n, hit in enumerate(results["memories"], 1):
            name = memory_name(hit["ref"])
            lines.append(f"{n}. {name} [{hit['role'] or 'memory'}, file changed {hit['ts']}]")
            lines.append(f"   {hit['snippet'].strip()}")
    if results["sessions"]:
        if lines:
            lines.append("")
        lines.append("PAST SESSIONS (what was said at the time; may be out of date; "
                     "read around a hit with session_read)")
        for n, hit in enumerate(results["sessions"], 1):
            title = f' "{hit["title"]}"' if hit["title"] else ""
            lines.append(f"{n}. {hit['ts'][:10]} · {hit['project']}{title} · "
                         f"session {hit['ref']} message {hit['idx']} ({hit['role']})")
            lines.append(f"   {' '.join(hit['snippet'].split())}")
    if not lines:
        return f"No matches for: {query}. Try different or fewer words."
    return "\n".join(lines)
