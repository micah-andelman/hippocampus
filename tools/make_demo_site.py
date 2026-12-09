"""Write the app and the demo data as plain files, for a read-only demo on any static host.

    python tools/make_demo_site.py out-folder

The folder holds the page, its scripts, the brain surface with its licence files, and `state.json`: what the app's
server would answer for the made-up person in `hippocampus/demo.py`. A small script, `demo-shim.js`, answers the
page's requests from that file, so nothing runs behind it and nothing can be changed. Only the demo data goes in:
this never reads a real memory folder.
"""
import json
import shutil
import sys
import tempfile
import threading
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from hippocampus import demo  # noqa: E402
from hippocampus.web import make_server  # noqa: E402

APP = ROOT / "hippocampus"
FILES = ["app.js", "brain3d.js", "brain.bin", "style.css"]

HEADERS = """/*
  X-Content-Type-Options: nosniff
  Referrer-Policy: no-referrer
  X-Frame-Options: DENY
  Content-Security-Policy: default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'
"""

SHIM = r"""/* Hosted demo: there is no Hippocampus server behind this page, so its requests are answered here. Read-only. */
(() => {
  const real = window.fetch.bind(window);
  const json = (body, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
  let state = null;
  // the made-up dates were written relative to the day this was built; move them along so the demo never looks stale
  const load = async () => {
    const text = await (await real('/state.json')).text(), built = JSON.parse(text).built;
    const days = Math.max(0, Math.floor((Date.now() - new Date(built + 'T00:00:00').getTime()) / 864e5));
    const later = (iso) => { const d = new Date(iso + 'T12:00:00Z'); d.setUTCDate(d.getUTCDate() + days); return d.toISOString().slice(0, 10); };
    return JSON.parse(text.replace(/\b\d{4}-\d{2}-\d{2}\b/g, later));
  };
  window.fetch = async (input, init = {}) => {
    const url = new URL(typeof input === 'string' ? input : input.url, location.href);
    if (!url.pathname.startsWith('/api/')) return real(input, init);
    if ((init.method || 'GET') !== 'GET') return json({ error: 'This is a read-only demo. Install Hippocampus to approve, reject and edit your own memories.' }, 403);
    if (url.pathname === '/api/ping') return json({ ok: true });
    state = state || await load();
    if (url.pathname === '/api/state') return json(state);
    if (url.pathname === '/api/search') {
      const terms = (url.searchParams.get('q') || '').toLowerCase().split(/\s+/).filter(Boolean);
      const has = (text) => terms.length > 0 && terms.every((t) => text.toLowerCase().includes(t));
      const mark = (text) => terms.reduce((out, t) => out.replace(new RegExp(t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'gi'), '\x02$&\x03'), text);
      const memories = state.memories.filter((m) => has(`${m.title} ${m.description} ${m.body}`)).slice(0, 10).map((m) => ({ name: m.name }));
      const sessions = state.sessions.filter((s) => has(`${s.title} ${s.text}`)).slice(0, 10).map((s) => ({ ...s, snippet: mark(s.text) }));
      return json({ memories, sessions });
    }
    return json({ error: 'not found' }, 404);
  };
})();
"""


def build(out: Path) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="hippocampus-demo-", ignore_cleanup_errors=True) as tmp:
        paths = demo.build(Path(tmp))
        server = make_server(paths, 0, demo=True)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{server.server_address[1]}/api/state") as res:
                state = json.loads(res.read())
        finally:
            server.shutdown()
            server.server_close()
    now = datetime.now(timezone.utc)
    state["built"] = date.today().isoformat()
    state["sessions"] = [                                 # the demo's past sessions, for the page's search
        {"ts": (now - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ"), "role": role, "title": title, "text": text}
        for title, _project, days, turns in demo.SESSIONS for role, text in turns]
    (out / "state.json").write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8", newline="\n")

    page = (APP / "page.html").read_text(encoding="utf-8")
    page = page.replace("</head>", '<meta name="robots" content="noindex">\n</head>')
    page = page.replace('<script src="/app.js"></script>', '<script src="/demo-shim.js"></script>\n<script src="/app.js"></script>')
    if "demo-shim.js" not in page or "noindex" not in page:
        raise SystemExit("page.html has changed shape: the demo's two additions did not go in")
    (out / "index.html").write_text(page, encoding="utf-8", newline="\n")
    (out / "demo-shim.js").write_text(SHIM, encoding="utf-8", newline="\n")
    (out / "_headers").write_text(HEADERS, encoding="utf-8", newline="\n")
    for name in FILES:
        shutil.copyfile(APP / name, out / name)
    shutil.copyfile(APP / "icon.ico", out / "favicon.ico")
    shutil.copytree(APP / "vendor", out / "vendor", dirs_exist_ok=True)      # three.js, and the licences that go with the brain
    return out


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    print(f"Demo site written to {build(Path(sys.argv[1]).resolve())}")
