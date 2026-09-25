"""help.salesforce.com source.

The help portal is a Lightning/Aura SPA. Article content is retrieved by
replaying the same Aura POST the site's own frontend makes:

  POST /s/sfsites/aura?r=<ctr>&aura.ApexAction.execute=1
  message:      aura://ApexActionController/ACTION$execute
                classname=Help_ArticleDataController, method=getData
                articleParameters={urlName, language, release,
                                   requestedArticleType=HelpDocs,
                                   requestedArticleTypeNumber=5}
  aura.context: {"mode":"PROD","fwuid":<from any page shell>,...}
  aura.token:   null                      (guest access - no auth)

Response: actions[0].returnValue.returnValue.record with Content__c (full
article XHTML) + Title__c + Published_Date__c + ToC_Topic_Id__c (parent book).

Enumeration: /apex/Help_SiteMapExternal?page=N&producttype=<area> (100/page).
"""
from __future__ import annotations

import json
import random
import re
import threading
import time

from ..convert import help_xhtml_to_markdown
from ..http import FetchClient, default_client
from .base import Container, Page, Source, TreeNode

BASE = "https://help.salesforce.com"

FWUID_DEFAULT = "UlhVUlZGb3VNNThUSF93enFiWnBWUWtVMjdnTGFERUU2S3FfSVdrcU92bkExNS4zLjE2MDc"
RELEASE = "264.0.0"

# product areas (producttype values of Help_SiteMapExternal)
AREAS = {
    "mktg": "Marketing Cloud Engagement (incl. Account Engagement, Intelligence, Personalization)",
    "data": "Data Cloud / Data 360",
    "service": "Service Cloud",
    "sales": "Sales Cloud",
    "platform": "Salesforce Platform",
    "experience": "Experience Cloud",
    "commerce": "Commerce Cloud",
    "analytics": "Analytics (CRM Analytics / Tableau)",
    "ai": "Agentforce / Einstein AI",
    "xcloud": "Industry Clouds index",
    "ind": "Industries (vertical products)",
    "cc": "Channel Center",
    "slack": "Slack",
    "sfdo": "Nonprofit / Education Cloud",
}


class HelpPortalSource(Source):
    name = "help"
    host = "help.salesforce.com"

    def __init__(self, client: FetchClient | None = None, fwuid: str = FWUID_DEFAULT,
                 release: str = RELEASE, cache_dir=None):
        self.client = client or default_client()
        self.fwuid = fwuid
        self.release = release
        self.cache_dir = cache_dir
        if cache_dir:
            import pathlib
            pathlib.Path(cache_dir).mkdir(parents=True, exist_ok=True)
        self._aura_ctx = json.dumps({
            "mode": "PROD", "fwuid": fwuid, "app": "siteforce:communityApp",
            "loaded": {}, "dn": [], "globals": {}, "uad": True})
        self._ctr = [100]
        self._ctr_lock = threading.Lock()
        self._fwuid_refreshed = False

    # -------------------------------------------------------- fwuid --

    def refresh_fwuid(self) -> str | None:
        """Pull the current framework uid from any help page shell.
        Needed after Salesforce deploys a new site version (old fwuid makes
        the API return fallback/empty content)."""
        res = self.client.get(f"{BASE}/s/articleView?id=mktg.mc_overview_limits_api.htm&type=5")
        if not res.ok:
            return None
        for pat in [r'"fwuid"\s*:\s*"([^"]+)"',
                    r'auraFW/javascript/([^/"\']+)/(?:aura_prod|aura)']:
            m = re.search(pat, res.text)
            if m:
                self.fwuid = m.group(1)
                self._aura_ctx = json.dumps({
                    "mode": "PROD", "fwuid": self.fwuid,
                    "app": "siteforce:communityApp", "loaded": {}, "dn": [],
                    "globals": {}, "uad": True})
                return self.fwuid
        return None

    # ------------------------------------------------------------- aura --

    def _next_r(self) -> int:
        with self._ctr_lock:
            self._ctr[0] += 1
            return self._ctr[0]

    def fetch_article(self, urlname: str) -> dict | None:
        """Full record for one article id (e.g. 'mktg.mc_overview_limits_api.htm')."""
        params = {"namespace": "", "classname": "Help_ArticleDataController",
                  "method": "getData",
                  "params": {"articleParameters": {
                      "urlName": urlname, "language": "en_US",
                      "release": self.release, "requestedArticleType": "HelpDocs",
                      "requestedArticleTypeNumber": "5"}},
                  "cacheable": False, "isContinuation": False}
        msg = {"actions": [{"id": "1;a",
                            "descriptor": "aura://ApexActionController/ACTION$execute",
                            "callingDescriptor": "UNKNOWN", "params": params}]}
        for attempt in range(5):
            try:
                s = self.client._session() if not attempt else None
                from curl_cffi import requests as _rq
                sess = s or _rq.Session(impersonate="chrome")
                self.client._pace()
                r = sess.post(
                    f"{BASE}/s/sfsites/aura?r={self._next_r()}&aura.ApexAction.execute=1",
                    headers={"Content-Type":
                             "application/x-www-form-urlencoded; charset=UTF-8",
                             "Origin": BASE,
                             "Referer": f"{BASE}/s/articleView?id={urlname}&type=5",
                             "X-Requested-With": "XMLHttpRequest"},
                    data={"message": json.dumps(msg), "aura.context": self._aura_ctx,
                          "aura.token": "null"}, timeout=120)
                if r.status_code == 403 or r.status_code == 429:
                    time.sleep(min(60, 8 * (attempt + 1)) + random.uniform(0, 5))
                    continue
                if r.status_code == 404:
                    return None
                if r.status_code != 200:
                    time.sleep(1 + attempt)
                    continue
                a0 = r.json()["actions"][0]
                if a0.get("state") != "SUCCESS":
                    time.sleep(1 + attempt)
                    continue
                rv = a0["returnValue"]["returnValue"]
                if rv.get("type") == "NotFound":
                    return None
                return rv["record"]
            except Exception:  # noqa: BLE001
                time.sleep(1.5 * (attempt + 1))
        return None

    def article_markdown(self, urlname: str) -> tuple[str, dict]:
        """(markdown, metadata) for one article. ('', {}) if unavailable."""
        rec = self.fetch_article(urlname)
        if not rec:
            return "", {}
        # stale-fwuid self-healing: error responses get ONE retry with a
        # freshly pulled framework uid
        if (rec.get("Is_Error_Response__c") == "True"
                or not rec.get("Content__c")) and not self._fwuid_refreshed:
            self._fwuid_refreshed = True
            if self.refresh_fwuid():
                rec = self.fetch_article(urlname)
                if not rec:
                    return "", {}
        title = rec.get("Title__c", urlname)
        meta = {k: rec.get(k) for k in ("Title__c", "Published_Date__c",
                                        "ToC_Topic_Id__c", "Version__c",
                                        "Helpsiteurl__c")}
        md = help_xhtml_to_markdown(rec.get("Content__c", ""), title)
        return md, meta

    # -------------------------------------------------------- sitemaps --

    def article_ids(self, area: str, use_cache: bool = True) -> list[str]:
        cache_p = self.cache_dir / f"sitemap-{area}.json" if self.cache_dir else None
        if cache_p and use_cache and cache_p.exists():
            return json.loads(cache_p.read_text(encoding="utf-8"))
        from curl_cffi import requests as _rq
        ids, page = set(), 1
        while True:
            r = self.client.get(
                f"{BASE}/apex/Help_SiteMapExternal?page={page}&producttype={area}")
            if not r.ok:
                break
            found = {m.group(1) for u in re.findall(r"<loc>([^<]+)</loc>", r.text)
                     if (m := re.search(r"id=([a-zA-Z0-9_.]+\.htm)", u))}
            if not found:
                break
            ids |= found
            page += 1
        out = sorted(ids)
        if cache_p:
            cache_p.write_text(json.dumps(out), encoding="utf-8")
        return out

    # ------------------------------------------------------------ Source --

    def containers(self) -> list[Container]:
        return [Container(id=a, title=t, source=self.name) for a, t in sorted(AREAS.items())]

    def iter_pages(self, container_id: str, limit: int | None = None) -> list[Page]:
        ids = self.article_ids(container_id)
        if limit:
            ids = ids[:limit]
        return [Page(key=i,
                     url=f"{BASE}/s/articleView?id={i}&type=5",
                     rel_path=f"{i[:-4]}.md",
                     container=container_id) for i in ids]

    def fetch_page(self, page: Page) -> str:
        md, _ = self.article_markdown(page.key)
        return md

    def tree(self, container_id: str | None = None, deep: bool = False) -> TreeNode:
        root = TreeNode(label="help.salesforce.com", kind="group")
        areas = [container_id] if container_id else sorted(AREAS)
        for a in areas:
            label = AREAS.get(a, a)
            if deep:
                ids = self.article_ids(a)
                node = TreeNode(label=f"{label} ({a})", kind="group", id=a,
                                count=len(ids))
                books: dict[str, list[str]] = {}
                for i in ids:
                    books.setdefault(i.split(".")[0] if "." in i else i, []).append(i)
                for prefix, items in sorted(books.items(), key=lambda kv: -len(kv[1])):
                    bnode = TreeNode(label=f"{prefix} ({len(items)} pages)",
                                     kind="group")
                    for i in items[:30]:
                        bnode.children.append(TreeNode(label=i, kind="page", id=i))
                    if len(items) > 30:
                        bnode.children.append(TreeNode(
                            label=f"… {len(items) - 30} more", kind="group"))
                    node.children.append(bnode)
            else:
                node = TreeNode(label=f"{label} ({a})", kind="group", id=a)
            root.children.append(node)
        return root

    def resolve(self, url_or_id: str) -> Page | None:
        m = re.search(r"id=([a-zA-Z0-9_.]+\.htm)", url_or_id)
        if m or re.fullmatch(r"[a-z0-9]+\.[\w.]+\.htm", url_or_id):
            uid = m.group(1) if m else url_or_id
            return Page(key=uid, url=f"{BASE}/s/articleView?id={uid}&type=5",
                        rel_path=f"{uid[:-4]}.md")
        return None
