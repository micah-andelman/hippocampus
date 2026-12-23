"""Optional remote mode: keep the cloud copy (the Cloudflare Worker in remote/) in step with the memory folder.

Nothing here runs unless the user has set remote mode up (<data folder>/remote.json):

    {"namespace_id": "<MEMORY_KV id>", "exclude": ["a-note-to-keep-local"], "allow": ["a-note-the-secret-check-held"]}

The cloud copy holds one memory folder. When each project has its own, the first sync writes the one it used into
remote.json as "memory_dir", and no other project's folder is uploaded after that.

`pull` brings down notes a cloud Claude app saved. One that cannot go straight into the memory folder (no
section given, or the same note changed on this computer too) waits in the approval inbox instead of being
skipped, so a cloud save is never silently lost. `push` uploads the notes and MEMORY.md, never transcripts,
and holds back any note that looks as if it contains a password, key or token.

It uses the user's own `wrangler` login, so there is no extra token to manage.
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

from . import index, programs, review, store
from .config import Paths, private_dir, shared_memory_dir

SOON_SECONDS = 8                  # how long an upload asked for by a save waits for more saves
SUMMARY_DAYS = 30                 # how far back uploaded session summaries go, when the user shares them
NOT_PLACED = "A cloud Claude app saved this without a section of MEMORY.md it could go under. Pick one and approve."
BOTH_CHANGED = ("Changed on this computer and in a cloud Claude app since the last sync. Approving replaces this "
                "computer's version (the old one is kept in the holding folder).")

_SECRETS = [
    ("an API key", re.compile(r"\b(?:sk|pk|rk)-(?:ant-|proj-|live-)?[A-Za-z0-9_-]{24,}|\b(?:sk|rk)_(?:live|test)_[A-Za-z0-9]{16,}")),
    ("a GitHub token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})")),
    ("a Slack token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}")),
    ("an AWS key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("a Google API key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("a private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("a sign-in token", re.compile(r"\beyJ[A-Za-z0-9_-]{16,}\.eyJ[A-Za-z0-9_-]{16,}")),
    ("a password or key", re.compile(
        # also as part of a setting's name: DB_PASSWORD=, client_secret:, SECRET_KEY=, "api_key": ...
        r"(?i)(?<![A-Za-z0-9])(?:password|passwd|passphrase|api[_ -]?key|secret|token)(?:_[A-Za-z0-9]+)*[\"']?\s*[:=]\s*[\"'`]?"
        r"(?=[^\s\"'`]*\d)(?=[^\s\"'`]*[A-Za-z])[^\s\"'`]{12,}")),
    ("a password", re.compile(r"(?i)\b(?:password|passphrase|passcode)\s+(?:is|was)\s+[\"'`]?(?=[^\s\"'`]*\d)(?=[^\s\"'`]*[A-Za-z])"
                              r"[^\s\"'`]{6,}")),
    ("a link with a password in it", re.compile(r"(?i)\b[a-z][a-z0-9+.-]*://[^\s/:@]*:(?!(?:password|pass|pwd)@)[^\s/@<>${}*]{3,}@")),
    ("a Social Security number", re.compile(r"(?<![\d-])(?!000|666|9)\d{3}-(?!00)\d{2}-(?!0000)\d{4}(?![\d-])")),
    ("a link with a key in it", re.compile(r"(?i)[?&](?:token|key|secret|sig|signature|auth|access_token)=[^&\s)]{16,}")),
]


def secret_reason(text: str) -> str:
    """What in a note looks like a secret ('' when nothing does). Deliberately narrow: it holds a note back
    from the cloud copy, so a false alarm costs the user a note the cloud apps cannot see."""
    for label, pattern in _SECRETS:
        if pattern.search(text):
            return label
    return ""


# ---------- settings and state ----------

def conf_file(paths: Paths) -> Path:
    return paths.data_dir / "remote.json"


def load_conf(paths: Paths) -> dict | None:
    """The remote settings, or None when remote mode has not been set up."""
    try:
        conf = json.loads(conf_file(paths).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return conf if isinstance(conf, dict) and conf.get("namespace_id") else None


def configured(paths: Paths) -> bool:
    return load_conf(paths) is not None


def _read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    draft = path.with_name(path.name + ".new")
    draft.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(draft, path)


def status_file(paths: Paths) -> Path:
    return paths.data_dir / "sync.json"


def status(paths: Paths) -> dict:
    """What the last sync did: {at, saved, queued, unplaced, conflicts, failed, held_back, pushed, pushed_at}."""
    return _read_json(status_file(paths))


def _note(paths: Paths, **changes) -> None:
    state = status(paths)
    state.update(changes)
    state["at"] = time.time()
    _write_json(status_file(paths), state)


def needs_attention(state: dict) -> list[str]:
    """Plain sentences for whatever in the last sync the user should look at."""
    out = []
    if state.get("failed"):
        out.append(f"{len(state['failed'])} cloud save(s) could not be brought down: " + "; ".join(state["failed"])[:300])
    if state.get("held_back"):
        names = ", ".join(f"{h['name']} (looks like it holds {h['why']})" for h in state["held_back"])
        out.append(f"Not uploaded: {names}")
    if state.get("error"):
        out.append(f"The last sync stopped: {state['error']}")
    return out


def _manifest_file(paths: Paths) -> Path:
    return paths.data_dir / "remote-pushed.json"


def _sha(text: str) -> str:
    return hashlib.sha256(store._plain_newlines(text).encode("utf-8")).hexdigest()


# ---------- the cloud store ----------

class Wrangler:
    """The memory namespace, through the user's own `npx wrangler` login."""

    def __init__(self, conf: dict):
        self.ns = conf["namespace_id"]
        here = Path(conf.get("wrangler_dir") or Path(__file__).resolve().parent.parent / "remote").expanduser()
        self.cwd = str(here) if here.is_absolute() and here.is_dir() else programs.safe_dir()    # never the open project

    def _run(self, *args: str) -> str:
        npx = programs.find("npx")
        if not npx:
            raise RuntimeError("npx was not found; install Node.js")
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        out = subprocess.run([npx, "--yes", "wrangler", "kv", "key", *args, "--namespace-id", self.ns, "--remote"],
                             cwd=self.cwd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                             timeout=180, stdin=subprocess.DEVNULL, creationflags=flags)
        if out.returncode != 0:
            raise RuntimeError(f"wrangler {args[0]} failed: {(out.stderr or out.stdout)[-600:].strip()}")
        return out.stdout

    def put(self, key: str, text: str) -> None:
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tmp:
            tmp.write(text)
        try:
            self._run("put", key, "--path", tmp.name)
        finally:
            os.unlink(tmp.name)

    def keys(self, prefix: str) -> list[str]:
        return [entry["name"] for entry in json.loads(self._run("list", "--prefix", prefix))]

    def get(self, key: str) -> str:
        return self._run("get", key, "--text")

    def delete(self, key: str) -> None:
        self._run("delete", key)


# ---------- pull: cloud saves come down ----------

def pull(paths: Paths, conf: dict, kv=None) -> dict:
    """Bring down what cloud apps saved. Every item ends up in the memory folder or the inbox, or is reported."""
    kv = kv or Wrangler(conf)
    pushed = _read_json(_manifest_file(paths)).get("files")       # None: never pushed, so nothing to compare
    result = {"saved": 0, "queued": 0, "unplaced": [], "conflicts": [], "failed": []}
    written = set()
    for key in kv.keys("inbox:"):
        try:
            item = json.loads(kv.get(key))
            name = str(item["name"])
            fields = (name, str(item["description"]), str(item["type"]), str(item["body"]))
            said = str(item.get("reason", "")).strip()
            slug = store.slugify(name)
            existing = store.find_memory(paths, slug)
            both = (existing is not None and pushed is not None and slug not in written
                    and pushed.get(existing["file"]) != _sha(existing["raw"]))
            if store.inbox_on(paths):        # the laptop's setting decides, as it does for local saves
                store.propose(paths, *fields, ("From a cloud Claude app. " + said).strip())
                result["queued"] += 1
            elif both:
                store.propose(paths, *fields, (BOTH_CHANGED + " " + said).strip())
                result["conflicts"].append(slug)
            else:
                try:
                    store.save(paths, *fields, section=str(item.get("section", "")))
                    result["saved"] += 1
                    written.add(slug)
                except ValueError as exc:
                    if "section" not in str(exc):
                        raise
                    store.propose(paths, *fields, (NOT_PLACED + " " + said).strip())
                    result["unplaced"].append(slug)
        except (ValueError, KeyError, TypeError, OSError) as exc:
            result["failed"].append(f"{key.split(':')[-1]}: {exc}"[:200])
            continue
        kv.delete(key)
    _note(paths, pulled_at=time.time(), **result)
    return result


# ---------- push: notes go up ----------

def bundle(paths: Paths, conf: dict) -> tuple[dict, list[dict]]:
    """What the cloud copy holds, and the notes held back because they look as if they contain a secret."""
    exclude = {e.lower().removesuffix(".md") for e in conf.get("exclude", [])}
    allow = {e.lower().removesuffix(".md") for e in conf.get("allow", [])}
    files, held = {}, []
    for p in sorted(paths.memory_dir.glob("*.md")):
        if p.name == "MEMORY.md" or not store.is_plain_file(p):
            continue
        text = store._read_text(p)
        names = {p.stem.lower(), store._split(text)[0].get("name", "").lower()}     # either may be what was written down
        if names & exclude:
            exclude.add(p.stem.lower())
            continue
        why = "" if names & allow else secret_reason(text)
        if why:
            held.append({"name": p.stem, "why": why})
            continue
        files[p.name] = text
    hidden = exclude | {h["name"].lower() for h in held}
    index_text = store.read_index(paths)
    if hidden:   # keep notes that are not uploaded out of the overview too
        index_text = "\n".join(l for l in index_text.splitlines() if not any(f"({h}.md)" in l.lower() for h in hidden))
    out = {"index": index_text, "files": files, "inbox": store.inbox_on(paths),
           "health": review.format_review(review.review(paths, leave_out=hidden)).split("\n", 1)[-1].strip()}
    from . import digest                                  # here, not at the top: digest imports patterns
    if digest.sharing(paths):
        # before 0.3.8 the nightly read summarised imported claude.ai chats too; those are never uploaded
        out["sessions"] = [row for row in digest.recent(paths, SUMMARY_DAYS) if row["project"] != "claude.ai"]
    return out, held


def push(paths: Paths, conf: dict, kv=None, force: bool = False) -> dict:
    """Upload the notes. Skipped when nothing has changed since the last upload."""
    try:
        left_out = paths.project and index.is_excluded(paths.memory_dir, index.load_exclusions(paths))
    except index.ExclusionError as exc:
        raise RuntimeError(str(exc)) from exc
    if left_out:
        raise RuntimeError("this project is on your exclude list, so its notes are not uploaded. Anything uploaded before "
                           "is still in the cloud copy; remote/README.md says how to erase it")
    kv = kv or Wrangler(conf)
    data, held = bundle(paths, conf)
    sums = {name: _sha(text) for name, text in data["files"].items()}
    whole = _sha(json.dumps(data, sort_keys=True, ensure_ascii=False))
    last = _read_json(_manifest_file(paths))
    result = {"pushed": len(sums), "held_back": held, "uploaded": False}
    if force or last.get("whole") != whole:
        data["pushed_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        kv.put("bundle", json.dumps(data, ensure_ascii=False))
        _write_json(_manifest_file(paths), {"whole": whole, "files": sums, "at": time.time()})
        result["uploaded"] = True
        _note(paths, pushed=len(sums), pushed_at=time.time(), held_back=held)
    else:
        _note(paths, held_back=held)
    return result


def _same_folder(a: Path, b: Path) -> bool:
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def _pinned(paths: Paths, conf: dict) -> Path | None:
    """The one memory folder the cloud copy holds, once it is settled."""
    folder = conf.get("memory_dir")
    return Path(folder).expanduser() if isinstance(folder, str) and folder else None


def _settle(paths: Paths, conf: dict) -> tuple[Paths, list[str]]:
    """The folder to sync: the one written in remote.json. Without one, and when each project has its own folder, this
    one is written there, so a later sync from another project cannot upload that project's notes in its place."""
    folder = _pinned(paths, conf)
    if folder:
        return replace(paths, memory_dir=folder), []
    if shared_memory_dir(data=paths.data_dir):
        return paths, []
    conf["memory_dir"] = os.path.abspath(paths.memory_dir)
    _write_json(conf_file(paths), conf)
    return paths, [f"the cloud copy holds this memory folder and no other: {paths.memory_dir} (\"memory_dir\" in "
                   f"{conf_file(paths).name} changes it)"]


def sync(paths: Paths, what: str = "both", kv=None, force: bool = False) -> tuple[int, list[str]]:
    """Run a sync. Returns (exit code, lines to print). The code is 1 when anything needs the user's attention,
    so a scheduled task shows it as failed instead of logging success over a problem."""
    conf = load_conf(paths)
    if conf is None:
        return 2, [f"Remote mode is not set up: {conf_file(paths)} needs {{\"namespace_id\": \"...\"}}. "
                   "See remote/README.md."]
    lines, bad = [], False
    try:
        paths, lines = _settle(paths, conf)
        kv = kv or Wrangler(conf)
        if what in ("pull", "both"):
            got = pull(paths, conf, kv)
            lines.append(f"pulled {got['saved']} saved, {got['queued'] + len(got['unplaced']) + len(got['conflicts'])} "
                         "queued for approval")
            if got["unplaced"]:
                lines.append("waiting in the inbox for a section: " + ", ".join(got["unplaced"]))
            if got["conflicts"]:
                lines.append("changed in both places, waiting in the inbox: " + ", ".join(got["conflicts"]))
            for failure in got["failed"]:
                lines.append(f"FAILED {failure}")
            bad = bad or bool(got["failed"])
        if what in ("push", "both"):
            sent = push(paths, conf, kv, force)
            lines.append(f"pushed {sent['pushed']} notes" if sent["uploaded"] else "nothing changed, no upload")
            for h in sent["held_back"]:
                lines.append(f"HELD BACK {h['name']}: looks like it holds {h['why']} (add it to \"allow\" in "
                             f"{conf_file(paths).name} if that is wrong)")
            bad = bad or bool(sent["held_back"])
        _note(paths, error="")
    except (RuntimeError, OSError, subprocess.TimeoutExpired, ValueError) as exc:
        _note(paths, error=str(exc)[:300])
        return 1, lines + [f"FAILED {exc}"]
    return (1 if bad else 0), lines


# ---------- upload soon after a save ----------

def _wanted_file(paths: Paths) -> Path:
    return paths.data_dir / "push-wanted"


def request_push(paths: Paths) -> bool:
    """After a save: start a short-lived upload so the cloud apps see it within seconds, not at the next
    scheduled sync. Does nothing unless remote mode is set up (and `"push_on_save": false` turns it off)."""
    conf = load_conf(paths)
    if conf is None or conf.get("push_on_save", True) is False:
        return False
    folder = _pinned(paths, conf)
    if folder is None:                    # one shared folder; with one for each project, the first sync settles which
        folder = shared_memory_dir(data=paths.data_dir)
        if folder is None or not _same_folder(folder, paths.memory_dir):
            return False
    flags = (subprocess.CREATE_NO_WINDOW | subprocess.DETACHED_PROCESS) if os.name == "nt" else 0
    try:
        subprocess.Popen([sys.executable, "-E", "-X", "utf8", str(Path(__file__).resolve().with_name("launch.py")),
                          "--memory-dir", os.path.abspath(folder),
                          "sync", "push", "--soon"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, creationflags=flags, start_new_session=os.name != "nt",
                         cwd=programs.safe_dir())
        return True
    except OSError:
        return False


def push_soon(paths: Paths, wait: float = SOON_SECONDS, kv=None) -> int:
    """Wait a moment, then upload, unless a later save has started an upload of its own (it will carry this one)."""
    mine = f"{time.time()}-{os.getpid()}"
    private_dir(paths.data_dir)
    _wanted_file(paths).write_text(mine, encoding="utf-8")
    time.sleep(wait)
    try:
        if _wanted_file(paths).read_text(encoding="utf-8") != mine:
            return 0
    except OSError:
        pass
    return sync(paths, "push", kv)[0]
