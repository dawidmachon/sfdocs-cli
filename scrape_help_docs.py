#!/usr/bin/env python3
"""
Scrape help.salesforce.com articles (per product area) to Markdown.

Usage:
  python scrape_help_docs.py --list                 # show known product areas
  python scrape_help_docs.py --product data         # scrape one area
  python scrape_help_docs.py --product mktg --workers 8
  python scrape_help_docs.py --all                  # scrape every known area
  python scrape_help_docs.py --product service --refetch service.foo.htm

Every area is resumable: progress lives in help_markdown/<product>/manifest.json,
already-fetched articles are skipped on rerun.

How it works (validated):
  * help.salesforce.com is a Lightning/Aura SPA - no SSR content, no legacy
    plain-HTML endpoint, crawler UAs get 403.
  * The SPA fetches article content via an Aura POST to /s/sfsites/aura with:
      action  = aura://ApexActionController/ACTION$execute
      params  = { classname: Help_ArticleDataController, method: getData,
                  articleParameters: { urlName, language, release,
                                       requestedArticleType: HelpDocs,
                                       requestedArticleTypeNumber: 5 } }
      context = { fwuid: <from any page shell>, ... }, token = null (guest)
    Response: actions[0].returnValue.returnValue.record with
      Content__c (full XHTML article), Title__c, Published_Date__c,
      ToC_Topic_Id__c (parent book), Version__c, ...
  * Enumeration: /apex/Help_SiteMapExternal?page=N&producttype=<pt> (100/page)
    PLUS link-crawling article bodies (sitemap misses child pages).
  * TLS: curl_cffi impersonate='chrome' (plain requests get 403).
"""
from __future__ import annotations

import argparse
import json
import random
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from threading import Lock
from urllib.parse import urljoin

from bs4 import BeautifulSoup, NavigableString, Tag
from curl_cffi import requests

BASE = "https://help.salesforce.com"
FWUID_DEFAULT = "UlhVUlZGb3VNNThUSF93enFiWnBWUWtVMjdnTGFERUU2S3FfSVdrcU92bkExNS4zLjE2MDc"
RELEASE = "264.0.0"
ROOT = Path(__file__).parent
HELP_DIR = ROOT / "help_markdown"

# product areas (producttype as used in Help_SiteMapExternal)
PRODUCTS = {
    "mktg": "Marketing Cloud Engagement (incl. Account Engagement/Pardot, Intelligence, Personalization)",
    "data": "Data Cloud / Data 360",
    "service": "Service Cloud",
    "sales": "Sales Cloud",
    "platform": "Salesforce Platform",
    "experience": "Experience Cloud",
    "commerce": "Commerce Cloud",
    "analytics": "Analytics (CRM Analytics / Tableau)",
    "ai": "Agentforce / Einstein AI",
    "xcloud": "Industry Clouds (XCloud index)",
    "ind": "Industries (largest - vertical products)",
    "cc": "Channel Center / partner cloud",
    "slack": "Slack",
    "sfdo": "Nonprofit / Education Cloud",
}

WORKERS_DEFAULT = 6
MAX_RETRIES = 4

AURA_CTX = json.dumps({"mode": "PROD", "fwuid": FWUID_DEFAULT, "app": "siteforce:communityApp",
                       "loaded": {}, "dn": [], "globals": {}, "uad": True})

_lock = Lock()
_counter = [100]


def get_session():
    import threading
    s = getattr(threading.current_thread(), "_sf_session", None)
    if s is None:
        s = requests.Session(impersonate="chrome")
        threading.current_thread()._sf_session = s
    return s


def next_r():
    with _lock:
        _counter[0] += 1
        return _counter[0]


def fetch_article(urlname: str):
    """Return record dict for one article, or {'__error__': reason}."""
    params = {"namespace": "", "classname": "Help_ArticleDataController", "method": "getData",
              "params": {"articleParameters": {"urlName": urlname, "language": "en_US",
                                               "release": RELEASE, "requestedArticleType": "HelpDocs",
                                               "requestedArticleTypeNumber": "5"}},
              "cacheable": False, "isContinuation": False}
    msg = {"actions": [{"id": "1;a", "descriptor": "aura://ApexActionController/ACTION$execute",
                        "callingDescriptor": "UNKNOWN", "params": params}]}
    s = get_session()
    last = "unknown"
    for attempt in range(MAX_RETRIES):
        try:
            r = s.post(
                f"{BASE}/s/sfsites/aura?r={next_r()}&aura.ApexAction.execute=1",
                headers={"Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
                         "Origin": BASE, "Referer": f"{BASE}/s/articleView?id={urlname}&type=5",
                         "X-Requested-With": "XMLHttpRequest"},
                data={"message": json.dumps(msg), "aura.context": AURA_CTX, "aura.token": "null"},
                timeout=60)
            if r.status_code == 403:
                time.sleep(2 * (attempt + 1) + random.random() * 2)
                last = "http_403"
                continue
            if r.status_code != 200:
                time.sleep(1 + attempt)
                last = f"http_{r.status_code}"
                continue
            a0 = r.json()["actions"][0]
            if a0.get("state") != "SUCCESS":
                err = str(a0.get("error"))[:200]
                if "No apex action" in err:
                    return {"__error__": "action_rejected"}
                time.sleep(1 + attempt)
                last = "aura_error"
                continue
            rv = a0["returnValue"]["returnValue"]
            if rv.get("type") == "NotFound":
                return {"__error__": "not_found"}
            return rv["record"]
        except Exception as e:  # noqa: BLE001
            last = repr(e)
            time.sleep(1.5 * (attempt + 1))
    return {"__error__": last}


# ---------------------------------------------------------------- markdown --

def tag_text(node) -> str:
    if isinstance(node, NavigableString):
        return str(node)
    if not isinstance(node, Tag):
        return ""
    name = node.name
    if name in ("strong", "b"):
        inner = "".join(tag_text(c) for c in node.children).strip()
        return f"**{inner}**" if inner else ""
    if name in ("em", "i"):
        inner = "".join(tag_text(c) for c in node.children).strip()
        return f"*{inner}*" if inner else ""
    if name == "code":
        return f"`{''.join(tag_text(c) for c in node.children).strip()}`"
    if name == "a":
        href = node.get("href", "")
        txt = "".join(tag_text(c) for c in node.children).strip() or href
        if href and not href.startswith(("http", "/", "#")):
            href = urljoin(f"{BASE}/s/", href)
        if href.startswith("/"):
            href = BASE + href
        return f"[{txt}]({href})" if href else txt
    if name == "br":
        return "\n"
    if name == "img":
        src = node.get("src", "")
        return f"![image]({src})" if src else ""
    return "".join(tag_text(c) for c in node.children)


def block_text(node) -> str:
    t = "".join(tag_text(c) for c in node.children)
    return re.sub(r"\s*\n\s*", " ", t).strip()


def convert_table(tb: Tag) -> str:
    head = tb.find("thead")
    rows = []
    if head:
        ths = head.find_all("th")
        rows.append([block_text(th) for th in ths])
    body = tb.find("tbody") or tb
    for tr in body.find_all("tr"):
        tds = tr.find_all(["td", "th"])
        if tds:
            rows.append([block_text(td) for td in tds])
    if not rows:
        return ""
    ncol = max(len(r) for r in rows)
    rows = [r + [""] * (ncol - len(r)) for r in rows]
    out = ["| " + " | ".join(rows[0]) + " |", "|" + "---|" * ncol]
    for r in rows[1:]:
        out.append("| " + " | ".join(c.replace("|", "\\|") for c in r) + " |")
    return "\n".join(out) + "\n"


def render_block(el: Tag) -> str:
    name = el.name
    if name in ("h1", "h2", "h3", "h4", "h5", "h6"):
        return f"\n{'#' * int(name[1])} {block_text(el)}\n"
    if name == "p":
        txt = block_text(el)
        return f"\n{txt}\n" if txt else ""
    if name in ("ul", "ol"):
        lines = []
        for i, li in enumerate(el.find_all("li", recursive=False), 1):
            prefix = f"{i}." if name == "ol" else "-"
            sub = ""
            for n in li.find_all(["ul", "ol"], recursive=False):
                sub += "\n" + "\n".join("    " + l for l in render_block(n).splitlines())
                n.extract()
            lines.append(f"{prefix} {block_text(li)}{sub}")
        return "\n" + "\n".join(lines) + "\n"
    if name == "table":
        return "\n" + convert_table(el)
    if name == "pre":
        code = el.get_text()
        lang = ""
        for cls in el.get("class", []) or []:
            if cls.startswith(("language-", "lang-")):
                lang = cls.split("-", 1)[1]
        return f"\n```{lang}\n{code.strip()}\n```\n"
    if name == "dl":
        lines = []
        for dt in el.find_all("dt"):
            dd = dt.find_next_sibling("dd")
            lines.append(f"- **{block_text(dt)}**" + (f" — {block_text(dd)}" if dd else ""))
        return "\n" + "\n".join(lines) + "\n"
    if name == "blockquote":
        return "\n" + "\n".join("> " + l for l in render_children(el).splitlines()) + "\n"
    if name in ("div", "section", "figure", "span", "body", "main", "article"):
        classes = " ".join(el.get("class", []) or [])
        if "slds-box" in classes:  # callout box
            label_m = el.find(class_="slds-text-title_caps")
            label = label_m.get_text(strip=True) if label_m else ""
            for img in el.find_all("img", src=re.compile("icon_")):
                img.decompose()
            if label_m:
                label_m.decompose()
            inner = render_children(el)
            inner = re.sub(r"[ \t]*\n[ \t]*", "\n", inner)
            if inner.strip():
                quoted = "\n".join(("> **" + label + ":** " if i == 0 and label else "> ") + l
                                   for i, l in enumerate(inner.strip().splitlines()))
                return "\n" + quoted + "\n"
        return render_children(el)
    return render_children(el)


def render_children(el: Tag) -> str:
    parts = []
    for c in el.children:
        if isinstance(c, Tag):
            if c.name == "ol" and "slds-breadcrumb" in " ".join(c.get("class", []) or []):
                continue
            parts.append(render_block(c))
        elif isinstance(c, NavigableString):
            t = str(c).strip()
            if t:
                parts.append(" " + t + " ")
    return "".join(parts)


def xhtml_to_markdown(content: str, title: str) -> str:
    soup = BeautifulSoup(content, "html.parser")
    body = soup.find("body") or soup
    for sel in [("ol", {"class": "slds-breadcrumb"}), ("script", {}), ("style", {}),
                ("p", {"class": "slds-assistive-text"})]:
        for x in body.find_all(sel[0], sel[1]):
            x.decompose()
    md = render_children(body)
    md = re.sub(r"\n{3,}", "\n\n", md).strip()
    if md.startswith(f"# {title}"):
        md = md[len(f"# {title}"):].lstrip()
    return f"# {title}\n\n{md}\n"


# ------------------------------------------------------------- enumeration --

def sitemap_ids(pt: str) -> set[str]:
    ids, page, net_fails = set(), 1, 0
    while True:
        try:
            r = get_session().get(
                f"{BASE}/apex/Help_SiteMapExternal?page={page}&producttype={pt}",
                impersonate="chrome", timeout=90)
        except Exception:  # noqa: BLE001   # transient network error: retry
            net_fails += 1
            if net_fails > 6:
                print(f"[{pt}] sitemap walk aborted after {net_fails} network errors "
                      f"(have {len(ids)} ids so far)")
                return ids
            time.sleep(3 * net_fails)
            continue
        locs = re.findall(r"<loc>([^<]+)", r.text)
        found = {m.group(1) for u in locs if (m := re.search(r"id=([a-zA-Z0-9_.]+\.htm)", u))}
        if not found:
            break
        ids |= found
        page += 1
        time.sleep(0.15)
    return ids


ARTICLE_LINK = re.compile(r"id=([a-zA-Z0-9_.]+\.htm)")


def links_in(content: str, pt: str) -> set[str]:
    return {x for x in ARTICLE_LINK.findall(content) if x.startswith(pt + ".")}


# -------------------------------------------------------------------- main --

def scrape_product(pt: str, workers: int, refetch: list[str] | None = None) -> dict:
    out = HELP_DIR / pt
    out.mkdir(parents=True, exist_ok=True)
    manifest_path = out / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
    manifest = {u: (v if isinstance(v, str) else f"fail_{v.get('__error__', 'unknown')}")
                for u, v in manifest.items()}
    pages_meta = {}

    print(f"[{pt}] enumerating sitemap")
    ids = sitemap_ids(pt)
    print(f"[{pt}] {len(ids)} ids from sitemap, {sum(1 for v in manifest.values() if v.startswith('ok'))} already fetched")

    for u in (refetch or []):
        manifest.pop(u, None)
    todo = sorted(i for i in ids if not manifest.get(i, "").startswith("ok"))

    def work(urlname):
        for attempt in range(2):
            rec = fetch_article(urlname)
            err = rec.get("__error__")
            if err == "action_rejected" and attempt == 0:
                time.sleep(3)
                continue
            if err:
                return urlname, f"fail_{err}", None
            content = rec.get("Content__c", "")
            title = rec.get("Title__c", urlname)
            meta = {k: rec.get(k) for k in ("Title__c", "Published_Date__c",
                                            "ToC_Topic_Id__c", "Version__c",
                                            "Helpsiteurl__c", "Content_Length__c")}
            meta["links"] = sorted(links_in(content, pt))
            md = xhtml_to_markdown(content, title)
            dest = out / (urlname[:-4] + ".md")
            fm = "---\n" + "".join(f"{k}: {v}\n" for k, v in meta.items() if k != "links")
            fm += f"id: {urlname}\n---\n"
            dest.write_text(fm + "\n" + md, encoding="utf-8", newline="\n")
            return urlname, "ok", meta
        return urlname, "fail_action_rejected", None

    if todo:
        print(f"[{pt}] fetching {len(todo)} articles ({workers} workers)")
        done = 0
        with ThreadPoolExecutor(max_workers=workers) as ex:
            futs = {ex.submit(work, it): it for it in todo}
            for fut in as_completed(futs):
                urlname, status, meta = fut.result()
                manifest[urlname] = status
                if meta:
                    pages_meta[urlname] = meta
                done += 1
                if done % 250 == 0 or not status.startswith("ok"):
                    print(f"[{pt}]   {done}/{len(todo)}  {status}  {urlname}")

    # link-crawl pass for pages missing from sitemap
    new_ids = set()
    for meta in pages_meta.values():
        new_ids |= {l for l in meta.get("links", []) if not manifest.get(l, "").startswith("ok")}
    if new_ids:
        print(f"[{pt}] crawl pass: {len(new_ids)} extra ids not in sitemap")
        with ThreadPoolExecutor(max_workers=workers) as ex:
            for urlname, status, meta in ex.map(work, sorted(new_ids)):
                manifest[urlname] = status
                if meta:
                    pages_meta[urlname] = meta

    # write per-product state + index
    manifest_path.write_text(json.dumps(manifest, indent=1, sort_keys=True), encoding="utf-8")

    fm_re = re.compile(r"^---\n(.*?)\n---\n", re.S)
    for f in out.glob("*.md"):
        m = fm_re.match(f.read_text(encoding="utf-8"))
        if not m:
            continue
        meta = dict(line.split(": ", 1) for line in m.group(1).splitlines() if ": " in line)
        meta.setdefault("Title__c", f.stem)
        pages_meta.setdefault(f.stem + ".htm", meta)

    (out / "toc.json").write_text(
        json.dumps({"product": pt, "pages": pages_meta}, indent=1, sort_keys=True), encoding="utf-8")

    books = {}
    for fname, m in sorted(pages_meta.items()):
        books.setdefault(m.get("ToC_Topic_Id__c") or "(no book)", []).append(m.get("Title__c", fname))
    lines = [f"# Salesforce Help - {PRODUCTS.get(pt, pt)}", "",
             f"{len(pages_meta)} articles. Grouped by parent book (`ToC_Topic_Id__c`).", ""]
    for book, arts in sorted(books.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        lines.append(f"## {book} ({len(arts)} pages)")
        lines += [f"- {a}" for a in arts]
        lines.append("")
    (out / "INDEX.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    ok = sum(1 for v in manifest.values() if v.startswith("ok"))
    fails = {u: v for u, v in manifest.items() if not v.startswith("ok")}
    print(f"[{pt}] done: {ok} ok, {len(fails)} fails -> {out}")
    return {"ok": ok, "fails": fails, "dir": out}


def main():
    ap = argparse.ArgumentParser(description="Scrape help.salesforce.com product docs to Markdown")
    ap.add_argument("--product", "-p", choices=sorted(PRODUCTS), help="product area to scrape")
    ap.add_argument("--all", action="store_true", help="scrape all known product areas")
    ap.add_argument("--workers", "-w", type=int, default=WORKERS_DEFAULT)
    ap.add_argument("--list", action="store_true", help="list product areas and exit")
    ap.add_argument("--refetch", nargs="*", help="article ids to force-refetch")
    args = ap.parse_args()

    if args.list:
        for k in sorted(PRODUCTS):
            print(f"{k:12} {PRODUCTS[k]}")
        return
    if not args.product and not args.all:
        ap.error("need --product <pt> or --all")

    targets = sorted(PRODUCTS) if args.all else [args.product]
    report = {}
    for pt in targets:
        report[pt] = scrape_product(pt, args.workers, args.refetch)

    total_fail = sum(len(r["fails"]) for r in report.values())
    print("\n=== SUMMARY ===")
    for pt, r in report.items():
        nf = sum(1 for v in r["fails"].values() if v == "fail_not_found")
        other = len(r["fails"]) - nf
        print(f"{pt:12} ok={r['ok']:6} fails={len(r['fails']):4} (not_found={nf}, other={other})")
    if total_fail:
        print(f"note: fail_not_found entries are dead sitemap links (removed on the site).")


if __name__ == "__main__":
    main()
