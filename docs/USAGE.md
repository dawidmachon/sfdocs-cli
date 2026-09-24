# sfdocs — Complete Usage Guide

Everything the tool can do, all flags explained, and copy-paste recipes for
the most common requests. If you are new, read the top-to-bottom once; after
that the tables work as a reference.

Sections:

1. [Concepts](#1-concepts)
2. [Install and first run](#2-install-and-first-run)
3. [Commands and every flag](#3-commands-and-every-flag)
4. [The two sources and their sections](#4-the-two-sources-and-their-sections)
5. [Cookbook: popular requests](#5-cookbook-popular-requests)
6. [For AI agents](#6-for-ai-agents)
7. [Output layout and statuses](#7-output-layout-and-statuses)
8. [Options you rarely need](#8-options-you-rarely-need)
9. [Troubleshooting](#9-troubleshooting)

---

## 1. Concepts

There are **two sources**, matching the two places Salesforce publishes docs:

| Source | Site | What you find there | Section id examples |
|---|---|---|---|
| `dev` | developer.salesforce.com/docs | API references, guides, SSJS/AMPscript/ Apex reference, REST endpoints | `marketing-cloud`, `data-cloud`, `service-cloud`, `commerce-cloud`, `platform`, `lwc` |
| `help` | help.salesforce.com | Admin and setup guides, limits, troubleshooting, release behavior | `mktg`, `service`, `data`, `sales`, `platform` |

Each source is divided into **sections** (called *products* on `dev` and
*areas* on `help`). Every section has an id you pass with `--product` or
`--area`.

Two universal rules:

- **Resumable** - every dump writes a `manifest.json` next to the files. Stop
  with Ctrl-C any time; rerun the same command and finished pages are skipped.
- **Polite** - requests are rate limited globally (~8 per second), and the
  tool cools down and retries automatically when Salesforce throttles it.

## 2. Install and first run

Windows (PowerShell):

```
pip install git+https://github.com/dawidmachon/sfdocs-cli.git
sfdocs --version
```

macOS / Linux:

```
pip3 install git+https://github.com/dawidmachon/sfdocs-cli.git
sfdocs --version
```

From a local clone instead:

```
git clone https://github.com/dawidmachon/sfdocs-cli.git
cd sfdocs-cli
pip install .
```

If the `sfdocs` command is not found after install, it was placed in your
Python user-scripts folder - add that folder to PATH, or use
`python -m sfdocs` instead.

Run `sfdocs` with no arguments for a simple menu-driven mode. Press `q` at any
prompt to leave.

Environment variable:

| Variable | Meaning |
|---|---|
| `SFDOCS_OUT` | default output directory for `dump` and `dump-all` when `-o` is not given |

## 3. Commands and every flag

### 3.1 `sfdocs products` - list sections

```
sfdocs products --source dev
sfdocs products --source help --format json
```

| Flag | Values | Meaning |
|---|---|---|
| `--source` | `dev` or `help` | which portal to list (default `dev`) |
| `--format` | `table` or `json` | output style; `json` is best for scripts and agents |

### 3.2 `sfdocs tree` - explore a section

```
sfdocs tree --source dev --product marketing-cloud
sfdocs tree --source dev --product product-docs --deep --format json
sfdocs tree --source help --area mktg --format json
```

| Flag | Meaning |
|---|---|
| `--source` | `dev` or `help` |
| `--product SLUG` | dev: the section to explore |
| `--area ID` | help: the section to explore |
| `--deep` | fetch per-guide tables of contents for exact page lists and titles |
| `--format` | `tree` (indented text) or `json` |

`--deep` costs one extra request per sub-guide but gives you the exact page
list with real titles. Without it you get page counts plus a preview.

### 3.3 `sfdocs dump` - download a section

```
sfdocs dump --source dev --product marketing-cloud -o mc-docs
sfdocs dump --source help --area service -o out -w 8
sfdocs dump --source dev --product product-docs --guides apexref -o out
```

| Flag | Meaning |
|---|---|
| `--source` | `dev` or `help` |
| `--product SLUG` | dev: section id |
| `--area ID` | help: section id |
| `--guides SUBSTR...` | dev only: fetch only sub-guides whose id contains these substrings (example: `--guides apexref object_reference`) |
| `-o, --out DIR` | output directory (default `sfdocs-out`; `SFDOCS_OUT` also works) |
| `-w, --workers N` | parallel downloads (default 8; use 4-6 for long quiet runs) |
| `--limit N` | fetch at most N pages - useful to test before a long run |
| `--fresh` | ignore previous progress and start over |
| `--skip-crawl` | dev only: skip the extra pass that fetches pages linked from downloaded ones |
| `--json` | print the run summary as JSON |

Resume behavior: finished pages are skipped automatically. Delete the output
folder (or use `--fresh`) to start over.

### 3.4 `sfdocs dump-all` - download everything

```
sfdocs dump-all -o out
sfdocs dump-all -o out --workers 8 --skip-crawl
```

Dumps every section of both portals into `<out>/dev/` and `<out>/help/`.
Budget roughly 3-5 hours and 500 MB for the full corpus.

### 3.5 `sfdocs get` - fetch one page

```
sfdocs get "https://developer.salesforce.com/docs/marketing/marketing-cloud/guide/rate-limiting.md" -o -
sfdocs get "https://help.salesforce.com/s/articleView?id=mktg.mc_as_data_views.htm&type=5" -o page.md
sfdocs get "mktg.mc_as_data_views.htm" -o -
```

| Flag | Meaning |
|---|---|
| `url_or_id` | a full URL from either portal, or a bare help article id like `mktg.mc_as_data_views.htm` |
| `-o, --out` | `-` prints the Markdown to stdout (best for scripts and agents); a filename saves it; omit to auto-save into `sfdocs-get/` |

Exit code is `1` and nothing is printed when the page does not exist.

### 3.6 `sfdocs search` - search a dump

```
sfdocs search "requestToken" -o mc-docs
sfdocs search "rate limit" -o mc-help --format json
sfdocs search "SELECT .* FROM _Sent" -o out --regex --case
```

| Flag | Meaning |
|---|---|
| `query` | plain text (default, case-insensitive) or a regular expression with `--regex` |
| `-o, --out DIR` | the dump folder to search |
| `--regex` | treat the query as a regular expression |
| `--case` | make the search case-sensitive |
| `--max N` | stop after N hits (default 200) |
| `--format` | `table` or `json` |

### 3.7 `sfdocs guides` - list sub-guides of a dev product

```
sfdocs guides --product product-docs
sfdocs guides --product product-docs --format json
```

| Flag | Meaning |
|---|---|
| `--product SLUG` | dev section id |
| `--limit N` | preview N pages per guide (default 20; `0` shows all) |
| `--format` | `table` or `json` |

### 3.8 `sfdocs stats` - dump statistics

```
sfdocs stats -o out
sfdocs stats -o out --format json
```

Shows page counts and approximate size per dumped section.

### 3.9 `sfdocs verify` - check a dump

```
sfdocs verify -o out
sfdocs verify -o out --format json
```

Reports `ok` pages, failed pages, and manifest entries whose file is missing.

### 3.10 `sfdocs crawl` - catch linked pages

```
sfdocs crawl -o out --dry-run
sfdocs crawl -o out
```

Scans already downloaded files for `/docs/...` links to pages you do not have
yet, and fetches them. `--dry-run` only lists what would be fetched.
`dump` already runs this pass at the end unless you pass `--skip-crawl`.

### 3.11 `sfdocs fwuid` - help-portal internals

```
sfdocs fwuid
```

Prints the current framework token used for help-portal requests. You almost
never need this: `dump` refreshes it automatically when the portal redeploys.

## 4. The two sources and their sections

### dev (developer.salesforce.com)

Popular sections:

| `--product` | Contents |
|---|---|
| `marketing-cloud` | Marketing Cloud Engagement developer guide, REST/SOAP, AMPscript, SSJS (~1.5k pages) |
| `product-docs` | The big reference library: Apex, Apex Reference, Object Reference, Metadata API (~37k pages) |
| `data-cloud` | Data Cloud / Data 360 developer docs (~4k pages) |
| `service-cloud` | Service Cloud developer docs (~1.1k pages) |
| `commerce-cloud` | Commerce Cloud developer docs (~6.5k pages) |
| `platform` | Salesforce Platform development (~900 pages) |
| `lwc` | Lightning Web Components (~800 pages) |
| `analytics` | CRM Analytics / Tableau (~900 pages) |
| `salesforcedx` | Salesforce CLI / DX (~600 pages) |
| `personalization` | Marketing Cloud Personalization (~600 pages) |
| `industries` | Industries developer docs (~500 pages) |

The full live list: `sfdocs products --source dev --format json`.

### help (help.salesforce.com)

| `--area` | Contents |
|---|---|
| `mktg` | Marketing Cloud Engagement (Email Studio, Automation Studio, Journey Builder, Data Views, Account Engagement, Intelligence, Personalization) |
| `service` | Service Cloud (~5k articles) |
| `sales` | Sales Cloud (~3.5k articles) |
| `data` | Data Cloud / Data 360 (~1.2k articles) |
| `platform` | Platform admin and setup (~4.5k articles) |
| `commerce` | Commerce Cloud (~2.8k articles) |
| `analytics` | Analytics (~2.2k articles) |
| `ai` | Agentforce / Einstein (~1.6k articles) |
| `experience` | Experience Cloud (~1k articles) |
| `xcloud`, `ind`, `cc`, `slack`, `sfdo` | Industry clouds, channel center, Slack, nonprofit/education |

Full live list: `sfdocs products --source help --format json`.

## 5. Cookbook: popular requests

**"I want the Marketing Cloud developer docs for offline reading"**

```
sfdocs dump --source dev --product marketing-cloud -o mc-dev
sfdocs search "requestToken" -o mc-dev
```

**"Just the Apex Reference, not the whole library"**

```
sfdocs guides --product product-docs
sfdocs dump --source dev --product product-docs --guides apexref -o apex-ref
```

**"Marketing Cloud limits, on Help"**

```
sfdocs get "mktg.mc_overview_limits_api.htm" -o api-limits.md
```

**"All Marketing Cloud setup and admin guides from Help"**

```
sfdocs dump --source help --area mktg -o mc-help
sfdocs search "Data View" -o mc-help
```

**"Service Cloud: everything a support team needs"**

```
sfdocs dump --source help --area service -o service-help
sfdocs dump --source dev --product service-cloud -o service-dev
```

**"Data Cloud: developer reference plus the help articles"**

```
sfdocs dump --source dev --product data-cloud -o dc-dev
sfdocs dump --source help --area data -o dc-help
sfdocs search "Data Model Objects" -o dc-dev
```

**"Object Reference only"**

```
sfdocs dump --source dev --product product-docs --guides object_reference -o obj-ref
```

**"Test before a big run"**

```
sfdocs dump --source dev --product product-docs --limit 20 -o test-run
```

**"Refresh my dump three weeks later"**

```
sfdocs dump --source dev --product marketing-cloud -o mc-dev
```

Same command as before - only new and previously failed pages are fetched.

**"Feed docs to an LLM"**

```
sfdocs dump --source dev --product marketing-cloud -o mc-dev
sfdocs search "OAuth 2.0" -o mc-dev --format json
```

Point your agent at `mc-dev/` and use `sfdocs get <url> -o -` for targeted
reads.

## 6. For AI agents

- Use `--format json` on `products`, `tree`, `search`, `stats`, `verify`.
- `sfdocs get <url> -o -` returns one page on stdout; exit code 1 means the
  page is unavailable.
- `dump --json` prints `{"source", "container", "out", "totals", "crawl",
  "seconds"}`.
- Section ids are stable - store them in your plan instead of full URLs.
- Full contract and extra notes: [AGENTS.md](AGENTS.md).

## 7. Output layout and statuses

```
<out>/
├── manifest.json     {"<relative page path>": "<status>"}
└── <relative page paths mirror the site>
    example: docs/marketing/marketing-cloud/guide/rate-limiting.md
```

| Status | Meaning |
|---|---|
| `ok` | page fetched and written |
| `no_md`, `no_page`, `no_content`, `empty` | the page does not exist on the site or has nothing to convert (dead index entries) |
| `fail_http_403`, `fail_http_429` | throttled - rerun the same command to retry |
| `fail_*` | other failures - rerun to retry |

`ok` pages whose file was deleted are refetched on the next run.

## 8. Options you rarely need

| Flag | Meaning |
|---|---|
| `--cache DIR` | where guide-TOC and sitemap caches are stored (default `.sfdocs-cache`) |
| `--fwuid VALUE` | override the help-portal framework token (normally auto-refreshed) |
| `--release VALUE` | help docs release number (default `264.0.0`) |

## 9. Troubleshooting

| Symptom | Fix |
|---|---|
| 403 on every request | keep `curl-cffi` up to date (`pip install -U curl-cffi`); run fewer workers |
| help pages come back empty | the portal rotated its framework token; run `sfdocs fwuid` and dump again (auto-refresh usually handles this) |
| a run stopped halfway | rerun the same command; finished pages are skipped |
| `sfdocs` command not found after install | add your Python user-scripts folder to PATH, or use `python -m sfdocs` |
| counts differ slightly from `--limit` | pages that do not exist on the site (dead index entries) are skipped and logged as `fail_not_found` |
