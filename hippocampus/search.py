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


def _run(db, match: str, kind: str, limit: int, project: str, since: str, exact_project: str = "",
         marks: tuple[str, str] = ("[", "]")) -> list[dict]:
    table = "notes" if kind == "memory" else "fts"       # one table each, so no filter on kind is needed
    sql = (f"SELECT kind, ref, idx, role, ts, project, title, "
           f"snippet({table}, 1, ?, ?, ' … ', 28), bm25({table}, 5.0, 1.0) AS score "
           f"FROM {table} WHERE {table} MATCH ?")
    args = [*marks, match]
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
           vault: str = "", marks: tuple[str, str] = ("[", "]")) -> dict:
    """Return {'memories': [...], 'sessions': [...]}.

    Tries to match every word first; if that finds too little, tops up with
    results that match any of the words. `marks` go either side of each matched
    word in a snippet.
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
                    project if kind == "session" else "", since if kind == "session" else "", only, marks)
        if len(hits) < limit and len(words) > 1:
            seen = {(h["ref"], h["idx"]) for h in hits}
            extra = _run(db, _match(words, " OR "), kind, fetch,
                         project if kind == "session" else "", since if kind == "session" else "", only, marks)
            hits += [h for h in extra if (h["ref"], h["idx"]) not in seen]
        if len(hits) < limit:            # still short: words that only start the same ("deploy" finds "deployment")
            starts = " OR ".join(f'"{w}"*' for w in words if len(w) >= 4)
            if starts:
                seen = {(h["ref"], h["idx"]) for h in hits}
                extra = _run(db, starts, kind, fetch, project if kind == "session" else "",
                             since if kind == "session" else "", only, marks)
                hits += [h for h in extra if (h["ref"], h["idx"]) not in seen]
        if kind == "session":            # don't let one long session fill the whole list
            counts, spread, shown = {}, [], set()
            for hit in hits:
                if (hit["ref"], hit["idx"], hit["snippet"]) in shown:      # the same transcript kept twice
                    continue
                shown.add((hit["ref"], hit["idx"], hit["snippet"]))
                counts[hit["ref"]] = counts.get(hit["ref"], 0) + 1
                if counts[hit["ref"]] <= per_session_cap:
                    spread.append(hit)
            hits = spread
        out["memories" if kind == "memory" else "sessions"] = hits[:limit]
    return out


def session_excerpt(db, session_id: str, around: int = 0, window: int = 6) -> list[dict]:
    """Messages of one session near message number `around` (window = how many each side)."""
    if session_id.startswith("memory:"):
        return []
    rows = db.execute(
        "SELECT idx, role, ts, text, title, project FROM fts WHERE rowid IN "
        "(SELECT id FROM rows WHERE ref=? AND idx BETWEEN ? AND ? "
        " AND src=(SELECT min(src) FROM rows WHERE ref=?)) ORDER BY idx, rowid",     # one copy of the file
        (session_id, max(0, around - window), around + window, session_id)).fetchall()
    merged: dict[int, dict] = {}
    for idx, role, ts, text, title, project in rows:
        if idx in merged:
            merged[idx]["text"] += text
        else:
            merged[idx] = {"idx": idx, "role": role, "ts": ts, "text": text, "title": title, "project": project}
    return list(merged.values())


PAGE = 20                         # a page of a session is this many messages on each side of its middle


def session_page(db, session_id: str, start: int = 0) -> dict | None:
    """One session as the app shows it: up to 2 * PAGE + 1 messages from number `start` on. None when it has none.
    The caller asks index.may_read first."""
    total = db.execute("SELECT max(idx) + 1 FROM rows WHERE ref=? AND src=(SELECT min(src) FROM rows WHERE ref=?)",
                       (session_id, session_id)).fetchone()[0]
    if not total:
        return None
    start = max(0, min(start, total - 1))
    rows = session_excerpt(db, session_id, start + PAGE, PAGE)
    return {"total": total, "messages_a_page": 2 * PAGE + 1, "title": rows[0]["title"] if rows else "", "project": rows[0]["project"] if rows else "",
            "messages": [{k: row[k] for k in ("idx", "role", "ts", "text")} for row in rows]}


def add_related(results: dict, memories: list[dict], most: int = 4) -> dict:
    """Give each memory hit the notes it links to and the notes that link to it (`[[name]]`), so a search that
    lands on one note also points at its neighbours. `memories` is store.list_memories()."""
    by_stem = {m["path"].stem: m for m in memories}
    names = {m["name"]: m["path"].stem for m in memories} | {stem: stem for stem in by_stem}
    found = {memory_name(h["ref"]) for h in results["memories"]}
    for hit in results["memories"]:
        stem = memory_name(hit["ref"])
        me = by_stem.get(stem)
        if not me:
            continue
        out = [names[l] for l in me["links"] if l in names]
        out += [m["path"].stem for m in memories if m is not me and (me["name"] in m["links"] or stem in m["links"])]
        hit["related"] = [n for n in dict.fromkeys(out) if n != stem and n not in found][:most]
    return results


def memory_name(ref: str) -> str:
    """'memory:<folder>:<file stem>' -> '<file stem>'"""
    return ref.rsplit(":", 1)[-1]


def format_results(results: dict, query: str) -> str:
    lines = []
    if results["memories"]:
        lines.append("MEMORIES (saved facts; open one with memory_read)")
        for n, hit in enumerate(results["memories"], 1):
            name = memory_name(hit["ref"])
            changed = f", file changed {hit['ts']}" if hit.get("ts") else ""
            lines.append(f"{n}. {name} [{hit.get('role') or 'memory'}{changed}]")
            lines.append(f"   {(hit.get('snippet') or '').strip()}")
            if hit.get("related"):
                lines.append(f"   linked notes: {', '.join(hit['related'])}")
    if results["sessions"]:
        if lines:
            lines.append("")
        lines.append("PAST SESSIONS (what was said at the time; may be out of date; "
                     "read around a hit with session_read)")
        for n, hit in enumerate(results["sessions"], 1):
            title = f' "{hit["title"]}"' if hit.get("title") else ""
            when = str(hit.get("ts") or "")[:10] or "undated"
            lines.append(f"{n}. {when} · {hit.get('project') or ''}{title} · "
                         f"session {hit['ref']} message {hit['idx']} ({hit.get('role') or ''})")
            lines.append(f"   {' '.join(str(hit.get('snippet') or '').split())}")
    if not lines:
        return f"No matches for: {query}. Try different or fewer words."
    return "\n".join(lines)
