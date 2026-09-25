# Changelog

All notable changes to this project. Format based on
[Keep a Changelog](https://keepachangelog.com/).

## [1.0.0] - 2026-09-17 (first public release)

### Added
- Product identity: **SF Help Docs Retrieval CLI** (distribution: `sfdocs-cli`,
  command: `sfdocs`); local mirrors of both portals verified complete
  (~110k pages, 0 missing)

### Changed
- Accurate final dump statistics (computed from the manifest, not cumulative
  pass counters)
- Help-portal content links to `/docs/...` now resolve to
  developer.salesforce.com

### Fixed
- `sfdocs get -o FILE` crashed (attribute typo)
- interactive dump path missing `skip_crawl`
- `guides --limit 0` now shows all pages as documented
- removed dead flags and unused imports

## [0.2.0] - 2026-09-17 (dev branch)

### Added
- `sfdocs search` — full-text search over dumped markdown
  (plain text or `--regex`, `--format json` for agents)
- `sfdocs guides --product ID` — list atlas guides with page titles
- `sfdocs crawl -o DIR [--dry-run]` — standalone link-crawl pass
- `sfdocs stats` — dump counts + size per container
- `sfdocs fwuid` — inspect/refresh the help portal Aura framework uid
- **fwuid self-healing**: help dumps auto-refresh the framework uid when the
  site redeploys (previously caused silent fallback content)
- `SFDOCS_OUT` environment variable as default output directory
- sitemap walks retry transient network errors instead of crashing
- unit tests for converters, CLI plumbing and DumpStore (14 tests, no network)
- GitHub Actions CI (Python 3.10 / 3.12 / 3.13)

### Fixed
- `guides`/`fwuid` duplicate subparser registrations
- class-based inline code (`span.parmname` etc.) was not codeified
- LWR `doc-content-callout` header attribute was ignored

## [0.1.0] - 2026-09-17 (pre-release, dev branch)

### Added
- `sfdocs` CLI + `sfdocs` Python package:
  - developer-docs source: official `llms.txt` markdown endpoints (~22k pages),
    legacy atlas content API (~38k pages) with per-guide TOC ground truth,
    sitemap discovery, link-crawl self-healing layer
  - help-portal source: product-area sitemaps + Aura content API (guest
    access)
  - commands: `products`, `tree`, `dump`, `dump-all`, `get`, `verify`
  - `--format json` on listings, stdout mode on `get` (agent workflow)
  - resumable dumps with retry passes and cooldowns on 403/429
  - interactive menu mode (no arguments)
- Markdown converters for the three Salesforce page formats
  (DITA content API, help SLDS XHTML, LWR SSR custom elements)

### Notes
- Fetched content remains © Salesforce Inc. — see LEGAL.md. The tool ships
  no content.
- Legacy full-mirror scripts (`scrape_*.py`, `verify_mirror.py`) are kept at
  the repo root for the local-mirror workflow and will be folded into the
  package.
