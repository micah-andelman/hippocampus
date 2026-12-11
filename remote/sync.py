"""Sync the local memory folder with a Hippocampus remote (Cloudflare Worker).

    python remote/sync.py push    upload the memory notes and MEMORY.md (never session transcripts)
    python remote/sync.py pull    write notes saved through the remote into the memory folder (or the inbox)
    python remote/sync.py         both

The same as `hippocampus sync`; the work is in hippocampus/cloud.py. It uses your own `wrangler` login
(npx wrangler login), so no extra token is needed. Settings live outside the repo in <data folder>/remote.json:

    {"namespace_id": "<MEMORY_KV id>", "exclude": ["a-note-to-keep-local"]}

It exits with 1 when something needs your attention (a cloud save that could not be brought down, a note held
back because it looks like it contains a secret), so a scheduled task shows the problem.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hippocampus.__main__ import main              # noqa: E402

if __name__ == "__main__":
    sys.exit(main(["sync", *sys.argv[1:]]))
