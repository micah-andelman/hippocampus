"""Command line: hippocampus <setup|doctor|ui|demo|serve|index|search|review|inbox|where|exclude|include|forget|patterns|skills|sync|import|nightly|share-summaries>"""
import argparse
import os
import re
import sys
import tempfile
from pathlib import Path

from . import __version__, index, programs, review, search, store
from .config import discover_memory_dirs, load_paths, shared_memory_dir



def print_consolidate(got: dict) -> list[str]:
    """Say what the consolidate step did; return its failures."""
    for m in got["merged"]:
        print(f"Merged into {m['keep']}: {', '.join(m['dropped'])} (moved to holding; History can undo it).")
    fixed = got["fixed"]
    print(f"One note per topic: looked at {got['asked']} group(s), merged {len(got['merged'])} (newest statement kept). "
          f"Listed in MEMORY.md: {len(fixed['listed'])}; "
          f"dead MEMORY.md lines removed: {len(fixed['unlisted'])}; broken links undone: {len(fixed['unlinked'])}.")
    return got["failures"]


def _project_text(project: str) -> str:
    """What to match a project by: "." means this project, not every path with a dot in it."""
    project = project.strip()
    return str(Path(project).expanduser().resolve()) if project.startswith((".", "~")) else project


def _cannot_match(project: str) -> bool:
    """True for text that Claude Code's folder names cannot tell apart from other projects: a whole drive, or a bare
    name that starts or ends in a letter those names do not keep (客, é), where only the rest would be compared."""
    ends = re.sub(r"^[^\w]+|[^\w]+$", "", project.replace("_", " "))
    lost = bool(ends) and not (ends[0].isascii() and ends[-1].isascii()) and not Path(project).is_absolute()
    return lost or not index.project_match(project) or bool(re.fullmatch(r"[A-Za-z]:[\\/]*", project))


def _cloud_copy(paths, what: str) -> str:
    """Remote mode: what a change on this computer means for the copy already uploaded. "" when it is off."""
    from . import cloud
    if not cloud.configured(paths):
        return ""
    return f" The cloud copy still has {what} until the next upload" + (
        ", which starts now." if cloud.request_push(paths) else ". Run `hippocampus sync` to upload.")


def main(argv=None) -> int:
    programs.no_current_folder()
    for stream in (sys.stdout, sys.stderr):          # Windows consoles default to a legacy encoding
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(
        prog="hippocampus", description="See, search and review what Claude Code remembers about you.")
    parser.add_argument("--version", action="version", version=f"hippocampus {__version__}")
    parser.add_argument("--memory-dir", help="memory folder to use (default: found automatically; see `where`)")
    sub = parser.add_subparsers(dest="command", required=True)
    p_setup = sub.add_parser("setup", help="connect everything: the tools, the index and a launcher")
    p_setup.add_argument("--yes", action="store_true", help="accept the defaults without asking")
    p_setup.add_argument("--for", dest="clients", metavar="APPS",
                         help="which apps to connect: claude, desktop, chatgpt (comma-separated), both or all. "
                              "Asked only when more than one is installed")
    sub.add_parser("doctor", help="check that everything works, and say how to fix what does not")
    p_ui = sub.add_parser("ui", help="open the app in a window of its own")
    p_demo = sub.add_parser("demo", help="open the app on a made-up memory folder, to try it safely")
    for p in (p_ui, p_demo):
        p.add_argument("--port", type=int, default=8377)
        p.add_argument("--no-open", action="store_true", help="do not open a window")
        p.add_argument("--tab", action="store_true", help="open in a browser tab, not a window of its own")
        p.add_argument("--auto-exit", action="store_true", help="stop a few minutes after the page is closed")
    sub.add_parser("serve", help="run the MCP server (Claude Code starts this itself)")
    sub.add_parser("index", help="index new or changed memories and session transcripts")
    p_search = sub.add_parser("search", help="search from the terminal")
    p_search.add_argument("query", nargs="+")
    p_search.add_argument("--scope", default="all", choices=["all", "memories", "sessions"])
    p_search.add_argument("--limit", type=int, default=8)
    sub.add_parser("review", help="print the memory health report")
    p_inbox = sub.add_parser("inbox", help="list memories waiting for approval, or turn the approval step on or off")
    p_inbox.add_argument("switch", nargs="?", choices=("on", "off"),
                         help="on: memories Claude saves wait for your approval; off (the default): they go straight in")
    sub.add_parser("where", help="show which memory folder is used and which others exist")
    p_exclude = sub.add_parser("exclude", help="keep a project's sessions out of the index (no argument: list)")
    p_exclude.add_argument("project", nargs="?", help="any part of the project's path, e.g. client-work")
    p_include = sub.add_parser("include", help="undo an exclude")
    p_include.add_argument("project")
    p_forget = sub.add_parser("forget", help="remove one session from the index and keep it out")
    p_forget.add_argument("session_id")
    p_pat = sub.add_parser("patterns", help="repeat requests that could become skills (scan: sort new sessions with Claude)")
    p_pat.add_argument("action", nargs="?", default="list", choices=("list", "scan", "count", "made", "dismiss", "reopen"))
    p_pat.add_argument("id", nargs="?", help="the kind's id, for made, dismiss and reopen")
    p_pat.add_argument("--limit", type=int, help="scan at most this many sessions")
    p_pat.add_argument("--model", default="sonnet", help="Claude model used to sort sessions (default: sonnet)")
    p_sync = sub.add_parser("sync", help="remote mode only: bring cloud saves down and upload your notes")
    p_sync.add_argument("what", nargs="?", default="both", choices=("both", "push", "pull"))
    p_sync.add_argument("--soon", action="store_true", help=argparse.SUPPRESS)
    p_sync.add_argument("--force", action="store_true", help="upload even when nothing has changed")
    p_import = sub.add_parser("import", help="add your claude.ai conversations (from its data export) to the search index")
    p_import.add_argument("export", help="the export zip, or the conversations.json inside it")
    p_night = sub.add_parser("nightly", help="the nightly read with Claude: repeat requests, session summaries, "
                                             "draft memories, notes that disagree")
    p_night.add_argument("--limit", type=int, help="read at most this many sessions")
    p_night.add_argument("--model", default="sonnet", help="Claude model to use (default: sonnet)")
    p_cons = sub.add_parser("consolidate", help="merge notes that are one topic (with Claude) and fix MEMORY.md and "
                                                 "links; part of nightly")
    p_cons.add_argument("--model", default="sonnet", help="Claude model to use (default: sonnet)")
    p_cons.add_argument("--max-groups", type=int, default=6, help="topic groups to send to Claude this run")
    p_share = sub.add_parser("share-summaries", help="remote mode only: upload session summaries with your notes (off by default)")
    p_share.add_argument("switch", nargs="?", choices=("on", "off"))
    p_skills = sub.add_parser("skills", help="list every skill Claude Code can use here")
    p_skills.add_argument("query", nargs="*", help="words to look for in the names and descriptions, best match first")
    args = parser.parse_args(argv)

    if args.command == "demo":
        from . import demo
        from .web import run
        with tempfile.TemporaryDirectory(prefix="hippocampus-demo-", ignore_cleanup_errors=True) as tmp:
            paths = demo.build(Path(tmp))
            db = index.connect(paths)
            index.refresh_memories(paths, db)
            index.refresh_sessions(paths, db)
            db.close()
            print("Demo data: everything you see is made up, and changes are thrown away when you stop.")
            run(paths, port=args.port, open_browser=not args.no_open, auto_exit=args.auto_exit, demo=True, tab=args.tab)
        return 0

    # the MCP server follows the project it was started in; everything else uses the most recent folder
    paths = load_paths(args.memory_dir, cwd=Path.cwd() if args.command == "serve" else None)
    try:
        return _run(args, paths)
    except index.ExclusionError as exc:
        print(f"hippocampus: {exc}", file=sys.stderr)
        return 2


def _run(args, paths) -> int:

    if args.command == "setup":
        from .setup import setup
        return setup(paths, yes=args.yes, clients=args.clients,
                     chosen=bool(args.memory_dir or os.environ.get("HIPPOCAMPUS_MEMORY_DIR")))
    if args.command == "doctor":
        from .setup import doctor
        return doctor(paths)
    if args.command == "serve":
        from .server import serve
        serve(paths)
    elif args.command == "ui":
        from .web import run
        run(paths, port=args.port, open_browser=not args.no_open, auto_exit=args.auto_exit, tab=args.tab)
    elif args.command == "index":
        db = index.connect(paths)
        changed = index.refresh_memories(paths, db)
        print(f"memories: {changed} updated")
        result = index.refresh_sessions(
            paths, db, progress=lambda done, total: print(f"  sessions: {done} indexed (of {total} files)", flush=True))
        print(f"sessions: {result['files_indexed']} of {result['files_seen']} files indexed, "
              f"{result['rows_added']} messages added")
        print(index.stats(db))
    elif args.command == "search":
        db = index.connect(paths)
        index.refresh_memories(paths, db)
        query = " ".join(args.query)
        found = search.search(db, query, args.scope, args.limit, vault=str(paths.memory_dir))
        print(search.format_results(search.add_related(found, store.list_memories(paths)), query))
    elif args.command == "review":
        print(review.format_review(review.review(paths)))
    elif args.command == "inbox":
        if args.switch:
            store.set_inbox(paths, args.switch == "on")
            print("The inbox is on: memories Claude saves wait for your approval in the app." if args.switch == "on"
                  else "The inbox is off: memories Claude saves go straight into the memory folder.")
            return 0
        items = store.list_inbox(paths)
        print(f"{len(items)} waiting" + ("" if store.inbox_on(paths) else " (the inbox is off; `hippocampus inbox on` turns it on)"))
        for item in items:
            note = f" (replaces {item['replaces']})" if item["replaces"] else ""
            print(f"- {item['name']} [{item['type']}]{note}: {item['description']}")
    elif args.command in ("exclude", "include", "forget"):
        exclusions = index.load_exclusions(paths)
        if args.command == "exclude" and not args.project:
            print("Excluded projects: " + (", ".join(exclusions["projects"]) or "none"))
            print("Forgotten sessions: " + (", ".join(exclusions["sessions"]) or "none"))
            return 0
        if args.command == "forget":
            exclusions["sessions"].append(args.session_id.strip())
        elif args.command == "exclude":
            project = _project_text(args.project)
            if _cannot_match(project):
                print(f"'{args.project}' cannot be matched to one project. Give its full path, or a part of the path that "
                      "starts and ends with a plain letter or digit.")
                return 1
            exclusions["projects"].append(project)
        else:
            before = len(exclusions["projects"])
            given = {args.project.strip().lower(), _project_text(args.project).lower()}
            exclusions["projects"] = [p for p in exclusions["projects"] if p.lower() not in given]
            if len(exclusions["projects"]) == before:
                print(f"'{args.project}' was not excluded. Excluded: " + (", ".join(exclusions["projects"]) or "none"))
                return 1
        index.save_exclusions(paths, exclusions)
        db = index.connect(paths)
        removed = index.apply_exclusions(paths, db)
        db.close()
        if args.command == "include":
            print(f"'{args.project}' is no longer excluded. Run `hippocampus index` to add its sessions back.")
        else:
            if not removed:
                print("Saved, but nothing in the index matched it. Check the spelling with `hippocampus exclude`.")
            else:
                print(f"Done. {removed} session(s) removed from the index. The transcript files themselves are untouched.")
            from . import digest
            if digest.sharing(paths):
                print((_cloud_copy(paths, "any session summaries that were uploaded")).strip())
    elif args.command == "patterns":
        from . import patterns
        if args.action == "scan":
            result = patterns.scan(paths, runner=lambda prompt: patterns.claude_runner(prompt, model=args.model),
                                   limit=args.limit,
                                   progress=lambda done, total: print(f"  sorted {done} of {total} sessions", flush=True))
            print(f"Sorted {result['sessions']} session(s): {result['new_kinds']} new kind(s), "
                  f"{result['merged']} merged. {result['suggested']} suggested as skills.")
            for failure in result["failures"]:
                print(f"  a batch was left for next time: {failure}", file=sys.stderr)
            return 0
        if args.action == "count":
            print(len(patterns.suggested(patterns.load(paths))))
            return 0
        if args.action in ("made", "dismiss", "reopen"):
            status = {"made": "skill", "dismiss": "dismissed", "reopen": "open"}[args.action]
            if not args.id or not patterns.set_status(paths, args.id, status):
                print("Give the id of a kind from `hippocampus patterns`.")
                return 1
            print(f"{args.id}: {status}")
            return 0
        rows = patterns.summary(patterns.load(paths))
        if not rows:
            print("No repeats yet. Run `hippocampus patterns scan` to sort your sessions.")
        for row in rows:
            mark = {"suggest": "SKILL?", "notice": "repeat", "seen": "      "}[row["level"]] if row["status"] == "open" else "      "
            note = "" if row["status"] == "open" else f" [{row['status']}]"
            print(f"{mark} {row['count']:>3}x  {row['id']:<5} {row['name']}{note}")
    elif args.command == "sync":
        from . import cloud
        if args.soon:
            return cloud.push_soon(paths)
        code, lines = cloud.sync(paths, args.what, force=args.force)
        print("\n".join(lines))
        return code
    elif args.command == "import":
        from . import imports
        try:
            got = imports.run(paths, args.export)
        except imports.ImportError_ as exc:
            print(f"hippocampus: {exc}", file=sys.stderr)
            return 1
        print(f"{got['found']} conversations in the export: {got['added']} added, {got['updated']} updated, "
              f"{got['unchanged']} unchanged, {got['empty']} empty.")
        db = index.connect(paths)
        result = index.refresh_sessions(paths, db)
        db.close()
        print(f"Indexed {result['files_indexed']} conversation(s). They stay on this computer; search finds them "
              f"under the project '{imports.LABEL}'.")
    elif args.command == "nightly":
        from . import digest, patterns
        runner = lambda prompt: patterns.claude_runner(prompt, model=args.model)     # noqa: E731
        failures = []
        result = patterns.scan(paths, runner=runner, limit=args.limit)
        print(f"Repeat requests: sorted {result['sessions']} session(s), {result['new_kinds']} new kind(s), "
              f"{result['suggested']} suggested as skills.")
        failures += result["failures"]
        # one folder for every project when the user chose one; otherwise each project's memories go to its own
        shared = shared_memory_dir(args.memory_dir, paths.data_dir) is not None
        read = digest.run(paths, runner=runner, limit=args.limit, shared=shared)
        where = "queued in the inbox" if store.inbox_on(paths) else "saved (in the inbox if no section fitted)"
        print(f"Summaries: read {read['sessions']} session(s). Memories from what you said, {where}: "
              f"{', '.join(read['drafts']) or 'none'}.")
        failures += read["failures"]
        if not store.inbox_on(paths):                    # with the inbox on, the user approves every change
            from . import consolidate
            failures += print_consolidate(consolidate.run(paths, runner=runner))
        try:
            pairs = digest.check_disagreements(paths, runner=runner)
            print(f"Notes that disagree: checked {pairs['checked']} pair(s), found {pairs['found']}.")
        except (patterns.ScanError, OSError) as exc:
            failures.append(str(exc)[:200])
        for failure in failures:
            print(f"  left for next time: {failure}", file=sys.stderr)
        return 0
    elif args.command == "consolidate":
        from . import consolidate, patterns
        runner = lambda prompt: patterns.claude_runner(prompt, model=args.model)     # noqa: E731
        for failure in print_consolidate(consolidate.run(paths, runner=runner, max_groups=args.max_groups)):
            print(f"  left for next time: {failure}", file=sys.stderr)
    elif args.command == "share-summaries":
        from . import digest
        had = digest.sharing(paths)
        if args.switch:
            digest.set_sharing(paths, args.switch == "on")
        print("Session summaries are uploaded with your notes at each sync." if digest.sharing(paths)
              else "Session summaries are not uploaded." + (_cloud_copy(paths, "the ones already uploaded") if had else ""))
    elif args.command == "skills":
        from . import skills
        from .config import claude_dir
        db = index.connect(paths)
        found = skills.catalog(claude_dir(), db)
        db.close()
        found, whole = skills.search(found, " ".join(args.query))
        if not found:
            print("No skill matches. Try other words for it.")
        elif not whole:
            print("No skill has all of those words. The closest:")
        for skill in found:
            print(skills.line(skill, 110))
    elif args.command == "where":
        print(f"Using:  {paths.memory_dir}")
        print(f"Index:  {paths.db_file}")
        others = [f for f in discover_memory_dirs(paths.projects_dir) if f.resolve() != paths.memory_dir.resolve()]
        if others:
            print("Other memory folders on this machine (pick one with --memory-dir or in the app):")
            for folder in others:
                print(f"  {folder}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
