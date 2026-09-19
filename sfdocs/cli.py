"""sfdocs command-line interface.

Designed for both humans and AI agents:
  - every listing command accepts --format json for machine consumption,
  - `sfdocs get <url>` prints a single page as Markdown to stdout,
  - dumps are resumable and report a machine-parseable JSON summary with --json.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .http import FetchClient
from .sources import get_source
from .store import DumpStore

DEF_OUT = "sfdocs-out"


# ---------------------------------------------------------------------------
# helpers

def _source(name: str, args) -> object:
    kwargs = {}
    if name == "help":
        if getattr(args, "fwuid", None):
            kwargs["fwuid"] = args.fwuid
        if getattr(args, "release", None):
            kwargs["release"] = args.release
    if getattr(args, "cache", None):
        kwargs["cache_dir"] = Path(args.cache)
    return get_source(name, **kwargs)


def _print_json(obj):
    print(json.dumps(obj, indent=2, ensure_ascii=False))


def _print_tree(node, depth: int = 0, max_children: int = 40):
    pad = "  " * depth
    count = f"  [{node.count}]" if node.count is not None else ""
    print(f"{pad}- {node.label}{count}")
    for i, child in enumerate(node.children):
        if depth >= 0 and i >= max_children:
            print(f"{pad}  … {len(node.children) - i} more")
            break
        _print_tree(child, depth + 1, max_children)


# ---------------------------------------------------------------------------
# commands

def cmd_products(args):
    src = _source(args.source, args)
    containers = src.containers()
    if args.format == "json":
        _print_json([c.__dict__ for c in containers])
        return
    print(f"{'id':14} {'pages':>7}  title")
    for c in containers:
        print(f"{c.id:14} {str(c.count or '?'):>7}  {c.title}")


def cmd_tree(args):
    src = _source(args.source, args)
    container = args.product or args.area
    tree = src.tree(container_id=container, deep=args.deep)
    if args.format == "json":
        _print_json(tree.to_dict())
    else:
        _print_tree(tree)


def cmd_dump(args):
    client = FetchClient()
    source_name = args.source
    src = _source(source_name, args)
    container = args.product or args.area
    if not container:
        print("error: need --product <id> (dev) or --area <id> (help)", file=sys.stderr)
        sys.exit(2)
    store = DumpStore(Path(args.out))
    if args.fresh and store.manifest_path.exists():
        store.manifest_path.unlink()
        store.manifest = {}
    from .sources.devdocs import DevDocsSource, make_dump_jobs_dev
    if isinstance(src, DevDocsSource):
        jobs = make_dump_jobs_dev(src, container, store,
                                  guides=args.guides, limit=args.limit)
    else:
        pages = src.iter_pages(container, limit=args.limit)

        def make_job(page):
            def job():
                md = src.fetch_page(page)
                if not md:
                    return "no_content"
                store.write(page.rel_path, md)
                return "ok"
            return page.rel_path, job
        jobs = [make_job(p) for p in pages]
    stats = store.run_jobs(jobs, label=f"{source_name}:{container}",
                           workers=args.workers)
    summary = {"source": source_name, "container": container,
               "out": str(store.root), "totals": dict(stats)}
    if args.json:
        _print_json(summary)
    else:
        print("=== DUMP SUMMARY ===")
        _print_json(summary)


def cmd_dump_all(args):
    for source_name in ("dev", "help"):
        src = _source(source_name, args)
        out = Path(args.out) / source_name
        store = DumpStore(out)
        from .sources.devdocs import DevDocsSource, make_dump_jobs_dev
        for c in src.containers():
            print(f"==> {source_name}:{c.id}", flush=True)
            if isinstance(src, DevDocsSource):
                jobs = make_dump_jobs_dev(src, c.id, store)
            else:
                pages = src.iter_pages(c.id)

                def make_job(page):
                    def job():
                        md = src.fetch_page(page)
                        if not md:
                            return "no_content"
                        store.write(page.rel_path, md)
                        return "ok"
                    return page.rel_path, job
                jobs = [make_job(p) for p in pages]
            stats = store.run_jobs(jobs, label=f"{source_name}:{c.id}",
                                   workers=args.workers)
    print("dump-all complete.")


def cmd_get(args):
    target = args.url_or_id
    md = ""
    if target.startswith("http") and "developer.salesforce.com" in target:
        src = _source("dev", args)
        md = src.get_any_url(target)
    elif target.startswith("http") and "help.salesforce.com" in target:
        src = _source("help", args)
        page = src.resolve(target)
        md = src.fetch_page(page) if page else ""
    elif re_fullmatch_help(target):
        src = _source("help", args)
        page = src.resolve(target)
        md = src.fetch_page(page) if page else ""
    else:
        src = _source("dev", args)
        md = src.get_any_url(target if target.startswith("http")
                             else f"https://developer.salesforce.com/docs/{target}")
    if not md:
        print(f"# not found / unavailable: {target}", file=sys.stderr)
        sys.exit(1)
    if args.out == "-":
        sys.stdout.write(md)
    elif args.out:
        Path(args.o).parent.mkdir(parents=True, exist_ok=True)
        Path(args.o).write_text(md, encoding="utf-8", newline="\n")
        print(f"saved -> {args.o}")
    else:
        name = re.sub(r"[^\w.\-]", "_", target)[-60:]
        out = Path("sfdocs-get") / (name if name.endswith(".md") else name + ".md")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(md, encoding="utf-8", newline="\n")
        print(f"saved -> {out}")


def re_fullmatch_help(target: str) -> bool:
    import re
    return bool(re.fullmatch(r"[a-z0-9]+\.[\w.]+\.htm", target))


def cmd_verify(args):
    root = Path(args.out)
    if not root.exists():
        print(f"no dump directory at {root}")
        return
    manifests = sorted(root.rglob("manifest.json"))
    if not manifests:
        print(f"no manifest.json found under {root}")
        return
    report = []
    for mp in manifests:
        m = json.loads(mp.read_text(encoding="utf-8"))
        ok = sum(1 for v in m.values() if v.startswith("ok"))
        fails = {k: v for k, v in m.items() if not v.startswith("ok")}
        missing_files = [k for k, v in m.items()
                         if v.startswith("ok") and not (mp.parent / k).exists()]
        report.append({"manifest": str(mp), "ok": ok, "fails": len(fails),
                       "missing_files": len(missing_files),
                       "fail_detail": dict(list(fails.items())[:20])})
        print(f"{mp}: ok={ok} fails={len(fails)} missing_files={len(missing_files)}")
    if args.format == "json":
        _print_json(report)


# ---------------------------------------------------------------------------
# interactive mode (zero-dependency menus)

def _ask(prompt: str, choices: list[str]) -> int:
    print(prompt)
    for i, c in enumerate(choices, 1):
        print(f"  {i}) {c}")
    while True:
        raw = input(f"choose 1-{len(choices)} (or 'q' to quit): ").strip()
        if raw.lower() in ("q", "quit", "exit"):
            raise KeyboardInterrupt
        if raw.isdigit() and 1 <= int(raw) <= len(choices):
            return int(raw) - 1
        print("  invalid choice")


def _ask_text(prompt: str, default: str = "") -> str:
    raw = input(f"{prompt}" + (f" [{default}]" if default else "") + ": ").strip()
    return raw or default


def interactive():
    print(f"sfdocs v{__version__} — Salesforce documentation retriever\n")
    try:
        while True:
            action = _ask("What do you want to do?",
                          ["Explore what is available (tree)",
                           "Dump a whole section",
                           "Fetch a single page",
                           "Exit"])
            source = "dev" if _ask("Which portal?",
                                   ["Developer docs (developer.salesforce.com)",
                                    "Salesforce Help (help.salesforce.com)"]) == 0 \
                else "help"
            src = _source(source, argparse.Namespace(cache=".sfdocs-cache"))
            containers = src.containers()
            idx = _ask("Which section?", [c.title for c in containers] + ["ALL"])
            container = None if idx == len(containers) else containers[idx].id
            out = _ask_text("Output directory", "sfdocs-out")
            if action == 0:
                tree = src.tree(container_id=container, deep=True)
                _print_tree(tree, max_children=15)
            elif action == 1:
                ns = argparse.Namespace(source=source, product=container if source == "dev" else None,
                                        area=container if source == "help" else None,
                                        out=out, workers=8, fresh=False, limit=None,
                                        guides=None, json=False, fwuid=None, release=None,
                                        cache=".sfdocs-cache")
                cmd_dump(ns)
            elif action == 2:
                target = _ask_text("Page URL or article id")
                ns = argparse.Namespace(url_or_id=target, o="-", fwuid=None,
                                        release=None, cache=".sfdocs-cache")
                cmd_get(ns)
            print()
    except (KeyboardInterrupt, EOFError):
        print("\nbye")


# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="sfdocs",
        description="Universal retriever for Salesforce documentation "
                    "(developer docs + help portal) as Markdown.",
        epilog="Run without arguments for interactive mode. "
               "Content remains (c) Salesforce - for personal/internal use.")
    ap.add_argument("--version", action="version", version=f"sfdocs {__version__}")
    sub = ap.add_subparsers(dest="cmd")

    p = sub.add_parser("products", help="list top-level sections")
    p.add_argument("--source", choices=["dev", "help"], default="dev")
    p.add_argument("--format", choices=["table", "json"], default="table")
    p.add_argument("--cache", default=".sfdocs-cache")
    p.set_defaults(fn=cmd_products)

    p = sub.add_parser("tree", help="explore pages of a section (agents: use --format json)")
    p.add_argument("--source", choices=["dev", "help"], default="dev")
    p.add_argument("--product", help="dev: llms product slug")
    p.add_argument("--area", help="help: product area id")
    p.add_argument("--deep", action="store_true",
                   help="fetch per-guide TOCs for exact page lists + titles")
    p.add_argument("--format", choices=["tree", "json"], default="tree")
    p.add_argument("--cache", default=".sfdocs-cache")
    p.add_argument("--fwuid", default=None, help=argparse.SUPPRESS)
    p.add_argument("--release", default=None, help=argparse.SUPPRESS)
    p.set_defaults(fn=cmd_tree)

    p = sub.add_parser("dump", help="dump a section as markdown (resumable)")
    p.add_argument("--source", choices=["dev", "help"], default="dev")
    p.add_argument("--product", help="dev: llms product slug")
    p.add_argument("--area", help="help: product area id")
    p.add_argument("--guides", nargs="*", default=None,
                   help="dev: restrict to atlas guides containing these substrings")
    p.add_argument("-o", "--out", default=DEF_OUT, help="output directory")
    p.add_argument("-w", "--workers", type=int, default=8)
    p.add_argument("--limit", type=int, default=None, help="cap pages (testing)")
    p.add_argument("--fresh", action="store_true", help="ignore previous manifest")
    p.add_argument("--json", action="store_true", help="print summary as JSON")
    p.add_argument("--fwuid", default=None, help=argparse.SUPPRESS)
    p.add_argument("--release", default=None, help=argparse.SUPPRESS)
    p.add_argument("--cache", default=".sfdocs-cache")
    p.set_defaults(fn=cmd_dump)

    p = sub.add_parser("dump-all", help="dump everything (both portals)")
    p.add_argument("-o", "--out", default=DEF_OUT)
    p.add_argument("-w", "--workers", type=int, default=8)
    p.add_argument("--json", action="store_true")
    p.add_argument("--fwuid", default=None, help=argparse.SUPPRESS)
    p.add_argument("--release", default=None, help=argparse.SUPPRESS)
    p.add_argument("--cache", default=".sfdocs-cache")
    p.set_defaults(fn=cmd_dump_all)

    p = sub.add_parser("get", help="fetch ONE page as markdown (stdout with -o -)")
    p.add_argument("url_or_id",
                   help="any docs/help URL, or help article id like mktg.limits_api.htm")
    p.add_argument("-o", "--out", default="-", help="'-' = stdout (agent-friendly)")
    p.add_argument("--fwuid", default=None, help=argparse.SUPPRESS)
    p.add_argument("--release", default=None, help=argparse.SUPPRESS)
    p.add_argument("--cache", default=".sfdocs-cache")
    p.set_defaults(fn=cmd_get)

    p = sub.add_parser("verify", help="check a dump directory")
    p.add_argument("-o", "--out", default=DEF_OUT)
    p.add_argument("--format", choices=["table", "json"], default="table")
    p.set_defaults(fn=cmd_verify)
    return ap


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    ap = build_parser()
    if not argv:
        try:
            interactive()
        except KeyboardInterrupt:
            pass
        return 0
    args = ap.parse_args(argv)
    if not hasattr(args, "fn"):
        ap.print_help()
        return 0
    try:
        args.fn(args)
    except KeyboardInterrupt:
        print("\ninterrupted - progress saved, rerun to resume", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
