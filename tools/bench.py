"""Measure indexing and search speed on a made-up history: python tools/bench.py [sessions] [messages each]"""
import json
import random
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from hippocampus import index, search  # noqa: E402
from hippocampus.config import Paths  # noqa: E402

WORDS = ("sensor logger housing budget deploy server review thesis figure solder board firmware battery "
         "calibration salinity pipeline backup script dataset plot grant draft deadline meeting schema "
         "migration cache token route layout button colour test failure retry timeout queue worker "
         "invoice report chapter outline survey sample tide buoy antenna voltage resistor header").split()


def build(root: Path, sessions: int, messages: int) -> Paths:
    rng = random.Random(7)
    paths = Paths(memory_dir=root / "memory", projects_dir=root / "projects", data_dir=root / "data")
    paths.memory_dir.mkdir(parents=True)
    for s in range(sessions):
        folder = paths.projects_dir / f"-home-sam-project-{s % 40}"
        folder.mkdir(parents=True, exist_ok=True)
        with open(folder / f"{s:08d}-0000-4000-8000-000000000000.jsonl", "w", encoding="utf-8") as out:
            for m in range(messages):
                role = "user" if m % 2 == 0 else "assistant"
                text = " ".join(rng.choice(WORDS) for _ in range(rng.randint(20, 400)))
                out.write(json.dumps({
                    "type": role, "cwd": f"/home/sam/project-{s % 40}",
                    "timestamp": f"2026-{1 + s % 12:02d}-{1 + m % 28:02d}T10:00:00Z",
                    "message": {"role": role, "content": text}}) + "\n")
    return paths


def main() -> None:
    sessions = int(sys.argv[1]) if len(sys.argv) > 1 else 1000
    messages = int(sys.argv[2]) if len(sys.argv) > 2 else 60
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        paths = build(Path(tmp), sessions, messages)
        size = sum(p.stat().st_size for p in paths.projects_dir.glob("*/*.jsonl")) / 1e6
        db = index.connect(paths)
        start = time.perf_counter()
        result = index.refresh_sessions(paths, db)
        first = time.perf_counter() - start
        start = time.perf_counter()
        index.refresh_sessions(paths, db)
        again = time.perf_counter() - start
        some = sorted(paths.projects_dir.glob("*/*.jsonl"))[:: max(1, sessions // 50)]
        for path in some:                                   # 50 sessions get one more message
            with open(path, "a", encoding="utf-8") as out:
                out.write(json.dumps({"type": "user", "message": {"role": "user", "content": "one more heron"}}) + "\n")
        start = time.perf_counter()
        index.refresh_sessions(paths, db)
        touched = time.perf_counter() - start
        queries = ["salinity calibration", "deploy server timeout", "thesis figure colour", "heron", "grant budget draft"]
        start = time.perf_counter()
        for query in queries * 4:
            search.search(db, query, "sessions")
        find = (time.perf_counter() - start) / (len(queries) * 4)
        start = time.perf_counter()
        for path in some[:20]:
            search.session_excerpt(db, path.stem, 10)
        read = (time.perf_counter() - start) / 20
        db.close()
        print(f"{sessions} sessions x {messages} messages, {size:.0f} MB of transcripts")
        print(f"  first index:          {first:6.1f} s  ({result['rows_added']} rows)")
        print(f"  refresh, no changes:  {again:6.2f} s")
        print(f"  refresh, {len(some)} changed:  {touched:6.2f} s")
        print(f"  one search:           {find * 1000:6.0f} ms")
        print(f"  read one session:     {read * 1000:6.0f} ms")
        print(f"  index size:           {paths.db_file.stat().st_size / 1e6:6.0f} MB")


if __name__ == "__main__":
    main()
