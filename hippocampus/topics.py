"""One subject, one note: find saved notes that look like the same subject as a new one.

A save of a new note is held back when an existing note seems to cover the same subject (an exam's prep, a
project, a course), so the detail is folded into that note instead of starting a near-copy beside it. The test is
cheap and keyword-based, and errs toward asking: Claude, not this code, decides whether it really is the same
subject, and can save it as a separate note after all.
"""
import math
import re

from .search import tokens

# Words that say when or how, not what: they make notes look alike without being about the same thing.
_NOISE = re.compile(r"^(\d+|20\d\d|(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\d*|"
                    r"(mon|tue|wed|thu|fri|sat|sun)[a-z]*|today|tonight|morning|night|update[ds]?|status|"
                    r"notes?|new|old|latest|info|details?|misc|general|user|rule|rules)$")
# Lead words that start rules ("ask-before-...", "verify-...") rather than name a subject.
_NOT_SUBJECTS = set("ask always never no not dont do use check verify keep avoid prefer how what why when where "
                    "claude assistant my me about".split())
NAME_SHARE = 0.5          # share of the new name's weight that an old name also has
ALL_SHARE = 0.45          # share of the smaller note's name + description weight the two have in common
MAX_SHOWN = 4


def _words(text: str) -> set[str]:
    return {w for w in tokens(text) if not _NOISE.match(w)}


def _name_words(name: str) -> list[str]:
    return [w for w in tokens(name.replace("-", " ")) if not _NOISE.match(w)]


def subject_of(name: str) -> str:
    """The subject a note's name leads with ('chem101' for chem101-final-prep), or '' when it leads with a rule word."""
    lead = (re.findall(r"[^\W_]+", name.lower()) or [""])[0]
    if len(lead) <= 2 or lead in _NOT_SUBJECTS or _NOISE.match(lead):
        return ""
    return lead


def related(name: str, description: str, memories: list[dict]) -> list[dict]:
    """Existing notes that look like the same subject as a note called `name`, best first.

    Each is {name, description, why}. Two signals, either is enough:
    - the names lead with the same uncommon word (chem101-..., garden-...): that word is usually the subject;
    - most of the weight of their words is shared, rare words counting for more than common ones.
    """
    own = name.lower()
    others = [m for m in memories if m["name"].lower() != own and m["path"].stem.lower() != own]
    if not others:
        return []
    heads = {m["name"]: _name_words(m["name"]) for m in others}
    words = {m["name"]: set(heads[m["name"]]) | _words(m["description"]) for m in others}
    new_head = _name_words(name)
    new_words = set(new_head) | _words(description)
    count = len(others) + 1
    seen: dict[str, int] = {}
    for bag in list(words.values()) + [new_words]:
        for w in bag:
            seen[w] = seen.get(w, 0) + 1
    idf = {w: math.log((count + 1) / (n + 0.5)) for w, n in seen.items()}
    weight = lambda bag: sum(idf.get(w, 0.0) for w in bag)
    lead_limit = max(3, count // 5)            # a lead word in at most a fifth of the notes is a subject, not a habit

    found = []
    for m in others:
        head = heads[m["name"]]
        why, score = "", 0.0
        lead = new_head[0] if new_head else ""
        if (head and lead == head[0] and len(lead) > 2 and lead not in _NOT_SUBJECTS
                and seen.get(lead, 0) <= lead_limit):
            why, score = f"both names start with '{new_head[0]}'", 1.0
        share_name = weight(set(new_head) & set(head)) / (weight(set(new_head)) or 1)
        share_all = weight(new_words & words[m["name"]]) / (min(weight(new_words), weight(words[m["name"]])) or 1)
        if not why and (share_name >= NAME_SHARE or share_all >= ALL_SHARE):
            why = "similar name" if share_name >= NAME_SHARE else "similar description"
        if why:
            found.append({"name": m["name"], "description": m["description"], "why": why,
                          "score": score + max(share_name, share_all)})
    found.sort(key=lambda f: -f["score"])
    return [{k: f[k] for k in ("name", "description", "why")} for f in found[:MAX_SHOWN]]


def hold_message(name: str, matches: list[dict]) -> str:
    """What memory_save answers when it holds a new note back."""
    rows = "\n".join(f"- {m['name']}: {m['description'][:160]} ({m['why']})" for m in matches)
    return (f"Not saved yet: '{name}' looks like the same subject as a note that already exists, and Hippocampus keeps "
            f"one note per subject (all of one exam's prep in one note, all of one project in one note).\n{rows}\n"
            "If it belongs with one of these: memory_read that note, work the new detail into it (replace lines it "
            "makes out of date, keep what still holds, put dated progress as dated lines), and memory_save it under "
            "that note's name. If it really is a different subject, call memory_save again with new_topic: true.")
