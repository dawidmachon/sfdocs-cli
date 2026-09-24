"""developer.salesforce.com/docs source.

Layers:
  1. llms.txt master index -> 47 product files.
     - .md entries: direct markdown fetch.
     - .htm entries: legacy "atlas" pages -> content API
       (get_document/<guide>.meta for deliverable/version/TOC, then
        get_document_content/<deliverable>/<page>.htm/en-us/<version>).
       The per-guide TOC is the ground truth (llms.txt has stale URLs).
  2. sitemaps for pages missing from llms.txt (English only).
  3. link-crawl of /docs/**.md references inside downloaded files.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import urljoin, urlparse

from ..convert import dita_to_markdown, lwr_html_to_markdown
from ..http import FetchClient, default_client
from ..store import DumpStore
from .base import Container, Page, Source, TreeNode

BASE = "https://developer.salesforce.com"
LOCALE_RE = re.compile(r"/docs/[a-z0-9\-]+/[a-z]{2}-[a-z]{2}/")

_GUIDE_RE = re.compile(
    r"https://developer\.salesforce\.com/docs/(atlas\.[\w.\-]+\.meta)/([^/]+)/([^/]+\.htm)")


def _norm_key(url: str) -> str:
    p = urlparse(url).path.rstrip("/")
    return re.sub(r"\.(md|html?|htm)$", "", p)


class DevDocsSource(Source):
    name = "dev"
    host = "developer.salesforce.com"

    def __init__(self, client: FetchClient | None = None, cache_dir: Path | None = None):
        self.client = client or default_client()
        self.cache_dir = Path(cache_dir) if cache_dir else None
        if self.cache_dir:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._products = None

    # ---------------------------------------------------------- indexes --

    def _fetch_json(self, url: str):
        res = self.client.get(url, as_json=True)
        return res.json if res.ok else None

    def products(self) -> list[dict]:
        if self._products is not None:
            return self._products
        res = self.client.get(f"{BASE}/docs/llms.txt")
        if not res.ok:
            raise RuntimeError(f"cannot load llms.txt: {res.status}")
        entries = re.findall(
            r"- \[([^\]]+)\]\(https://developer\.salesforce\.com/docs/llms-([a-z0-9\-]+)\.txt\)",
            res.text)
        out = []
        for title, slug in entries:
            pres = self.client.get(f"{BASE}/docs/llms-{slug}.txt")
            md, htm = [], []
            if pres.ok:
                md = re.findall(r"- \[([^\]]*)\]\(([^)]+\.md)\)", pres.text)
                htm = re.findall(r"- \[([^\]]*)\]\(([^)]+\.htm)\)", pres.text)
                if self.cache_dir:
                    (self.cache_dir / f"llms-{slug}.txt").write_text(
                        pres.text, encoding="utf-8")
            out.append({"slug": slug, "title": title, "md": md, "htm": htm,
                        "count": len(md) + len(htm)})
        self._products = out
        return out

    # ------------------------------------------------------------ pages --

    def iter_pages(self, container_id: str, limit: int | None = None) -> list[Page]:
        """Pages of one llms product. Atlas pages grouped by guide."""
        prod = next((p for p in self.products() if p["slug"] == container_id), None)
        if prod is None:
            raise KeyError(f"unknown product '{container_id}' (see `sfdocs products`)")
        pages: list[Page] = []
        for title, url in prod["md"]:
            p = urlparse(url).path.lstrip("/")
            pages.append(Page(key=url, title=title, url=url,
                              rel_path=p, container=container_id))
        by_guide: dict[str, list] = {}
        for title, url in prod["htm"]:
            m = _GUIDE_RE.match(url)
            if m:
                by_guide.setdefault(m.group(1), []).append((title, url, m.group(2)))
        for guide in sorted(by_guide):
            tree = self.guide_tree(guide)
            if not tree:
                continue
            deliverable = tree["deliverable"]
            known = {href for href, _ in tree["pages"]}
            for title, url, deliverable_unused in by_guide[guide]:
                page_name = url.rsplit("/", 1)[-1]
                if page_name not in known:
                    continue  # stale llms URL (page not in guide TOC)
                rel = f"atlas/{deliverable}/{page_name[:-4]}.md"
                pages.append(Page(key=page_name, title=title, url=url,
                                  rel_path=rel, container=container_id,
                                  extra={"guide": guide}))
        if limit:
            pages = pages[:limit]
        return pages

    # ------------------------------------------------------- guide TOCs --

    def guide_tree(self, guide: str, use_cache: bool = True) -> dict | None:
        """{guide, deliverable, doc_version, pages:[(href, title)]} or None."""
        guide = guide[:-5] if guide.endswith(".meta") else guide   # normalize
        cache_p = self.cache_dir / f"guidetoc-{guide}.json" if self.cache_dir else None
        if cache_p and use_cache and cache_p.exists():
            return json.loads(cache_p.read_text(encoding="utf-8"))
        j = self._fetch_json(f"{BASE}/docs/get_document/{guide}.meta")
        if not isinstance(j, dict) or "toc" not in j:
            return None
        pages: list[tuple[str, str]] = []

        def walk(nodes):
            for n in nodes or []:
                if isinstance(n, dict):
                    href = (n.get("a_attr") or {}).get("href")
                    if href and ".htm" in str(href):
                        pages.append((str(href).split("#")[0], n.get("text", "")))
                    walk(n.get("children") or [])

        walk(j.get("toc") or [])
        info = {"guide": guide,
                "deliverable": j.get("deliverable") or guide.split(".")[-2],
                "doc_version": (j.get("version") or {}).get("doc_version", ""),
                "title": j.get("doc_title") or j.get("title") or guide,
                "pages": sorted(set(pages))}
        if cache_p:
            cache_p.write_text(json.dumps(info, indent=1, ensure_ascii=False),
                               encoding="utf-8")
        return info

    def fetch_page(self, page: Page) -> str:
        if page.url.endswith(".md"):
            res = self.client.get(page.url)
            return res.text if res.ok else ""
        # atlas page via content API
        m = _GUIDE_RE.match(page.url) or _GUIDE_RE.match(
            page.url.replace(".htm", ".htm"))
        if not m:
            return ""
        guide, deliverable, page_name = m.group(1), m.group(2), m.group(3)
        tree = self.guide_tree(guide)
        doc_version = tree["doc_version"] if tree else ""
        j = self._fetch_json(
            f"{BASE}/docs/get_document_content/{deliverable}/{page_name}"
            f"/en-us/{doc_version}")
        if not isinstance(j, dict) or not j.get("content"):
            return ""
        base = f"{BASE}/docs/{guide}/{deliverable}/"
        return dita_to_markdown(j["content"], base, j.get("title") or page.title)

    def get_any_url(self, url: str) -> str:
        """Fetch any developer-docs URL: .md direct, atlas via API, SSR via LWR."""
        p = urlparse(url).path
        if p.endswith(".md"):
            res = self.client.get(url)
            return res.text if res.ok else ""
        if "/atlas." in p and p.endswith(".htm"):
            page = Page(key=p, url=url)
            return self.fetch_page(page)
        # new-style URL: try .md variant, then SSR HTML
        md_url = url.rstrip("/") + (".md" if not url.endswith(".md") else "")
        res = self.client.get(md_url)
        if res.ok:
            return res.text
        res = self.client.get(url if "." in p.rsplit("/", 1)[-1] else url + ".html")
        if res.ok:
            return lwr_html_to_markdown(res.text, url)
        return ""

    # ------------------------------------------------------------- tree --

    def containers(self) -> list[Container]:
        return [Container(id=p["slug"], title=p["title"], source=self.name,
                          count=p["count"]) for p in self.products()]

    def tree(self, container_id: str | None = None, deep: bool = False) -> TreeNode:
        root = TreeNode(label="developer.salesforce.com/docs", kind="group",
                        count=sum(p["count"] for p in self.products()))
        for p in self.products():
            if container_id and p["slug"] != container_id:
                continue
            node = TreeNode(label=f"{p['title']} ({p['slug']})", kind="group",
                            id=p["slug"], count=p["count"])
            md_children: dict[str, TreeNode] = {}
            for title, url in p["md"]:
                parts = urlparse(url).path.lstrip("/").split("/")
                group_key = "/".join(parts[:4]) if len(parts) > 4 else ""
                g = md_children.setdefault(
                    group_key, TreeNode(label=group_key or "(root)", kind="group"))
                g.children.append(TreeNode(label=title or url.rsplit("/", 1)[-1],
                                           kind="page", id=url))
            node.children.extend(md_children.values())
            by_guide: dict[str, list] = {}
            for title, url in p["htm"]:
                m = _GUIDE_RE.match(url)
                if m:
                    by_guide.setdefault(m.group(1), []).append((title, url))
            for guide in sorted(by_guide):
                entries = by_guide[guide]
                gnode = TreeNode(label=guide, kind="group", id=guide,
                                 count=len(entries))
                if deep:
                    tree = self.guide_tree(guide)
                    if tree:
                        gnode.label = f"{guide} — {tree['title']}"
                        gnode.count = len(tree["pages"])
                        for href, title in tree["pages"]:
                            gnode.children.append(TreeNode(
                                label=title or href, kind="page",
                                id=f"{BASE}/docs/{guide}/{tree['deliverable']}/{href}"))
                    else:
                        gnode.label += " (TOC unavailable)"
                else:
                    for title, url in entries[:50]:
                        gnode.children.append(TreeNode(label=title or url, kind="page",
                                                       id=url))
                    if len(entries) > 50:
                        gnode.children.append(TreeNode(
                            label=f"… {len(entries) - 50} more (use --deep)",
                            kind="group"))
                node.children.append(gnode)
            root.children.append(node)
        return root

    # ----------------------------------------------------------- sitemaps --

    def sitemap_extra_urls(self) -> list[str]:
        """English doc URLs found in sitemaps but absent from llms.txt."""
        known: set[str] = set()
        for p in self.products():
            for _, u in p["md"] + p["htm"]:
                known.add(_norm_key(u))
        urls = set()
        for idx in [f"{BASE}/docs-atlas-sitemap.xml", f"{BASE}/docs/ssg-sitemap.xml"]:
            res = self.client.get(idx)
            if not res.ok:
                continue
            for sub in re.findall(r"<loc>([^<]+)</loc>", res.text):
                sres = self.client.get(sub.strip())
                if sres.ok:
                    urls |= {l.strip() for l in
                             re.findall(r"<loc>([^<]+)</loc>", sres.text)}
        extra = []
        for u in sorted(urls):
            if not u.endswith(".htm"):
                continue
            if LOCALE_RE.search(u):
                continue
            if _norm_key(u) not in known:
                extra.append(u)
        return extra

    # --------------------------------------------------------- link crawl --

    def crawl_links(self, store: DumpStore, max_new: int = 5000) -> dict:
        """Self-healing layer: fetch /docs/**.md pages referenced by already
        downloaded files but not yet in the manifest."""
        link_re = re.compile(r"\]\((/docs/[^)\s]+\.md)\)")
        known = {k for k, v in store.manifest.items() if v.startswith("ok")}
        found = set()
        for f in store.root.rglob("*.md"):
            try:
                txt = f.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            for m in link_re.finditer(txt):
                sp = m.group(1).lstrip("/")
                if sp not in known:
                    found.add(sp)
        found = sorted(found)[:max_new]
        if not found:
            return {}
        print(f"[crawl] {len(found)} new linked pages", flush=True)
        stats: dict[str, int] = {}

        def work(sp: str) -> str:
            res = self.client.get(f"{BASE}/{sp}")
            if not res.ok:
                return "no_md" if res.status == "not_found" else res.status
            store.write(sp, res.text)
            store.mark(sp, "ok")
            return "ok"

        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=8) as ex:
            for st in ex.map(work, found):
                stats[st] = stats.get(st, 0) + 1
        store.flush()
        return stats


def make_dump_jobs_dev(source: DevDocsSource, container_id: str,
                       store: DumpStore, guides: list[str] | None = None,
                       limit: int | None = None):
    """Build (rel_path, callable) dump jobs for one llms product.
    The guide filter is applied before the limit so
    `--guides apexref --limit 5` gives 5 pages of that guide."""
    pages = source.iter_pages(container_id)
    if guides:
        pages = [p for p in pages
                 if any(g in (p.extra.get("guide") or p.rel_path) for g in guides)]
    if limit:
        pages = pages[:limit]
    jobs = []
    for page in pages:
        if page.url.endswith(".md"):
            def job(url=page.url, rel=page.rel_path):
                res = source.client.get(url)
                if not res.ok:
                    return "no_md" if res.status == "not_found" else res.status
                store.write(rel, res.text)
                return "ok"
        else:
            def job(page=page):
                md = source.fetch_page(page)
                if not md:
                    return "no_content"
                store.write(page.rel_path, md)
                return "ok"
        jobs.append((page.rel_path, job))
    return jobs
