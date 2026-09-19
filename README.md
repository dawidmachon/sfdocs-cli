# sfdocs — universal Salesforce documentation retriever

Command-line tool (built for humans **and** AI agents) that retrieves Salesforce
documentation as clean Markdown:

- **Developer docs** — `developer.salesforce.com/docs` (Apex, LWC, Metadata API,
  Object Reference, Commerce, Data Cloud, Marketing Cloud, … — 47 llms products,
  ~60k pages) via the official `llms.txt` markdown endpoints and the docs
  content API,
- **Salesforce Help** — `help.salesforce.com` (14 product areas, ~58k articles:
  Marketing Cloud, Service, Sales, Data 360, Industries…) via the help
  portal's internal content API.

The tool **only fetches pages you ask for** (one page, one section, or
everything) and converts them to Markdown. It ships **no content** — see
[LEGAL.md](LEGAL.md).

## Install

```bash
pip install .            # from a clone of this repository
sfdocs --help
```

Requirements: Python 3.10+, `curl-cffi`, `beautifulsoup4` (installed
automatically). No browser, no login, no API keys needed.

## Quickstart

```bash
sfdocs products --source dev                    # list developer-docs products
sfdocs products --source help                   # list help-portal areas
sfdocs tree --source dev --product pardot       # explore a section
sfdocs tree --source dev --product pardot --deep --format json   # exact page list (JSON)
sfdocs dump --source dev --product pardot -o out/               # dump a section
sfdocs dump --source help --area mktg -o out/ -w 8              # dump a help area
sfdocs dump-all -o out/                                         # everything
sfdocs get "https://developer.salesforce.com/docs/atlas.en-us.object_reference.meta/object_reference/sforce_api_objects_account.htm" -o -   # one page -> stdout
```

## Command reference

| Command | Purpose |
|---|---|
| `sfdocs products --source dev\|help` | list top-level sections (products / areas) |
| `sfdocs tree --source S [--product ID \| --area ID] [--deep] [--format json]` | explore what exists; `--deep` fetches per-guide TOCs for exact titles |
| `sfdocs dump --source S (--product ID \| --area ID) [-o DIR] [-w N] [--guides SUBSTR…] [--limit N] [--fresh]` | dump a section; resumable |
| `sfdocs dump-all [-o DIR] [-w N]` | dump both portals |
| `sfdocs get <url\|article-id> [-o file.md\|-]` | fetch ONE page as Markdown (`-o -` = stdout) |
| `sfdocs guides --product ID [--deep] [--format json]` | list atlas guides (+ page titles) of a dev product |
| `sfdocs crawl -o DIR [--dry-run]` | link-crawl pass on an existing dump |
| `sfdocs stats [-o DIR] [--format json]` | dump statistics (counts + size) |
| `sfdocs fwuid` | print/refresh the help portal's Aura framework uid |
| `sfdocs verify [-o DIR] [--format json]` | check a dump (manifest vs files) |

Global behaviors:

- **Resumable** — every dump writes `manifest.json`; interrupted runs continue
  where they stopped. `--fresh` starts over.
- **Polite & robust** — global rate limiter (~8 req/s), automatic cooldown +
  TLS-fingerprint rotation on 403/429, retry passes.
- **Agent-friendly** — `--format json` on listings, single pages to stdout via
  `sfdocs get <url> -o -`, and a JSON dump summary. See [docs/AGENTS.md](docs/AGENTS.md).
- **Interactive** — run `sfdocs` with no arguments for menu-driven mode.

## How it works (short version)

| Portal | Listing | Content |
|---|---|---|
| developer docs | official `llms.txt` product indexes + per-guide TOCs + sitemaps | `.md` endpoints for most products; legacy "atlas" pages via `get_document` / `get_document_content` API |
| help portal | product-area sitemaps (`Help_SiteMapExternal`) | Aura POST replay of `Help_ArticleDataController.getData` (guest access) |

Details, endpoints and quirks: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Legal

This repository contains **tool code only** (MIT). Salesforce documentation
content is proprietary: fetch it for personal/internal use (e.g. local search,
RAG, offline reference), do not republish it. See [LEGAL.md](LEGAL.md).

## Legacy scripts

`scrape_sf_docs.py` / `scrape_help_docs.py` / `verify_mirror.py` at the repo
root are the original full-mirror batch scripts (kept for the local mirror in
`docs/LOCAL-MIRROR.md`). New code should use the `sfdocs` package/CLI — the
legacy scripts will be folded into it.
