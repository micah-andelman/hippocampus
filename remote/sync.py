"""Sync the local memory folder with a Hippocampus remote (Cloudflare Worker).

    python remote/sync.py push    upload the memory notes and MEMORY.md (never session transcripts)
    python remote/sync.py pull    write notes saved through the remote into the memory folder (or the _inbox,
                                  if the approval inbox is turned on)
    python remote/sync.py         both

Uses your own `wrangler` login (npx wrangler login), so no extra token is needed. Settings live outside the
repo in <data folder>/remote.json:

    {"namespace_id": "<MEMORY_KV id>", "exclude": ["a-note-to-keep-local"]}
"""
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hippocampus import store                      # noqa: E402
from hippocampus.config import load_paths          # noqa: E402

NPX = "npx.cmd" if os.name == "nt" else "npx"
HERE = Path(__file__).resolve().parent


def wrangler(*args: str) -> str:
    out = subprocess.run([NPX, "--yes", "wrangler", *args], cwd=HERE, capture_output=True, text=True,
                         encoding="utf-8", errors="replace", timeout=180)
    if out.returncode != 0:
        raise RuntimeError(f"wrangler {' '.join(args[:3])} failed:\n{out.stderr[-1500:] or out.stdout[-1500:]}")
    return out.stdout


def settings(paths) -> dict:
    f = paths.data_dir / "remote.json"
    try:
        conf = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        sys.exit(f"No remote settings. Create {f} with {{\"namespace_id\": \"...\"}}.")
    if not conf.get("namespace_id"):
        sys.exit(f"{f} has no namespace_id.")
    return conf


def push(paths, conf) -> None:
    exclude = {e.lower().removesuffix(".md") for e in conf.get("exclude", [])}
    files = {}
    for p in sorted(paths.memory_dir.glob("*.md")):
        if p.name == "MEMORY.md" or not store.is_plain_file(p) or p.stem.lower() in exclude:
            continue
        files[p.name] = p.read_text(encoding="utf-8", errors="replace")
    index = store.read_index(paths)
    if exclude:   # keep excluded notes out of the overview too
        index = "\n".join(l for l in index.splitlines() if not any(f"({e}.md)" in l.lower() for e in exclude))
    bundle = {"pushed_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "index": index, "files": files,
              "inbox": store.inbox_on(paths)}
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tmp:
        json.dump(bundle, tmp, ensure_ascii=False)
    try:
        wrangler("kv", "key", "put", "bundle", "--path", tmp.name, "--namespace-id", conf["namespace_id"], "--remote")
    finally:
        os.unlink(tmp.name)
    print(f"pushed {len(files)} notes")


def pull(paths, conf) -> None:
    ns = conf["namespace_id"]
    keys = json.loads(wrangler("kv", "key", "list", "--prefix", "inbox:", "--namespace-id", ns, "--remote"))
    saved = queued = 0
    for entry in keys:
        key = entry["name"]
        raw = wrangler("kv", "key", "get", key, "--namespace-id", ns, "--remote", "--text")
        try:
            item = json.loads(raw)
            fields = (item["name"], item["description"], item["type"], item["body"])
            if store.inbox_on(paths):        # the laptop's setting decides, as it does for local saves
                reason = ("From a cloud Claude app. " + item.get("reason", "")).strip()
                store.propose(paths, *fields, reason)
                queued += 1
            else:
                store.save(paths, *fields, section=item.get("section", ""))
                saved += 1
        except (ValueError, KeyError, TypeError, OSError) as exc:
            print(f"skipped {key}: {exc}")
            continue
        wrangler("kv", "key", "delete", key, "--namespace-id", ns, "--remote")
    print(f"pulled {saved} saved, {queued} queued for approval")


def main() -> None:
    paths = load_paths()
    conf = settings(paths)
    what = sys.argv[1] if len(sys.argv) > 1 else "both"
    if what in ("pull", "both"):
        pull(paths, conf)
    if what in ("push", "both"):
        push(paths, conf)


if __name__ == "__main__":
    main()
