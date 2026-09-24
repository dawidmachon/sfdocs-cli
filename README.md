# SF Help Docs Retrieval CLI (`sfdocs`)

Retrieve **any** Salesforce documentation page — or entire sections — as clean
Markdown, from a single CLI. Built for humans and AI agents: no browser, no
login, no API keys.

| Source | Method | Coverage |
|---|---|---|
| `developer.salesforce.com/docs` | official `llms.txt` markdown endpoints + legacy DITA content API + sitemaps | 47 products, ~62k pages (Apex, LWC, Object Reference, Metadata API, Commerce, Data Cloud, Marketing Cloud…) |
| `help.salesforce.com` | product-area sitemaps + Aura content-API replay (guest access) | 14 areas, ~59k articles (Marketing Cloud, Service, Sales, Data 360, Industries…) |

> **Legal:** fetched pages remain © Salesforce, Inc. Use for personal/internal
> purposes (offline reference, local search, RAG). Do not republish the
> content. This repository ships **tool code only** — see [LEGAL.md](LEGAL.md).

## Install

```bash
pip install .        # from a clone; Python 3.10+, deps installed automatically
sfdocs --help
```

## Quick start

```bash
# discover
sfdocs products --source dev                    # 47 developer-docs products
sfdocs products --source help --format json     # 14 help-portal areas

# explore (agents: --format json gives exact page lists)
sfdocs tree --source dev --product pardot --deep --format json
sfdocs guides --product product-docs            # atlas guides + page counts

# retrieve
sfdocs get "https://developer.salesforce.com/docs/atlas.en-us.object_reference.meta/object_reference/sforce_api_objects_account.htm" -o -
sfdocs get "mktg.mc_overview_limits_api.htm" -o -          # help article id
sfdocs dump --source dev --product pardot -o out/          # one section (resumable)
sfdocs dump --source help --area mktg -o out/ -w 8         # one help area
sfdocs dump-all -o out/                                    # everything

# work with a dump
sfdocs search "requestToken" -o out/ --format json         # full-text search
sfdocs stats -o out/                                       # counts + size
sfdocs verify -o out/                                      # integrity check
```

Default output directory can also be set with the `SFDOCS_OUT` environment
variable.

## For AI agents

The CLI is designed for an *explore → pick → retrieve* loop:

1. `sfdocs products --format json` — choose a section
2. `sfdocs tree --product ID --deep --format json` — exact page list + titles
3. `sfdocs get <url> -o -` — read one page (stdout, exit 1 if unavailable)
4. `sfdocs dump --product ID -o DIR --json` — bulk fetch; resumable; JSON summary

Full contract: [docs/AGENTS.md](docs/AGENTS.md).

## Commands

`products` · `tree` · `guides` · `dump` · `dump-all` · `get` · `search` ·
`crawl` · `stats` · `fwuid` · `verify`

Run `sfdocs <cmd> --help` for options. Run `sfdocs` with no arguments for
interactive menus.

## How it works

Salesforce's doc sites filter non-browser TLS fingerprints and render content
client-side. This tool uses `curl_cffi` (Chrome impersonation) and replays the
sites' own content APIs:

- developer docs: `llms.txt` product indexes (`.md` pages fetched directly) and
  the `get_document` / `get_document_content` API for legacy DITA guides,
  converted to Markdown; per-guide TOCs are the ground truth (stale index
  URLs skipped automatically)
- help portal: sitemap enumeration + replay of the Aura
  `Help_ArticleDataController.getData` call (guest access, self-healing
  framework uid)

Politeness built in: global rate limiter (~8 req/s), cooldown + TLS-fingerprint
rotation on 403/429, retry passes. Details: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Development

```bash
python -m unittest discover -s tests   # no network needed
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) to add new sources, and
[CHANGELOG.md](CHANGELOG.md) for version history. The repo-root scripts
(`scrape_*.py`, `verify_mirror.py`, `run_overnight.bat`) are legacy helpers
used to build a complete local mirror of both portals; they will be folded
into this package.
