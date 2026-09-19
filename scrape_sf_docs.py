#!/usr/bin/env python3
"""
Scrape developer.salesforce.com docs (full portal) to Markdown.

Sources / layers:
  1. Official llms.txt index  /docs/llms.txt -> llms-<product>.txt
     - .md entries  : fetched directly (46 products, ~22k pages)
     - .htm entries : legacy "atlas" pages (Salesforce Product Documentation,
       ~37.7k pages: Apex, Object Reference, Metadata API...). Content comes
       from the docs content API:
         GET /docs/get_document/<guide>.meta
             -> {deliverable, version.doc_version, toc (ground-truth page list)}
         GET /docs/get_document_content/<deliverable>/<page>.htm/en-us/<doc_version>
             -> {id, title, content: DITA-style HTML}
     llms.txt contains stale URLs; the per-guide TOC is used as ground truth
     instead, so dead entries are skipped automatically.
  2. Sitemaps (atlas + ssg) for URLs llms.txt lacks (English pages only by
     default; localized duplicates filtered).
  3. Link-crawl of downloaded .md files (self-healing).

TLS: edge filters non-browser fingerprints -> curl_cffi 'chrome'.

Layout:
  markdown/docs/...            .md mirror (paths mirror the site)
  markdown/atlas/<deliverable>/<page>.md   atlas pages (HTML->MD)
  developer-docs-state/        cached indexes + manifest.json + stats.json

Usage:
  python scrape_sf_docs.py --list
  python scrape_sf_docs.py --all -w 8            # full portal (resumable)
  python scrape_sf_docs.py --product pardot      # single llms product
  python scrape_sf_docs.py --skip-sitemap --skip-crawl
"""
from __future__ import annotations

import argparse
import json
import random
import re
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from html import unescape
from pathlib import Path
from threading import Lock
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup, NavigableString, Tag
from curl_cffi import requests

BASE = "https://developer.salesforce.com"
ROOT = Path(__file__).parent
OUT = ROOT / "markdown"
STATE = ROOT / "developer-docs-state"
IMPERSONATIONS = ["chrome", "chrome131", "edge101", "safari184"]
MAX_RETRIES = 5

_lock = Lock()
_counter = [0]
_rate_lock = Lock()
_min_interval = 0.12          # global politeness: <= ~8 req/s
_last_request = [0.0]


# --------------------------------------------------------------- fetching --

def get_session():
    import threading
    s = getattr(threading.current_thread(), "_dev_session", None)
    if s is None:
        s = requests.Session(impersonate="chrome")
        threading.current_thread()._dev_session = s
    return s


def _pace():
    with _rate_lock:
        now = time.time()
        wait = _last_request[0] + _min_interval - now
        if wait > 0:
            time.sleep(wait)
        _last_request[0] = time.time()


def fetch(url: str, as_json: bool = False, binary: bool = False):
    """GET with pacing, retries, backoff, impersonation rotation.
    Returns None on 404, '__FAILED__ <reason>' on hard errors."""
    last = "unknown"
    for attempt in range(MAX_RETRIES):
        try:
            s = get_session()
            if attempt:
                s = requests.Session(impersonate=IMPERSONATIONS[attempt % len(IMPERSONATIONS)])
            _pace()
            r = s.get(url, timeout=120)
            if r.status_code == 200:
                if binary:
                    return r.content
                if as_json:
                    try:
                        return json.loads(r.text)
                    except json.JSONDecodeError:
                        last = "bad_json"
                        time.sleep(1 + attempt)
                        continue
                return r.text
            if r.status_code in (403, 429):
                # cooldown + rotate fingerprint; long backoff keeps us steady
                time.sleep(min(60, 8 * (attempt + 1)) + random.uniform(0, 5))
                last = f"http_{r.status_code}"
                continue
            if r.status_code == 404:
                return None
            last = f"http_{r.status_code}"
        except Exception as e:  # noqa: BLE001
            last = repr(e)[:120]
            time.sleep(1 + attempt)
    return f"__FAILED__ {last}"


# ------------------------------------------------------------ llms indexes --

def load_llms_products() -> dict:
    cache = STATE / "llms"
    cache.mkdir(parents=True, exist_ok=True)
    master = fetch(f"{BASE}/docs/llms.txt")
    if master and isinstance(master, str) and not master.startswith("__FAILED__") \
            and "llms-" in master:
        (cache / "llms-master.txt").write_text(master, encoding="utf-8")
    master_txt = (cache / "llms-master.txt").read_text(encoding="utf-8")
    products = re.findall(
        r"- \[([^\]]+)\]\(https://developer\.salesforce\.com/docs/llms-([a-z0-9\-]+)\.txt\)",
        master_txt)
    out = {}
    for title, slug in products:
        p = cache / f"{slug}.txt"
        txt = fetch(f"{BASE}/docs/llms-{slug}.txt")
        if txt and isinstance(txt, str) and not txt.startswith("__FAILED__"):
            p.write_text(txt, encoding="utf-8")
        t = p.read_text(encoding="utf-8")
        out[slug] = {"title": title,
                     "md": re.findall(r"- \[([^\]]*)\]\(([^)]+\.md)\)", t),
                     "htm": re.findall(r"- \[([^\]]*)\]\(([^)]+\.htm)\)", t)}
    return out


# ------------------------------------------------- legacy content -> markdown --

INLINE_B = {"strong", "b"}
INLINE_I = {"em", "i"}
CODEISH = {"code", "codeph", "parmname", "systemoutput", "msgph", "varname"}


def _inline(node, ctx) -> str:
    if isinstance(node, NavigableString):
        return str(node)
    if not isinstance(node, Tag):
        return ""
    n = node.name
    classes = (node.get("class") or [])
    if n in INLINE_B or "b" in classes or "uicontrol" in classes:
        inner = "".join(_inline(c, ctx) for c in node.children).strip()
        return f"**{inner}**" if inner else ""
    if n in INLINE_I or "i" in classes:
        inner = "".join(_inline(c, ctx) for c in node.children).strip()
        return f"*{inner}*" if inner else ""
    if n in CODEISH:
        return f"`{''.join(_inline(c, ctx) for c in node.children).strip()}`"
    if n == "a":
        href = node.get("href", "")
        txt = "".join(_inline(c, ctx) for c in node.children).strip() or href
        if href and not href.startswith(("http", "#", "mailto", "/")):
            if href.startswith("atlas."):
                href = f"{BASE}/docs/{href}"       # cross-guide relative ref
            else:
                href = urljoin(ctx["base"], href)
        return f"[{txt}]({href})" if href else txt
    if n == "br":
        return "\n"
    if n == "img":
        src = node.get("src", "")
        if src:
            src = src if src.startswith("http") else urljoin(ctx["base"], src)
            alt = node.get("alt", "image")
            return f"![{alt}]({src})"
        return ""
    if n == "span" and "title" in classes:   # note titles handled at block level
        return ""
    return "".join(_inline(c, ctx) for c in node.children)


def _btext(node, ctx) -> str:
    return re.sub(r"\s*\n\s*", " ", "".join(_inline(c, ctx) for c in node.children)).strip()


def _table_md(tb: Tag, ctx) -> str:
    rows = []
    head = tb.find("thead")
    if head:
        ths = head.find_all("th") or head.find_all("td")
        rows.append([_btext(th, ctx) for th in ths])
    body = tb.find("tbody") or tb
    for tr in body.find_all("tr"):
        tds = tr.find_all(["td", "th"])
        if tds:
            rows.append([_btext(td, ctx) for td in tds])
    if not rows:
        return ""
    ncol = max(len(r) for r in rows)
    rows = [r + [""] * (ncol - len(r)) for r in rows]
    out = ["| " + " | ".join(rows[0]) + " |", "|" + "---|" * ncol]
    for r in rows[1:]:
        out.append("| " + " | ".join(c.replace("|", "\\|") for c in r) + " |")
    return "\n".join(out) + "\n"


def _lang_of(pre: Tag) -> str:
    for cls in pre.get("class") or []:
        m = re.match(r"brush:\s*(\w+)", cls)
        if m:
            return {"plain": "", "java": "java", "xml": "xml", "html": "html",
                    "apex": "apex", "js": "javascript", "javascript": "javascript",
                    "sql": "sql", "soql": "sql"}.get(m.group(1).lower(), m.group(1).lower())
    return ""


def _render(el, ctx) -> str:
    if isinstance(el, NavigableString):
        t = str(el).strip()
        return f" {t} " if t else ""
    if not isinstance(el, Tag):
        return ""
    n = el.name
    classes = el.get("class") or []
    cs = " ".join(classes)
    if n in ("h1", "h2", "h3", "h4", "h5", "h6"):
        # heading level from helpHeadN class if present
        lvl = int(n[1])
        for c in classes:
            m = re.match(r"helpHead(\d)", c)
            if m:
                lvl = int(m.group(1))
                break
        return f"\n{'#' * lvl} {_btext(el, ctx)}\n"
    if n == "p":
        t = _btext(el, ctx)
        return f"\n{t}\n" if t else ""
    if n in ("ul", "ol"):
        lines = []
        for i, li in enumerate(el.find_all("li", recursive=False), 1):
            sub = ""
            for nested in li.find_all(["ul", "ol"], recursive=False):
                sub += "\n" + "\n".join("    " + l for l in _render(nested, ctx).splitlines())
                nested.extract()
            prefix = f"{i}." if n == "ol" else "-"
            lines.append(f"{prefix} {_btext(li, ctx)}{sub}")
        return "\n" + "\n".join(lines) + "\n"
    if n == "table":
        return "\n" + _table_md(el, ctx)
    if n == "pre":
        return f"\n```{_lang_of(el)}\n{el.get_text().strip()}\n```\n"
    if n == "dl":
        lines = []
        for dt in el.find_all("dt"):
            dd = dt.find_next_sibling("dd")
            lines.append(f"- **{_btext(dt, ctx)}**" + (f" — {_btext(dd, ctx)}" if dd else ""))
        return "\n" + "\n".join(lines) + "\n"
    if n == "blockquote" or (n == "div" and ("message" in classes or "note" in classes
                                             or "caution" in classes or "tip" in classes)):
        label = ""
        ttl = el.find(class_=re.compile("title|notetitle"))
        if ttl:
            label = ttl.get_text(strip=True)
            ttl.decompose()
        inner = re.sub(r"[ \t]*\n[ \t]*", "\n", _render_children(el, ctx))
        if inner.strip():
            return "\n" + "\n".join(
                ("> **" + label + ":** " if i == 0 and label else "> ") + l
                for i, l in enumerate(inner.strip().splitlines())) + "\n"
        return ""
    if n in ("section", "div", "figure", "span", "body", "main", "article",
             "conbody", "refbody", "taskbody", "concept", "reference"):
        return _render_children(el, ctx)
    if n in ("a", "code", "pre", "img", "br"):
        return _inline(el, ctx)
    # unknown: recurse
    return _render_children(el, ctx)


def _render_children(el, ctx) -> str:
    return "".join(_render(c, ctx) for c in el.children)


def legacy_html_to_markdown(content_html: str, base_url: str, doc_title: str) -> str:
    soup = BeautifulSoup(content_html, "html.parser")
    ctx = {"base": base_url}
    md = _render_children(soup, ctx)
    md = re.sub(r"[ \t]+\n", "\n", md)
    md = re.sub(r"\n{3,}", "\n\n", md).strip()
    if md.startswith(f"# {doc_title}"):
        md = md[len(f"# {doc_title}"):].lstrip()
    return f"# {doc_title}\n\n{md}\n" if md else ""


# ------------------------------------------------------------ guide TOCs --

def walk_toc(nodes, out):
    for n in nodes:
        if isinstance(n, dict):
            href = (n.get("a_attr") or {}).get("href")
            if href and ".htm" in str(href):
                out.append((str(href).split("#")[0], n.get("text", "")))
            walk_toc(n.get("children") or [], out)
    return out


def guide_pages(guide: str):
    """[(deliverable, doc_version, [(href, title)])] for one atlas guide."""
    j = fetch(f"{BASE}/docs/get_document/{guide}.meta", as_json=True)
    if not isinstance(j, dict) or "toc" not in j:
        return None
    deliverable = j.get("deliverable") or guide.split(".")[-2 if guide.endswith(".meta") else -1]
    doc_version = (j.get("version") or {}).get("doc_version", "")
    pages = []
    walk_toc(j.get("toc") or [], pages)
    return deliverable, doc_version, sorted(set(pages))


# --------------------------------------------------------------- sitemaps --

def sitemap_urls() -> set[str]:
    s = get_session()
    urls = set()
    for idx_url in [f"{BASE}/docs-atlas-sitemap.xml", f"{BASE}/docs/ssg-sitemap.xml"]:
        idx = s.get(idx_url, timeout=60).text
        for sub in re.findall(r"<loc>([^<]+)</loc>", idx):
            r = s.get(sub.strip(), timeout=120)
            urls |= set(l.strip() for l in re.findall(r"<loc>([^<]+)</loc>", r.text))
            time.sleep(0.1)
    return {u for u in urls if "/docs/" in u}


LOCALE_RE = re.compile(r"/docs/[a-z0-9\-]+/[a-z]{2}-[a-z]{2}/")


def norm_key(url: str) -> str:
    p = urlparse(url).path.rstrip("/")
    return re.sub(r"\.(md|html?|htm)$", "", p)


def md_storepath(url: str) -> str:
    p = urlparse(url).path
    return p.lstrip("/") if p.endswith(".md") else p.lstrip("/") + ".md"


# --------------------------------------------------------------- pipeline --

class Downloader:
    def __init__(self, workers: int):
        self.manifest_p = STATE / "manifest.json"
        self.manifest = json.loads(self.manifest_p.read_text(encoding="utf-8")) \
            if self.manifest_p.exists() else {}
        self.lock = Lock()
        self.workers = workers

    def mark(self, path: str, status: str):
        with self.lock:
            self.manifest[path] = status

    def known_ok(self, path: str) -> bool:
        if self.manifest.get(path, "").startswith("ok"):
            return True
        f = OUT / path
        return f.exists() and f.stat().st_size > 0

    def save(self, path: str, text: str):
        dest = OUT / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(text, encoding="utf-8", newline="\n")

    def fetch_md(self, url: str, store: str):
        if self.known_ok(store):
            return
        r = fetch(url)
        if r is None:
            self.mark(store, "no_md")
        elif isinstance(r, str) and r.startswith("__FAILED__"):
            self.mark(store, r.replace(" ", "_"))
        else:
            self.save(store, r)
            self.mark(store, "ok")

    def run(self, jobs, label: str, retry_passes: int = 2):
        """jobs: list of (store_path, thunk). Skips known-ok; re-tries failures."""
        todo = [(sp, fn) for sp, fn in jobs if not self.known_ok(sp)]
        print(f"[{label}] {len(jobs)} pages, {len(jobs) - len(todo)} already done, "
              f"{len(todo)} to fetch ({self.workers} workers)", flush=True)
        stats = Counter()
        if not todo:
            return stats
        done_total = 0

        def work(item):
            sp, fn = item
            try:
                status = fn()
            except Exception as e:  # noqa: BLE001
                status = f"fail_{repr(e)[:60]}"
            self.mark(sp, status)
            return item, status

        pending = todo
        for pass_no in range(1, retry_passes + 1):
            failed = []
            done = 0
            with ThreadPoolExecutor(max_workers=self.workers) as ex:
                for item, status in ex.map(work, pending):
                    stats[status] += 1
                    done += 1
                    if not status.startswith(("ok", "no_", "skip")):
                        failed.append(item)
                    if done % 100 == 0 or done == len(pending):
                        print(f"[{label}]   pass{pass_no} {done}/{len(pending)}  "
                              f"{dict(stats)}", flush=True)
            done_total += done
            pending = failed
            if not pending:
                break
            if pass_no < retry_passes:
                cooldown = 60
                print(f"[{label}]   {len(pending)} failed -> cooling down {cooldown}s, retrying",
                      flush=True)
                time.sleep(cooldown)
                stats -= Counter({s: 1 for s in []})  # keep cumulative counts simple
        self.flush()
        return stats

    def flush(self):
        self.manifest_p.write_text(json.dumps(self.manifest, indent=0, sort_keys=True),
                                   encoding="utf-8")


def build_md_job(url: str):
    store = md_storepath(url)

    def job():
        r = fetch(url)
        if r is None:
            return "no_md"
        if isinstance(r, str) and r.startswith("__FAILED__"):
            return r.replace(" ", "_")
        (OUT / store).parent.mkdir(parents=True, exist_ok=True)
        (OUT / store).write_text(r, encoding="utf-8", newline="\n")
        return "ok"
    return store, job


def atlas_jobs_for_guide(guide: str):
    """Build fetch jobs for every TOC page of one atlas guide."""
    guide_base = guide[:-5] if guide.endswith(".meta") else guide

    def build():
        meta = fetch(f"{BASE}/docs/get_document/{guide_base}.meta", as_json=True)
        if not isinstance(meta, dict) or "toc" not in meta:
            return [], meta
        deliverable = meta.get("deliverable") or guide_base.split(".")[-1]
        doc_version = (meta.get("version") or {}).get("doc_version", "")
        pages = walk_toc(meta.get("toc") or [], [])
        jobs = []
        canon_base = f"{BASE}/docs/{guide_base}/{deliverable}/"
        for href, title in pages:
            store = f"atlas/{deliverable}/{href[:-4]}.md"
            cu = f"{BASE}/docs/get_document_content/{deliverable}/{href}/en-us/{doc_version}"

            def job(cu=cu, href=href, title=title, store=store, canon_base=canon_base):
                j = fetch(cu, as_json=True)
                if j is None:
                    return "no_page"
                if not isinstance(j, dict):
                    return str(j).replace(" ", "_")[:40]
                content = j.get("content") or ""
                doc_title = j.get("title") or title or href
                if not content:
                    return "empty"
                md = legacy_html_to_markdown(content, canon_base, doc_title)
                if not md:
                    return "no_converted_content"
                (OUT / store).parent.mkdir(parents=True, exist_ok=True)
                (OUT / store).write_text(md, encoding="utf-8", newline="\n")
                return "ok"
            jobs.append((store, job))
        return jobs, meta

    jobs, meta = build()
    return jobs


def crawl_links(down: Downloader):
    link_re = re.compile(r"\]\((/docs/[^)\s]+\.md)\)")
    known = {k for k, v in down.manifest.items() if v.startswith("ok")}
    found = set()
    for f in OUT.rglob("*.md"):
        try:
            txt = f.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for m in link_re.finditer(txt):
            sp = m.group(1).lstrip("/")
            if sp not in known:
                found.add(sp)
    if found:
        print(f"[crawl] {len(found)} new linked pages")
        jobs = [build_md_job(BASE + "/" + sp) for sp in sorted(found)]
        down.run(jobs, "crawl")


def write_index(products: dict):
    lines = ["# Salesforce Developer Docs — Local Mirror", "",
             f"Mirror of developer.salesforce.com via official llms.txt markdown endpoints "
             f"and the docs content API. Generated {time.strftime('%Y-%m-%d')}.", ""]
    total = 0
    for slug in sorted(products, key=lambda s: -(len(products[s]["md"]) + len(products[s]["htm"]))):
        p = products[slug]
        n = len(p["md"]) + len(p["htm"])
        total += n
        lines.append(f"- **{p['title']}** (`{slug}`) — {n} pages")
    lines += ["", f"Total indexed: {total} pages.", "",
              "Atlas pages (Salesforce Product Documentation) are under `atlas/<deliverable>/`."]
    (OUT / "INDEX.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("INDEX.md written")


# ------------------------------------------------------------------- main --

def main():
    ap = argparse.ArgumentParser(description="Scrape developer.salesforce.com to Markdown")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--product", action="append", default=[], metavar="SLUG")
    ap.add_argument("--workers", "-w", type=int, default=8)
    ap.add_argument("--skip-sitemap", action="store_true")
    ap.add_argument("--skip-crawl", action="store_true")
    ap.add_argument("--limit", type=int, default=0, help="cap pages per product (testing)")
    ap.add_argument("--guides", metavar="SUBSTR", action="append", default=[],
                    help="only atlas guides whose id contains SUBSTR (testing)")
    args = ap.parse_args()

    STATE.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    down = Downloader(args.workers)

    print("[1/4] loading llms.txt product indexes (largest file ~6 MB, be patient)",
          flush=True)
    products = load_llms_products()
    print(f"      {len(products)} products indexed", flush=True)

    if args.list:
        for slug in sorted(products, key=lambda s: -(len(products[s]["md"]) + len(products[s]["htm"]))):
            p = products[slug]
            print(f"{len(p['md']):6} md + {len(p['htm']):6} htm  {slug:32} {p['title'][:50]}")
        return

    targets = list(products) if args.all else args.product
    if not targets:
        ap.error("need --all or --product <slug> (see --list)")
    total = Counter()

    for slug in targets:
        if slug not in products:
            print(f"unknown product slug: {slug} (see --list)")
            continue
        p = products[slug]
        md_urls = [u for _, u in p["md"]]
        if args.limit:
            md_urls = md_urls[:args.limit]
        print(f"[{slug}:md] {len(md_urls)} markdown pages", flush=True)
        jobs = [build_md_job(u) for u in md_urls]
        stats = down.run(jobs, f"{slug}:md")
        total += stats

        htm_urls = [u for _, u in p["htm"]]
        guides = set()
        for u in htm_urls:
            m = re.match(r"https://developer\.salesforce\.com/docs/(atlas\.[\w.\-]+\.meta)/", u)
            if m:
                guides.add(m.group(1))
        if args.guides:
            guides = {g for g in guides if any(s in g for s in args.guides)}
        if args.limit and htm_urls:
            guides = sorted(guides)[:1]
        print(f"[{slug}:htm] {len(guides)} atlas guides", flush=True)
        gi = 0
        for guide in sorted(guides):
            gi += 1
            try:
                jobs = atlas_jobs_for_guide(guide)
            except Exception as e:  # noqa: BLE001
                print(f"  guide {guide}: failed ({repr(e)[:80]})")
                continue
            stats = down.run(jobs, f"{guide} ({gi}/{len(guides)})")
            total += stats

    if not args.skip_sitemap and args.all:
        print("[2/4] sitemap discovery layer")
        try:
            urls = sitemap_urls()
            known = {norm_key(u) for p in products.values() for _, u in p["md"] + p["htm"]}
            extra = [u for u in sorted(urls)
                     if norm_key(u) not in known
                     and not LOCALE_RE.search(u)
                     and not down.known_ok(md_storepath(u))]
            print(f"      sitemap urls: {len(urls)}, english & not covered: {len(extra)}")
            md_extra = [u for u in extra if u.endswith((".md", ".html", ".htm"))]
            s, _ = down.run([build_md_job(u if u.endswith('.md')
                                          else (u + '.md' if not u.endswith('/') else u))
                             for u in md_extra], "sitemap")
            total += s
        except Exception as e:  # noqa: BLE001
            print("      sitemap layer failed (continuing):", repr(e)[:120])

    if not args.skip_crawl:
        print("[3/4] link-crawl self-healing layer")
        try:
            crawl_links(down)
        except Exception as e:  # noqa: BLE001
            print("      crawl layer failed (continuing):", repr(e)[:120])

    print("[4/4] writing index + stats")
    write_index(products)
    (STATE / "stats.json").write_text(json.dumps(
        {"last_run": time.strftime("%Y-%m-%d %H:%M:%S"), "totals": dict(total)},
        indent=1), encoding="utf-8")
    print("\n=== SUMMARY ===", dict(total))


if __name__ == "__main__":
    main()
