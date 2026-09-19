"""
Help portal (help.salesforce.com) scraper implementation.
Uses Aura XHR replay — no browser needed.
"""
from __future__ import annotations

import html
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Iterator

from .http import BrowserSession
from .convert import convert_help_xhtml


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
STATE_DIR = Path(__file__).parent.parent / "help_markdown"
SITEMAP_FMT = "https://help.salesforce.com/apex/Help_SiteMapExternal?page={page}&producttype={area}"
AURA_URL   = "https://help.salesforce.com/s/sfsites/aura?r={ctr}&aura.ApexAction.execute=1"
FWUID      = "UlhVUlZGb3VNNThUSF93enFiWnBWUWtVMjdnTGFERUU2S3FfSVdrcU92bkExNS4zLjE2MDc"
RELEASE    = "264.0.0"
LANGUAGE   = "en_US"
ART_TYPE   = "HelpDocs"
ART_TYPE_N = "5"


# ---------------------------------------------------------------------------
# XHR Replay
# ---------------------------------------------------------------------------

def build_aura_payload(url_name: str, *, ctr: int = 1) -> dict:
    """Build the Aura POST payload for getData."""
    action = {
        "descriptor": "aura://ApexActionController/ACTION$execute",
        "callingDescriptor": "UNKNOWN",
        "params": {
            "namespace": "",
            "classname": "Help_ArticleDataController",
            "method": "getData",
            "params": {
                "articleParameters": {
                    "urlName":       url_name,
                    "language":      LANGUAGE,
                    "release":       RELEASE,
                    "requestedArticleType": ART_TYPE,
                    "requestedArticleTypeNumber": ART_TYPE_N,
                }
            },
        },
    }
    context = {
        "mode": "PROD", "fwuid": FWUID,
        "app": "siteforce:communityApp",
        "loaded":  {"APPLICATION@markup://siteforce:communityApp": "1"},
        "dn": [], "globals": {}, "uad": True,
    }
    return {
        "message": json.dumps({"actions": [action]}, separators=(",", ":")),
        "aura.context": json.dumps(context, separators=(",", ":")),
        "aura.token":  "null",
        "pageUrl":     f"https://help.salesforce.com/s/articleView?id={url_name}&type=5",
    }


# ---------------------------------------------------------------------------
# Downloader
# ---------------------------------------------------------------------------

class HelpDownloader:
    """Downloads and converts help.salesforce.com articles for one area."""

    def __init__(self, area: str, session: BrowserSession | None = None, workers: int = 8):
        self.area    = area
        self.session = session or BrowserSession()
        self.workers = workers
        self.state_dir = STATE_DIR / area
        self.state_dir.mkdir(parents=True, exist_ok=True)

        self.manifest_path = self.state_dir / "manifest.json"
        self.toc_path      = self.state_dir / "toc.json"
        self.manifest: dict[str, str] = {}
        self.stats: dict[str, int] = {}

    # ------------------------------------------------------------------
    # Manifest
    # ------------------------------------------------------------------
    def _load_manifest(self):
        if self.manifest_path.exists():
            raw = json.loads(self.manifest_path.read_text(encoding="utf-8"))
            # Support both old dict-values and new string-values
            self.manifest = {}
            for k, v in raw.items():
                self.manifest[k] = str(v) if isinstance(v, dict) else v

    def _save_manifest(self):
        self.manifest_path.write_text(
            json.dumps(self.manifest, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    def _known_ok(self, article_id: str) -> bool:
        return self.manifest.get(article_id, "").startswith("ok")

    # ------------------------------------------------------------------
    # Discovery: sitemap
    # ------------------------------------------------------------------
    def _discover_sitemap(self) -> list[str]:
        """Walk the sitemap for this area. Returns list of article ids."""
        ids = []
        page = 1
        while True:
            url = SITEMAP_FMT.format(page=page, area=self.area)
            r = self.session.get(url, timeout=30)
            if r.status_code != 200:
                break
            found = re.findall(
                r"<loc>https://help\.salesforce\.com/s/articleView\?id=([^<&]+?)&amp;type=5</loc>",
                r.text,
            )
            if not found:
                # Try without &amp;
                found = re.findall(
                    r"<loc>https://help\.salesforce\.com/s/articleView\?id=([^<]+?)</loc>",
                    r.text,
                )
                found = [f for f in found if self.area in f]
            if not found:
                break
            ids.extend(f"{self.area}.{i}" for i in found)
            page += 1
        return ids

    # ------------------------------------------------------------------
    # Discovery: link crawl (supplementary)
    # ------------------------------------------------------------------
    def _crawl_links(self, known_ids: set[str]) -> list[str]:
        """Follow article links to find child pages not in sitemap."""
        extra = []
        to_check = list(known_ids)[:100]  # sample
        for aid in to_check:
            if self._known_ok(aid):
                try:
                    content = self._fetch_raw(aid)
                    if not content:
                        continue
                    found = re.findall(
                        r'href=["\']/apex/HTViewHelpDoc\?id=([^"\'&]+)',
                        content,
                    )
                    for f in found:
                        full = f"{self.area}.{f}"
                        if full not in known_ids:
                            known_ids.add(full)
                            extra.append(full)
                except Exception:
                    pass
        return extra

    # ------------------------------------------------------------------
    # HTTP
    # ------------------------------------------------------------------
    def _ctr(self) -> Iterator[int]:
        n = 1
        while True:
            yield n
            n += 1

    def _fetch_raw(self, article_id: str) -> str | None:
        """Fetch raw XHTML content for one article."""
        ctr_gen = self._ctr()
        for attempt in range(4):
            ctr = next(ctr_gen)
            payload = build_aura_payload(article_id, ctr=ctr)
            try:
                r = self.session.post(
                    AURA_URL.format(ctr=ctr),
                    data=payload,
                    headers={"Content-Type": "application/x-www-form-urlencoded"},
                    timeout=60,
                )
            except Exception:
                time.sleep(2 ** attempt)
                continue
            if r.status_code != 200:
                time.sleep(2 ** attempt)
                continue
            try:
                data = r.json()
            except Exception:
                time.sleep(1)
                continue
            actions = data.get("actions", [])
            if not actions:
                continue
            rv = actions[0].get("returnValue", {})
            if not rv:
                continue
            inner = rv.get("returnValue", {})
            if inner.get("type") == "NotFound":
                return None
            record = inner.get("record", {})
            content = record.get("Content__c", "")
            return content
        return None

    def _do_one(self, article_id: str) -> tuple[str, str, dict | None]:
        """Fetch + convert one article. Returns (id, status, front_matter)."""
        content = self._fetch_raw(article_id)
        if content is None:
            return article_id, "not_found", None

        # Parse metadata
        record = {}
        # Re-fetch just the metadata (lightweight)
        ctr_gen = self._ctr()
        for _ in range(2):
            ctr = next(ctr_gen)
            payload = build_aura_payload(article_id, ctr=ctr)
            r = self.session.post(
                AURA_URL.format(ctr=ctr),
                data=payload,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                timeout=30,
            )
            if r.status_code == 200:
                try:
                    data = r.json()
                    actions = data.get("actions", [])
                    if actions:
                        inner = actions[0].get("returnValue", {}).get("returnValue", {})
                        record = inner.get("record", {}) or {}
                        break
                except Exception:
                    pass

        title = html.unescape(record.get("Title__c", article_id))
        toc_topic  = record.get("ToC_Topic_Id__c", "")
        topic_id  = record.get("Topic_Id__c", "")
        published = record.get("Published_Date__c", "")
        cached    = record.get("Cached_Date__c", "")
        version   = record.get("Version__c", "")
        url_sf    = record.get("Helpsiteurl__c", "")
        c_len     = record.get("Content_Length__c", "")

        # Convert
        md = convert_help_xhtml(content)
        body = _build_front_matter(title, article_id, toc_topic, topic_id,
                                   published, cached, version, url_sf, c_len) + md

        # Save
        slug = article_id[len(self.area) + 1:] if article_id.startswith(self.area + ".") else article_id
        out_path = self.state_dir / f"{slug}.md"
        out_path.write_text(body, encoding="utf-8")

        fm = {"title": title, "published": published, "toc_topic": toc_topic}
        return article_id, "ok", fm

    # ------------------------------------------------------------------
    # TOC building
    # ------------------------------------------------------------------
    def _build_toc(self) -> dict[str, list[dict]]:
        """Build {book: [articles]} TOC from manifest + front matter."""
        by_book: dict[str, list[dict]] = {}
        toc_path = self.state_dir / "toc.json"
        if toc_path.exists():
            by_book = json.loads(toc_path.read_text(encoding="utf-8"))

        for md_path in self.state_dir.glob("*.md"):
            fm = _read_front_matter(md_path)
            if not fm:
                continue
            book = fm.get("toc_topic", "uncategorized")
            entry = {
                "id":    fm.get("id", md_path.stem),
                "title": fm.get("title", md_path.stem),
            }
            if book not in by_book:
                by_book[book] = []
            if entry not in by_book[book]:
                by_book[book].append(entry)
        return by_book

    def _write_index(self, toc: dict):
        lines = ["# Index\n"]
        for book, arts in sorted(toc.items()):
            lines.append(f"\n## {book}\n")
            for art in sorted(arts, key=lambda x: x.get("title", "")):
                slug = art["id"]
                lines.append(f"- [{art['title']}]({slug}.md)\n")
        idx_path = self.state_dir / "INDEX.md"
        idx_path.write_text("".join(lines), encoding="utf-8")

    # ------------------------------------------------------------------
    # Run
    # ------------------------------------------------------------------
    def run(self, resume: bool = True, reindex: bool = False):
        self._load_manifest()
        print(f"[{self.area}] discovering articles...")
        all_ids = self._discover_sitemap()
        self.stats = {"ok": 0, "not_found": 0}

        if resume:
            self.stats = {"ok": 0, "not_found": 0}
            for v in self.manifest.values():
                s = str(v)
                if s.startswith("ok"):
                    self.stats["ok"] += 1
                elif "not_found" in s:
                    self.stats["not_found"] += 1

        todo = [aid for aid in all_ids if resume and self._known_ok(aid)]
        if not todo:
            todo = all_ids

        print(f"[{self.area}] {len(todo)} to fetch ({self.stats.get('ok', 0)} cached)")

        done = 0
        with ThreadPoolExecutor(max_workers=self.workers) as ex:
            futures = {ex.submit(self._do_one, aid): aid for aid in todo}
            for fut in as_completed(futures):
                aid, status, fm = fut.result()
                self.manifest[aid] = status
                self.stats[status] = self.stats.get(status, 0) + 1
                done += 1
                if done % 100 == 0 or done == len(todo):
                    print(f"[{self.area}]   {done}/{len(todo)}  {dict(self.stats)}")
                    self._save_manifest()

        self._save_manifest()
        print(f"[{self.area}] done: {self.stats.get('ok', 0)} ok, "
              f"{self.stats.get('not_found', 0)} fails -> {self.state_dir}")

        if reindex or not (self.state_dir / "toc.json").exists():
            toc = self._build_toc()
            self.toc_path.write_text(json.dumps(toc, indent=2, ensure_ascii=False), encoding="utf-8")
            self._write_index(toc)
            print(f"[{self.area}] indexes rebuilt")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _build_front_matter(title, article_id, toc_topic, topic_id,
                        published, cached, version, url_sf, c_len) -> str:
    lines = [
        "---",
        f"Title__c: {title}",
        f"id: {article_id}",
        f"ToC_Topic_Id__c: {toc_topic}",
        f"Topic_Id__c: {topic_id}",
        f"Published_Date__c: {published}",
        f"Cached_Date__c: {cached}",
        f"Version__c: {version}",
        f"Helpsiteurl__c: {url_sf}",
        f"Content_Length__c: {c_len}",
        "---\n\n",
    ]
    return "\n".join(lines)


def _read_front_matter(path: Path) -> dict:
    try:
        text = path.read_text(encoding="utf-8")
    except Exception:
        return {}
    if not text.startswith("---"):
        return {}
    end = text.index("---", 3)
    block = text[3:end].strip()
    fm = {}
    for line in block.splitlines():
        if ": " in line:
            k, v = line.split(": ", 1)
            fm[k.strip()] = v.strip()
    return fm
