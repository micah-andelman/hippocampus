"""Command line: hippocampus <setup|doctor|ui|demo|serve|index|search|review|inbox|where|exclude|include|forget>"""
import argparse
import sys
import tempfile
from pathlib import Path

from . import __version__, index, review, search, store
from .config import discover_memory_dirs, load_paths


def main(argv=None) -> int:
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
        return setup(paths, yes=args.yes, clients=args.clients)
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
        print(search.format_results(
            search.search(db, query, args.scope, args.limit, vault=str(paths.memory_dir)), query))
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
            exclusions["projects"].append(args.project.strip())
        else:
            before = len(exclusions["projects"])
            exclusions["projects"] = [p for p in exclusions["projects"] if p.lower() != args.project.strip().lower()]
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
            print(f"Done. {removed} session(s) removed from the index. The transcript files themselves are untouched.")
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
