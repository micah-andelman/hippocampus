# Hippocampus

A local tool that lets people see, search and review what Claude Code remembers about them.

- Python: standard library only, on purpose: no install step can fail and nothing phones home. Do not add dependencies.
- Browser: no build step and no CDN. The one library is three.js, copied unchanged into `hippocampus/vendor` (see `VERSION.txt` there). `brain3d.js` is the GPU layer (surface, glow, links); `app.js` does everything else and must still draw a plain brain when WebGL is missing (`/?plain` forces that). The brain shape is `hippocampus/brain.bin`, a packed copy of FreeSurfer fsaverage5 made by `tools/make_brain.py` (credit in `vendor/NOTICE-brain.txt`).
- `remote/` is optional remote mode, only for Claude Duet and claude.ai (Cloudflare Worker, TypeScript + npm, see `remote/README.md`). It is the one exception to standard-library-only, because it runs on Cloudflare, not the user's machine. It serves memories only (never transcripts). Its `memory_save` follows the local inbox setting, which `sync.py push` uploads with the notes: off, the note is served at once; on, it is held for approval. It can never delete. Docs must keep "nothing is sent anywhere" as the default and describe remote mode as opt-in. `remote/sync.py` (stdlib) uploads notes and brings cloud saves down (`store.save`, or `store.propose` with the inbox on) with the user's own wrangler login; real ids live in the git-ignored `remote/wrangler.toml` and `~/.hippocampus/remote.json`.
- Entry points: `python run.py <command>` from a clone, or the `hippocampus` command once installed.
- Tests: `python -X utf8 -m unittest discover -s tests`. They use temp folders and never touch real memory. CI runs them on Linux, macOS and Windows.
- Layout: `hippocampus/config.py` finds the memory folder, `store.py` reads and writes memory files, `index.py` + `search.py` are the SQLite full-text index, `review.py` is the health check, `setup.py` is `setup` and `doctor`, `server.py` is the MCP server, `web.py` + `page.html` + `app.js` + `brain3d.js` + `style.css` are the app, `demo.py` is the made-up data.
- Never delete a user's memory file, except through `store.delete`, which only the app's two-step Delete calls (`/api/delete-check` hands out a five-minute token; `/api/delete` needs it, for an unchanged file). Do not expose deleting to the MCP tools. Rejected proposals and replaced memories are moved to holding folders under the data folder.
- No hooks and no background process. Claude saves memories through the `memory_save` tool, which by default writes them straight into the memory folder and `MEMORY.md`; with the opt-in inbox (`hippocampus inbox on`) they wait in `_inbox` until the user approves them in the app.
- The demo data in `demo.py` is fictional. Keep real people and real paths out of the repo, including in tests and screenshots.
- Claude Code's memory and transcript file formats are not a published standard. Parse them tolerantly: skip what you do not recognise instead of failing.
- The index is rebuildable. If its layout changes, bump `SCHEMA` in `index.py` and it rebuilds itself.
- `python tools/bench.py` measures indexing and search speed; `python tools/smoke.py hippocampus serve` checks an installed server answers.
- Check interface changes in a browser (`python run.py demo`) before calling them done.
