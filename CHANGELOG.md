# Changelog

All notable changes to this project. Format based on
[Keep a Changelog](https://keepachangelog.com/).

## [0.1.0] - 2026-09-17 (pre-release, dev branch)

### Added
- `sfdocs` CLI + `sfdocs` Python package:
  - developer-docs source: official `llms.txt` markdown endpoints (~22k pages),
    legacy atlas content API (~38k pages) with per-guide TOC ground truth,
    sitemap discovery, link-crawl self-healing layer
  - help-portal source: product-area sitemaps + Aura content API (guest
    access), self-healing `fwuid` refresh
  - commands: `products`, `tree`, `dump`, `dump-all`, `get`, `guides`,
    `crawl`, `stats`, `fwuid`, `verify`
  - `--format json` on listings, stdout mode on `get` (agent workflow)
  - resumable dumps with retry passes and cooldowns on 403/429
  - interactive menu mode (no arguments)
- Markdown converters for the three Salesforce page formats
  (DITA content API, help SLDS XHTML, LWR SSR custom elements)
- Unit tests with synthetic fixtures (no third-party content)
- GitHub Actions CI (3.10 / 3.12 / 3.13)

### Notes
- Fetched content remains © Salesforce Inc. — see LEGAL.md. The tool ships
  no content.
- Legacy full-mirror scripts (`scrape_*.py`, `verify_mirror.py`) are kept at
  the repo root for the local-mirror workflow and will be folded into the
  package.
