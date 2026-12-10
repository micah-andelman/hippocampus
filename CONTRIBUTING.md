# Contributing

Bug reports and small, focused pull requests are welcome.

## Running it from a clone

```
git clone https://github.com/micah-andelman/hippocampus
cd hippocampus
python run.py demo          # the app on made-up data
python -m unittest discover -s tests
```

There is nothing to install. The tests use temporary folders and never touch
real memories. They run on Linux, macOS and Windows for every push.

## The rules

- **Standard library only at run time.** No runtime dependencies, so nothing extra can fail to install and nothing phones home. (Building the package uses setuptools, as usual.) This is the point of the project, not an oversight.
- **One browser library, kept in the repository.** The brain is drawn with three.js. The files in `hippocampus/vendor` are copied unchanged from the `three` package on npm (see `vendor/VERSION.txt`), and the page loads them from the app itself, never from a CDN. There is no build step for the front end, and `app.js` must keep working without WebGL (open `/?plain` to check).
- **Never delete a user's memory file.** Move it to a holding folder. The one exception is the app's two-step Delete, which the user starts and confirms; keep it out of the MCP tools.
- **No hooks, no background process.** Claude saves memories through the tools as it works; `/hippoignore` and the opt-in inbox are the user's controls over that.
- **No real people or paths in the repository.** Demo data, tests and screenshots use the made-up persona in `hippocampus/demo.py`.
- **Parse tolerantly.** Claude Code's file formats are not a published standard. Skip what you do not recognise; do not fail.
- **A test with every fix.** If it was worth fixing, it is worth keeping fixed.
- **Check interface changes in a browser** with `python run.py demo` before calling them done.

## Where things are

| File | What it holds |
|---|---|
| `hippocampus/config.py` | finding the memory folder |
| `hippocampus/store.py` | reading and writing memory files and `MEMORY.md` |
| `hippocampus/index.py`, `search.py` | the full-text index |
| `hippocampus/review.py` | the health report |
| `hippocampus/server.py` | the tools Claude calls (MCP over stdio) |
| `hippocampus/setup.py` | `setup` and `doctor` |
| `hippocampus/web.py`, `page.html`, `app.js`, `style.css` | the app |
| `hippocampus/brain3d.js`, `brain.bin`, `vendor/` | the 3D drawing of the brain, its surface, and three.js |
| `hippocampus/demo.py` | the made-up data |
| `tools/bench.py`, `tools/smoke.py` | speed measurement; a check that an installed server answers |
| `tools/make_brain.py`, `make_icon.py`, `make_banner.py` | how `brain.bin`, the icons and the README banner were made |
| `tools/make_demo_site.py` | the app and the demo data as plain files, for a read-only demo on any static host |

If the index layout changes, bump `SCHEMA` in `index.py` and every index
rebuilds itself.

## Reporting bugs

Include the output of `hippocampus doctor`, your system, and the steps. Leave
out memory and session text. For security problems, see [SECURITY.md](SECURITY.md).
