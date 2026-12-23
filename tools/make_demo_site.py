"""Write the app and the demo data as plain files, for a read-only demo on any static host.

    python tools/make_demo_site.py out-folder

The folder holds the page, its scripts, the brain surface with its licence files, and `state.json`: what the app's
server would answer for the made-up person in `hippocampus/demo.py`. A small script, `demo-shim.js`, answers the
page's requests from that file, so nothing runs behind it. Edits stay in the visitor's tab and a reload undoes them. Only the demo data goes in:
this never reads a real memory folder.
"""
import html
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

from hippocampus import demo, index  # noqa: E402
from hippocampus.web import cookie_name, make_server  # noqa: E402

APP = ROOT / "hippocampus"
FILES = ["brain3d.js", "brain.bin", "style.css"]

REPO = "https://github.com/micah-andelman/hippocampus"
SITE = "https://hippocampus.meandelman.com"
TITLE = "Hippocampus: see what Claude Code remembers about you"
ABOUT = ("See, search and review what Claude Code remembers about you. Runs on your own computer. "
         "Try it on a made-up person's memories.")
WELCOME = ("Sam is a made-up grad student. Claude Code keeps notes like these about you. "
           "This app lets you read, fix and search them.")
TAGS = "".join(f'<meta {kind}="{name}" content="{html.escape(value)}">\n' for kind, name, value in (
    ("name", "robots", "noindex"), ("name", "description", ABOUT), ("property", "og:title", TITLE),
    ("property", "og:description", ABOUT), ("property", "og:url", SITE + "/"),
    ("property", "og:image", SITE + "/social.jpg"), ("name", "twitter:card", "summary_large_image")))
LABEL = '<span class="demo" id="demo" hidden>demo data</span>'
LINK = f'<a class="demo" href="{REPO}" target="_blank" rel="noopener" title="Get Hippocampus on GitHub">Get it</a>'

HEADERS = """/*
  X-Content-Type-Options: nosniff
  Referrer-Policy: no-referrer
  X-Frame-Options: DENY
  Content-Security-Policy: default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'
"""

SHIM = r"""/* Hosted demo: there is no Hippocampus server behind this page, so its requests are answered here. Edits stay in this tab. */
(() => {
  const real = window.fetch.bind(window);
  const json = (body, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
  let state = null;
  // the made-up dates were written relative to the day this was built; move them along so the demo never looks stale
  const load = async () => {
    const text = await (await real('/state.json')).text(), built = JSON.parse(text).built;
    const days = Math.max(0, Math.floor((Date.now() - new Date(built + 'T00:00:00').getTime()) / 864e5));
    const later = (iso) => { const d = new Date(iso + 'T12:00:00Z'); d.setUTCDate(d.getUTCDate() + days); return d.toISOString().slice(0, 10); };
    const out = JSON.parse(text.replace(/\b\d{4}-\d{2}-\d{2}\b/g, later));
    out.nightly_at = out.skills.last_scan = Date.now() / 1000 - 5 * 3600;      // as if the nightly read ran last night
    return out;
  };
  window.fetch = async (input, init = {}) => {
    const url = new URL(typeof input === 'string' ? input : input.url, location.href);
    if (!url.pathname.startsWith('/api/')) return real(input, init);
    if (url.pathname === '/api/ping') return json({ ok: true });
    state = state || await load();
    const find = (wanted) => state.memories.find((x) => x.file === wanted) || state.memories.find((x) => x.name === wanted);   // the page sends the file name
    if ((init.method || 'GET') !== 'GET') {
      // editing works here, but only in this tab: nothing is sent anywhere, and a reload brings the demo back
      if (url.pathname === '/api/edit') {
        const ask = JSON.parse(init.body || '{}'), m = find(ask.name);
        if (!m) return json({ error: 'no memory by that name' }, 400);
        const textOnly = ask.description == null;         // as the server: no description sent, only the text changes
        const desc = textOnly ? m.description : String(ask.description).replace(/"/g, "'").replace(/\s*\n\s*/g, ' ').trim().slice(0, 400);
        const body = String(ask.body || '').replace(/\r\n/g, '\n').trim();
        if ((!textOnly && !desc) || !body) return json({ error: 'a memory needs a description and some text' }, 400);
        const names = new Map(state.memories.flatMap((x) => [[x.name, x.name], [x.stem, x.name]]));
        Object.assign(m, { description: desc, body: body + '\n', mtime: Date.now() / 1000,
          links: [...new Set([...body.matchAll(/\[\[([^\]|#]+)/g)].map((k) => names.get(k[1].trim())).filter((n) => n && n !== m.name))].sort() });
        if (ask.title && m.title_editable) m.title = String(ask.title).replace(/[[\]\n]/g, '').trim().slice(0, 120) || m.title;
        return json({ ok: true, file: m.file, demo: true });
      }
      if (url.pathname === '/api/create') {
        const ask = JSON.parse(init.body || '{}');
        const title = String(ask.title || '').replace(/[[\]\n]/g, '').trim().slice(0, 120);
        const body = String(ask.body || '').replace(/\r\n/g, '\n').trim();
        const name = title.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 80);
        if (!name) return json({ error: 'give the memory a title' }, 400);
        if (!body) return json({ error: 'write what Claude should remember' }, 400);
        if (state.memories.some((x) => x.name === name)) return json({ error: `there is already a memory called '${name}'. Open it and press Edit, or pick another title` }, 400);
        const today = new Date().toISOString().slice(0, 10);
        const names = new Map(state.memories.flatMap((x) => [[x.name, x.name], [x.stem, x.name]]));
        state.memories.push({ name, file: `${name}.md`, stem: name, title, section: ask.section || state.sections[0] || '', indexed: true,
          type: ask.type || 'project', description: String(ask.description || '').trim() || body.split('\n')[0].slice(0, 200),
          body: body + '\n', links: [...new Set([...body.matchAll(/\[\[([^\]|#]+)/g)].map((k) => names.get(k[1].trim())).filter(Boolean))].sort(),
          newest: today, age_days: 0, stale: '', mtime: Date.now() / 1000, title_editable: true });
        return json({ ok: true, file: `${name}.md`, name, demo: true });
      }
      if (url.pathname === '/api/favourite') {
        const ask = JSON.parse(init.body || '{}'), s = state.skills.installed.find((x) => x.key === ask.key);
        if (s) s.favourite = !!ask.on;
        return json({ ok: true, demo: true });
      }
      if (url.pathname === '/api/pattern') {
        const ask = JSON.parse(init.body || '{}'), p = state.skills.patterns.find((x) => x.id === ask.id);
        if (!p || !['open', 'skill', 'dismissed'].includes(ask.status)) return json({ error: 'No such repeat' }, 404);
        p.status = ask.status;
        state.skills.suggested = state.skills.patterns.filter((x) => x.status === 'open' && x.level === 'suggest').length;
        return json({ ok: true, demo: true });
      }
      if (url.pathname === '/api/reviewed') {
        const ask = JSON.parse(init.body || '{}'), m = find(ask.name);
        if (!m) return json({ error: 'no memory by that name' }, 400);
        m.stale = '';
        state.review.stale = state.review.stale.filter((x) => x.name !== m.name);
        return json({ ok: true, file: m.file, demo: true });
      }
      if (url.pathname === '/api/disagreement') {
        const ask = JSON.parse(init.body || '{}');
        state.review.disagreements = state.review.disagreements.filter((x) => x.key !== ask.key);
        return json({ ok: true, demo: true });
      }
      if (url.pathname === '/api/settings') {
        const ask = JSON.parse(init.body || '{}');
        if ('inbox' in ask) state.inbox_on = !!ask.inbox;
        return json({ ok: true, demo: true });
      }
      if (url.pathname === '/api/restore') {
        const ask = JSON.parse(init.body || '{}'), m = find(ask.name);
        const kept = (m && state.history[m.name] || []), old = kept.find((v) => v.id === ask.version);
        if (!m || !old) return json({ error: 'that earlier version was not found' }, 400);
        const now = { id: 'now-' + Date.now(), when: new Date().toISOString().slice(0, 16).replace('T', ' '), description: m.description, body: m.body };
        Object.assign(m, { description: old.description, body: old.body, mtime: Date.now() / 1000 });
        state.history[m.name] = [now, ...kept.filter((v) => v !== old)];
        return json({ ok: true, file: m.file, demo: true });
      }
      return json({ error: 'This is a read-only demo. Install Hippocampus to change memories.' }, 400);
    }
    if (url.pathname === '/api/state') return json(state);
    if (url.pathname === '/api/skills') return json(state.skills);
    if (url.pathname === '/api/session') { const read = state.reads[url.searchParams.get('id')]; return read ? json(read) : json({ error: 'This session is not in the demo.' }, 404); }
    if (url.pathname === '/api/history') { const m = find(url.searchParams.get('name')); return json({ versions: (m && state.history[m.name]) || [] }); }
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


def _put(text: str, file: str, changes: list[tuple[str, str]]) -> str:
    """Make each change where its text is found. It must be there exactly once, or the demo would silently miss it."""
    for old, new in changes:
        if text.count(old) != 1:
            raise SystemExit(f"{file} has changed shape: the demo's additions did not go in (looked for {old!r})")
        text = text.replace(old, new)
    return text


def demo_page(page: str) -> str:
    """page.html with the demo's script, the tags a shared link is previewed from, and a way to get the app."""
    return _put(page, "page.html", [
        ("</head>", TAGS + "</head>"),
        ('<script src="/app.js"></script>', '<script src="/demo-shim.js"></script>\n<script src="/app.js"></script>'),
        (LABEL, LABEL + LINK)])


def demo_app(app: str) -> str:
    """app.js with two additions to the welcome tour: who Sam is on the first card, the link on the last."""
    text = "    el('p', { textContent: stop ? stop.text :"
    row = "    el('div', { className: 'row' },\n      stop ? el('span', { className: 'step'"
    link = f"el('a', {{ className: 'web', href: {json.dumps(REPO)}, target: '_blank', rel: 'noopener', textContent: 'Get Hippocampus' }})"
    return _put(app, "app.js", [
        (text, f"    ...(stop ? [] : [el('p', {{ textContent: {json.dumps(WELCOME)} }})]),\n{text}"),
        (row, f"    ...(step === TOUR.length ? [el('p', {{ className: 'prose' }}, {link})] : []),\n{row}")])


def build(out: Path) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="hippocampus-demo-", ignore_cleanup_errors=True) as tmp:
        paths = demo.build(Path(tmp))
        db = index.connect(paths)                          # the skill list counts uses in the made-up sessions
        index.refresh_sessions(paths, db)
        db.close()
        server = make_server(paths, 0, demo=True)
        threading.Thread(target=server.serve_forever, daemon=True).start()

        def ask(path: str) -> dict:                        # with the cookie that the app's own window would have
            request = urllib.request.Request(f"http://127.0.0.1:{server.server_address[1]}{path}",
                                             headers={"Cookie": f"{cookie_name(server.server_address[1])}={server.keys.session}"})
            with urllib.request.urlopen(request) as res:
                return json.loads(res.read())
        try:
            state = ask("/api/state")
            state["skills"] = ask("/api/skills")
            state["reads"] = {s["id"]: ask(f"/api/session?id={s['id']}") for s in state["summaries"]}
            state["history"] = {}                          # earlier versions, for the memories that have any
            for memory in state["memories"]:
                versions = ask(f"/api/history?name={memory['name']}")["versions"]
                if versions:
                    state["history"][memory["name"]] = versions
        finally:
            server.shutdown()
            server.server_close()
    now = datetime.now(timezone.utc)
    state["built"] = date.today().isoformat()
    state["sessions"] = [                                 # the demo's past sessions, for the page's search
        {"ts": (now - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ"), "role": role, "title": title, "text": text,
         "ref": f"demo-session-{number}", "idx": idx}
        for number, (title, _project, days, turns) in enumerate(demo.SESSIONS, 1) for idx, (role, text) in enumerate(turns)]
    (out / "state.json").write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8", newline="\n")

    page = (APP / "page.html").read_text(encoding="utf-8")
    (out / "index.html").write_text(demo_page(page), encoding="utf-8", newline="\n")
    app = (APP / "app.js").read_text(encoding="utf-8")
    (out / "app.js").write_text(demo_app(app), encoding="utf-8", newline="\n")
    shutil.copyfile(ROOT / "docs" / "brand" / "social.jpg", out / "social.jpg")      # the picture in a shared link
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
