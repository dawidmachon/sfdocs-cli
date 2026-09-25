#!/usr/bin/env python3
"""
Verify the mirrors: every product area (help portal) + developer-docs mirror.

Checks per help area:
  - sitemap id count vs fetched-ok vs markdown files on disk vs toc entries
  - empty / suspiciously tiny files
  - dead sitemap links (fail_not_found)
  - key-article spot checks (if defined)

Usage:  python verify_mirror.py [-v]   (-v lists every missing/problem id)
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from curl_cffi import requests

ROOT = Path(__file__).parent
BASE = "https://help.salesforce.com"
HELP_DIR = ROOT / "help_markdown"
DEV_DIR = ROOT / "markdown"
DEV_STATE = ROOT / "developer-docs-state"

SPOT_CHECKS = {  # a few articles that MUST exist and mention a known phrase
    "mktg": [("mktg.mc_as_data_views.md", "Data Views"),
             ("mktg.mc_overview_limits_api.md", "API Limits"),
             ("mktg.mc_overview_marketing_cloud.md", "Marketing Cloud")],
    "data": [("data.c260_a_data_federation_compare_methods.md", None)],
    "service": [("service.about_flow_variables.md", None)],
    "sales": [("sales.aac_activities_dashboard_considerations.md", None)],
    "platform": [("platform.action_layout_editor_about.md", None)],
}


def sitemap_count(pt: str) -> tuple[int, set[str]]:
    ids, page = set(), 1
    s = requests.Session(impersonate="chrome")
    while True:
        r = s.get(f"{BASE}/apex/Help_SiteMapExternal?page={page}&producttype={pt}",
                  impersonate="chrome", timeout=90)
        found = {m.group(1) for u in re.findall(r"<loc>([^<]+)", r.text)
                 if (m := re.search(r"id=([a-zA-Z0-9_.]+\.htm)", u))}
        if not found:
            return len(ids), ids
        ids |= found
        page += 1


def verify_area(pt: str, live: bool, verbose: bool) -> dict:
    d = HELP_DIR / pt
    rep: dict = {"area": pt, "ok": 0, "missing": set(), "empty": [], "fails": {}}
    if not d.exists():
        rep["missing_files"] = True
        return rep

    manifest = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
    toc = json.loads((d / "toc.json").read_text(encoding="utf-8")).get("pages", {})
    files_lut = {}          # lowercase stem -> actual filename stem (case-collisions on WinFS)
    for f in d.glob("*.md"):
        files_lut[f.stem.lower()] = f.stem
    files = {f.stem.lower() + ".htm" for f in d.glob("*.md")}
    rep["ok"] = sum(1 for v in manifest.values() if v.startswith("ok"))
    rep["fails"] = {u: v for u, v in manifest.items() if not v.startswith("ok")}
    rep["missing"] = {u for u, v in manifest.items() if v.startswith("ok")
                      and u.lower() not in files}
    rep["toc_entries"] = len(toc)
    rep["files"] = len(files_lut)

    for f in d.glob("*.md"):
        try:
            body = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if not body.strip():                 # truly empty (0 bytes / whitespace)
            rep["empty"].append(f.name)

    # spot checks
    rep["spot_fail"] = []
    for fname, phrase in SPOT_CHECKS.get(pt, []):
        p = d / fname
        if not p.exists():
            rep["spot_fail"].append(f"{fname} (missing)")
            continue
        if phrase and phrase.lower() not in p.read_text(encoding="utf-8").lower():
            rep["spot_fail"].append(f"{fname} (phrase '{phrase}' not found)")

    if live:
        n, ids = sitemap_count(pt)
        rep["sitemap_live"] = n
        rep["sitemap_missing_local"] = sorted(
            i for i in ids
            if not manifest.get(i, "").startswith("ok")
            and not rep["fails"].get(i)
            and i.lower() not in files)
    return rep


def verify_dev(verbose: bool) -> dict:
    rep = {"area": "developer-docs (llms.txt mirror)"}
    idx = DEV_STATE / "llms-marketing-cloud.txt"
    entries = re.findall(r"\((https://developer\.salesforce\.com/docs/marketing/[^)]+?\.md)\)",
                         idx.read_text(encoding="utf-8"))
    local = {f.relative_to(DEV_DIR).as_posix() for f in DEV_DIR.rglob("*.md")}
    wanted = {u.removeprefix("https://developer.salesforce.com/") for u in entries}
    rep["index_entries"] = len(wanted)
    rep["files"] = len(local)
    rep["missing"] = sorted(wanted - local)
    rep["empty"] = [str(f) for f in DEV_DIR.rglob("*.md")
                    if not f.read_text(encoding="utf-8", errors="replace").strip()]
    return rep


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-v", "--verbose", action="store_true")
    ap.add_argument("--live", action="store_true",
                    help="re-walk sitemaps live to catch newly added pages")
    args = ap.parse_args()

    areas = sorted(d.name for d in HELP_DIR.iterdir() if d.is_dir())
    print(f"Verifying {len(areas)} help areas + developer-docs mirror\n")

    grand = {"files": 0, "ok": 0, "missing": 0, "empty": 0, "fails": 0}
    with ThreadPoolExecutor(max_workers=1) as ex:  # live sitemap walk is polite; 1 at a time
        for pt in areas:
            rep = verify_area(pt, args.live, args.verbose)
            nf = sum(1 for v in rep.get("fails", {}).values() if v == "fail_not_found")
            other = len(rep.get("fails", {})) - nf
            line = (f"{pt:12} files={rep.get('files', 0):6} ok={rep['ok']:6} "
                    f"toc={rep.get('toc_entries', 0):6} dead_links={nf:4} other_fails={other:3}")
            problems = []
            if rep.get("missing"):
                problems.append(f"missing-on-disk={len(rep['missing'])}")
            if rep.get("empty"):
                problems.append(f"empty={len(rep['empty'])}")
            if rep.get("spot_fail"):
                problems.append("spot-check FAILED: " + "; ".join(rep["spot_fail"]))
            if args.live and rep.get("sitemap_live") is not None:
                delta = rep["sitemap_live"] - rep["ok"] - nf
                if delta > 0:
                    problems.append(f"{delta} NEW pages in live sitemap (rerun scraper)")
                line += f" live_sitemap={rep['sitemap_live']}"
            if args.verbose:
                for u in sorted(rep.get("missing", []))[:20]:
                    print("   MISSING:", u)
            print(line + ("   WARN: " + ", ".join(problems) if problems else ""))

            grand["files"] += rep.get("files", 0)
            grand["ok"] += rep["ok"]
            grand["missing"] += len(rep.get("missing", []))
            grand["empty"] += len(rep.get("empty", []))
            grand["fails"] += len(rep.get("fails", {}))

    dev = verify_dev(args.verbose)
    print(f"{'dev-docs':12} files={dev['files']:6} index={dev['index_entries']:6} "
          f"missing={len(dev['missing'])} empty={len(dev['empty'])}")
    if args.verbose:
        for u in dev["missing"][:20]:
            print("   MISSING:", u)

    print("\n=== TOTALS ===")
    print(f"help portal : {grand['files']} markdown files, {grand['ok']} ok fetches, "
          f"{grand['fails']} dead/problem links, {grand['missing']} missing files, {grand['empty']} empty")
    print(f"developer   : {dev['files']} markdown files vs {dev['index_entries']} index entries")

    bad = grand["missing"] + grand["empty"] + len(dev["missing"]) + len(dev["empty"])
    print("\nVERDICT:", "ALL GOOD" if bad == 0 else f"{bad} issues need attention")


if __name__ == "__main__":
    main()
