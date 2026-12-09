"""Command line: hippocampus <ui|demo|serve|index|search|review|inbox|where>"""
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
    p_ui = sub.add_parser("ui", help="open the app in your browser")
    p_demo = sub.add_parser("demo", help="open the app on a made-up memory folder, to try it safely")
    for p in (p_ui, p_demo):
        p.add_argument("--port", type=int, default=8377)
        p.add_argument("--no-open", action="store_true", help="do not open the browser")
        p.add_argument("--auto-exit", action="store_true", help="stop a few minutes after the page is closed")
    sub.add_parser("serve", help="run the MCP server (Claude Code starts this itself)")
    sub.add_parser("index", help="index new or changed memories and session transcripts")
    p_search = sub.add_parser("search", help="search from the terminal")
    p_search.add_argument("query", nargs="+")
    p_search.add_argument("--scope", default="all", choices=["all", "memories", "sessions"])
    p_search.add_argument("--limit", type=int, default=8)
    sub.add_parser("review", help="print the memory health report")
    sub.add_parser("inbox", help="list memories waiting for approval")
    sub.add_parser("where", help="show which memory folder is used and which others exist")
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
            run(paths, port=args.port, open_browser=not args.no_open, auto_exit=args.auto_exit, demo=True)
        return 0

    # the MCP server follows the project it was started in; everything else uses the most recent folder
    paths = load_paths(args.memory_dir, cwd=Path.cwd() if args.command == "serve" else None)

    if args.command == "serve":
        from .server import serve
        serve(paths)
    elif args.command == "ui":
        from .web import run
        run(paths, port=args.port, open_browser=not args.no_open, auto_exit=args.auto_exit)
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
        items = store.list_inbox(paths)
        print(f"{len(items)} waiting")
        for item in items:
            note = f" (replaces {item['replaces']})" if item["replaces"] else ""
            print(f"- {item['name']} [{item['type']}]{note}: {item['description']}")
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
