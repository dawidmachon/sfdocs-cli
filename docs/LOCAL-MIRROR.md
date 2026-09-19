# Salesforce Documentation Mirror

Local, resumable mirrors of Salesforce developer documentation as clean Markdown:

1. **Developer docs** — `developer.salesforce.com/docs` (Marketing Cloud family) via the
   **official `llms.txt` markdown endpoints**.
2. **Help portal** — `help.salesforce.com` (14 product areas, ~58.6k articles) via the
   internal **Aura content API**, reverse-engineered and replayed over plain HTTP.

Total: **~60k Markdown files, ~375 MB**, fully regenerable.

---

## Layout

```
sf-docs-scrap/
├── README.md                  <- you are here
├── INDEX.md                   <- top-level index of all mirrors
├── requirements.txt
│
├── scrape_sf_docs.py          # developer-docs scraper (llms.txt -> .md)
├── scrape_help_docs.py        # help-portal scraper (Aura API -> .md), CLI
├── verify_mirror.py           # integrity checker for both mirrors
├── count_help_corpus.py       # sitemap size counter (planning tool)
│
├── markdown/                  # MIRROR 1: developer docs (llms.txt)
│   ├── INDEX.md               #    full TOC of all 1,488 pages
│   └── docs/marketing/...     #    mirrors the site path structure
├── developer-docs-state/      # resume state for mirror 1 (manifest, toc, llms index)
│
├── help_markdown/             # MIRROR 2: help portal, one dir per product area
│   ├── mktg/                  #    Marketing Cloud Engagement (6,064)
│   ├── data/                  #    Data Cloud / Data 360 (1,202)
│   ├── service/               #    Service Cloud (5,001)
│   ├── sales/                 #    Sales Cloud (3,512)
│   ├── platform/              #    Salesforce Platform (4,508)
│   ├── experience/            #    Experience Cloud (1,019)
│   ├── commerce/              #    Commerce Cloud (2,782)
│   ├── analytics/             #    Analytics (2,185)
│   ├── ai/                    #    Agentforce / Einstein (1,625)
│   ├── xcloud/                #    Industry clouds index (7,070)
│   ├── ind/                   #    Industries (19,676)
│   ├── cc/  slack/  sfdo/     #    others
│   └── <area>/INDEX.md        #    per-area TOC grouped by book
│                              #    <area>/manifest.json + toc.json (resume state)
└── research/                  # discovery probes (Playwright XHR captures) - reference only
```

## Usage

```bash
pip install -r requirements.txt

# Help portal (per product area; resumable - rerun to update)
python scrape_help_docs.py --list                    # list known areas
python scrape_help_docs.py --product data            # scrape one area
python scrape_help_docs.py --all                     # scrape/refresh everything
python scrape_help_docs.py --product mktg -w 8       # more workers

# Developer docs (llms.txt mirror; resumable)
python scrape_sf_docs.py

# Verify integrity (counts, empty files, dead links, live-sitemap deltas)
python verify_mirror.py            # offline check
python verify_mirror.py --live     # also re-walk sitemaps for new pages
```

## Developer-docs scraper internals

Three discovery layers:
1. **llms.txt** (official): 47 product files, ~59.5k pages. Two formats:
   - `.md` URLs (46 products, ~22k pages) → fetched directly
   - `.htm` atlas URLs (`product-docs`: Apex, Object Reference, Metadata API… ~37.7k
     pages) → these serve a JS shell, so content comes from the docs content API:
     `get_document/<guide>.meta` (deliverable + version + ground-truth TOC) then
     `get_document_content/<deliverable>/<page>.htm/en-us/<doc_version>` (DITA HTML
     → Markdown). Stale llms URLs are skipped automatically (TOC is truth).
2. **Sitemaps** (`docs-atlas-sitemap-*.xml`, `docs/ssg-sitemap.xml`): fetches English
   pages missing from llms.txt (localized duplicates filtered).
3. **Link-crawl**: downloaded .md files referencing unknown `/docs/**.md` pages.

Steady-state: ~7–9 pages/s at 8 workers. Politeness: global rate limiter (~8 req/s),
403/429 → cooldown + fingerprint rotation + retry passes (2×). Fully resumable via
`developer-docs-state/manifest.json` (also `--refetch`-style: delete a file + rerun).

## How the help-portal scraper works

`help.salesforce.com` is a Lightning/Aura SPA with no server-rendered content.
The site's own frontend retrieves every article with an Aura POST, which replays
perfectly without a browser and without authentication:

```
POST https://help.salesforce.com/s/sfsites/aura?r=<ctr>&aura.ApexAction.execute=1
message:      {"actions":[{"descriptor":"aura://ApexActionController/ACTION$execute",
                "params":{"classname":"Help_ArticleDataController","method":"getData",
                "params":{"articleParameters":{"urlName":"<id>.htm","language":"en_US",
                "release":"264.0.0","requestedArticleType":"HelpDocs",
                "requestedArticleTypeNumber":"5"}}}}]}
aura.context: {"mode":"PROD","fwuid":"...","app":"siteforce:communityApp",...}
aura.token:   null
```

The response carries `Content__c` — the full article as DITA-generated XHTML —
plus metadata (title, publish date, parent book). The scraper converts it to
Markdown (headings, tables, callouts, code blocks, links) and saves it with YAML
front matter.

Enumeration = product sitemap (`/apex/Help_SiteMapExternal?producttype=<pt>`)
**plus** link-crawling of article bodies (sitemaps miss child pages).

TLS note: salesforce.com edge filters non-browser TLS fingerprints — plain
`requests`/`curl` get 403. Both scrapers use `curl_cffi` with
`impersonate="chrome"`.

## Notes & known quirks

- **Dead sitemap links**: ~1.3% of sitemap ids return `NotFound` (removed on the
  site but still listed). Recorded as `fail_not_found` in each `manifest.json`.
- **Case-variant ids**: some areas list the same article twice with different
  letter case; on Windows one file serves both (content is identical).
- **Stub pages**: a handful of articles are genuine one-liners on the site
  (e.g. `marketing-cloud/guide/request.md`).
- **Update cadence**: rerun the scrapers periodically — resume logic fetches
  only new/failed pages. `verify_mirror.py --live` reports new sitemap entries.
- **API limits quick links**:
  - `help_markdown/mktg/mktg.mc_overview_limits_api.md` (API Limits and Guidelines)
  - `help_markdown/mktg/mktg.mc_overview_limits*.md` (per-channel limits)
  - `markdown/docs/marketing/marketing-cloud/guide/rate-limiting*.md` (SOAP throttling)

## Research reference

`research/` keeps the Playwright probes used to discover the Aura endpoint
(`probe_help*.js`, captured request/response samples). Playwright is **not**
needed to run the scrapers.
