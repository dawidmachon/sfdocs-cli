"""Unified scraper for help.salesforce.com and developer.salesforce.com."""
from __future__ import annotations

import json
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Callable, Iterator

from .http import default_session, BrowserSession
from .convert import convert_dita_html, convert_help_xhtml


# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
SCRIPT_DIR = Path(__file__).parent.parent.resolve()
HELP_STATE_DIR = SCRIPT_DIR / "help_markdown"
DEV_STATE_DIR  = SCRIPT_DIR / "developer-docs-state"
MARKDOWN_DIR   = SCRIPT_DIR / "markdown"


# ---------------------------------------------------------------------------
# Help portal scraper
# ---------------------------------------------------------------------------

class HelpScraper:
    """Scraper for help.salesforce.com (Aura SPA)."""

    AREA_LABELS = {
        "ai":         "Agentforce / Einstein AI",
        "analytics":  "Analytics (CRM Analytics / Tableau)",
        "cc":         "Channel Center / Partner",
        "commerce":   "Commerce Cloud",
        "data":       "Data Cloud / Data 360",
        "experience": "Experience Cloud",
        "ind":        "Industries / FSC",
        "mktg":       "Marketing Cloud Engagement",
        "platform":   "Platform",
        "sales":      "Sales Cloud",
        "service":    "Service Cloud",
        "sfdo":       "Nonprofit / Education (sfdo)",
        "slack":      "Slack",
        "xcloud":     "Industry Clouds / xcloud",
    }

    def __init__(self, session: BrowserSession | None = None):
        self.session = session or default_session()

    # ------------------------------------------------------------------
    # Discovery
    # ------------------------------------------------------------------
    def list_areas(self) -> dict[str, int]:
        """Return {area: article_count} for all 14 help portal areas."""
        counts = {}
        for area in self.AREA_LABELS:
            state_dir = HELP_STATE_DIR / area
            manifest = state_dir / "manifest.json"
            if manifest.exists():
                data = json.loads(manifest.read_text(encoding="utf-8"))
                counts[area] = sum(1 for v in data.values() if str(v).startswith("ok"))
            else:
                counts[area] = self._count_sitemap(area)
        return counts

    def _count_sitemap(self, area: str) -> int:
        """Count articles by walking sitemap (no manifest yet)."""
        count = 0
        page = 1
        while True:
            url = (f"https://help.salesforce.com/apex/Help_SiteMapExternal"
                   f"?page={page}&producttype={area}")
            r = self.session.get(url, timeout=30)
            if r.status_code != 200:
                break
            urls = re.findall(r"<loc>(https://help\.salesforce\.com/s/articleView\?id=([^<]+?)&type=5)</loc>", r.text)
            if not urls:
                break
            count += len(urls)
            page += 1
        return count

    def fetch_toc(self, area: str) -> dict[str, list[dict]]:
        """Return {book_title: [article_dicts]} from toc.json."""
        toc_path = HELP_STATE_DIR / area / "toc.json"
        if not toc_path.exists():
            print(f"toc.json not found for '{area}'. Run --area {area} first.", file=__import__("sys").stderr)
            return {}
        return json.loads(toc_path.read_text(encoding="utf-8"))

    # ------------------------------------------------------------------
    # Fetch
    # ------------------------------------------------------------------
    def fetch(
        self,
        area: str,
        workers: int = 8,
        resume: bool = True,
        reindex: bool = False,
    ) -> Path | None:
        """Fetch all articles for a help portal area. Returns output dir or None."""
        from ._help_impl import HelpDownloader  # lazy to avoid top-level deps
        out = HELP_STATE_DIR / area
        dl = HelpDownloader(area, session=self.session, workers=workers)
        dl.run(resume=resume, reindex=reindex)
        return out


# ---------------------------------------------------------------------------
# Developer portal scraper
# ---------------------------------------------------------------------------

class DevDocsScraper:
    """Scraper for developer.salesforce.com (LWR + Atlas APIs)."""

    COLLECTION_LABELS = {
        "agentforce-conversation-client":  "Agentforce Conversation Client",
        "agentforce-operations":          "Agentforce Operations",
        "agentforce-partners":            "Agentforce Partners",
        "analytics":                      "Analytics",
        "api-catalog":                    "API Catalog",
        "backup-recover-api":             "Backup & Recover API",
        "bot-api":                        "Bot API",
        "census":                         "Census",
        "chatter":                        "Chatter",
        "code-build":                     "Code Build",
        "commerce-cloud":                 "Commerce Cloud",
        "connect-rest-api":               "Connect REST API",
        "data-cloud":                     "Data Cloud",
        "einstein-analytics":             "Einstein Analytics",
        "einstein-personalization":       "Einstein Personalization",
        "event-bus":                      "Event Bus",
        "experience-cloud":               "Experience Cloud",
        "field-service":                  "Field Service",
        "financial-services-cloud":       "Financial Services Cloud",
        "flow-gateway-api":               "Flow Gateway API",
        "genai":                          "GenAI / Einstein 1",
        "graphql-api":                    "GraphQL API",
        "health-cloud":                   "Health Cloud",
        "help-and-training":              "Help & Training",
        "hosted-mcp-servers":             "Hosted MCP Servers",
        "industry-accelerators":          "Industry Accelerators",
        "industries":                     "Industries",
        "lightning-base-components":      "Lightning Base Components",
        "lwc":                            "Lightning Web Components (LWC)",
        "marketing-cloud":                "Marketing Cloud Engagement",
        "marketing-cloud-mobilepush":     "Marketing Cloud Mobilepush",
        "messaging":                      "Messaging",
        "mule-oxid":                      "Mule Oxid",
        "omyx":                           "OmYX",
        "outbound-messaging":             "Outbound Messaging",
        "partner-production":             "Partner Production",
        "platform":                       "Platform",
        "platform-pkg-exchange":          "Platform Package Exchange",
        "product-docs":                   "Apex / Metadata / Object Ref",
        "rest-api":                       "REST API",
        "salesforcedx":                   "Salesforce CLI / DX",
        "security":                       "Security",
        "service-cloud":                  "Service Cloud",
        "slack":                          "Slack",
        "soap-api":                       "SOAP API",
        "tooling-api":                    "Tooling API",
    }

    def __init__(self, session: BrowserSession | None = None):
        self.session = session or default_session()

    # ------------------------------------------------------------------
    # Discovery
    # ------------------------------------------------------------------
    def list_collections(self) -> dict[str, dict]:
        """Return metadata for all dev portal product collections."""
        from ._dev_impl import load_llms_index
        try:
            llms_index = load_llms_index(self.session)
        except Exception:
            return {}
        result = {}
        for slug, meta in llms_index.items():
            total = len(meta.get("md", [])) + len(meta.get("htm", []))
            result[slug] = {
                "title":     self.COLLECTION_LABELS.get(slug, slug),
                "total":     total,
                "md_count":  len(meta.get("md", [])),
                "htm_count": len(meta.get("htm", [])),
            }
        return result

    # ------------------------------------------------------------------
    # Fetch
    # ------------------------------------------------------------------
    def fetch(
        self,
        collection: str,
        workers: int = 8,
        limit: int | None = None,
    ) -> Path | None:
        """Fetch a dev portal collection. Returns output dir or None."""
        from ._dev_impl import DevDownloader
        out = MARKDOWN_DIR / "docs"
        dl = DevDownloader(collection_slug=collection, session=self.session, workers=workers)
        dl.run(limit=limit)
        return out


# ---------------------------------------------------------------------------
# Helpers for tree / list commands
# ---------------------------------------------------------------------------

def load_product_llms(slug: str) -> list[dict]:
    """Load URL list for a collection (for tree display)."""
    from ._dev_impl import load_llms_index
    idx = load_llms_index(default_session())
    meta = idx.get(slug, {})
    entries = []
    for kind, lst in [("md", meta.get("md", [])), ("htm", meta.get("htm", []))]:
        for url, label in lst:
            entries.append({"url": url, "label": label, "kind": kind})
    return entries
