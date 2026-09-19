# Agent instructions for this repository

## What lives here

- `sfdocs/` — the public Python package/CLI (universal Salesforce docs retriever).
  Work happens on the `dev` branch (Conventional Commits).
- Legacy full-mirror batch scripts at repo root (`scrape_sf_docs.py`,
  `scrape_help_docs.py`, `verify_mirror.py`, `count_help_corpus.py`,
  `run_overnight.bat`) — kept working for the LOCAL mirror; do not delete.
  They are being superseded by the `sfdocs` package.

## Hard rules

- **Never commit scraped Salesforce content.** Data dirs are gitignored
  (`markdown/`, `help_markdown/`, `developer-docs-state/`, `sfdocs-out/`,
  `research/`, `*.log`, `.sfdocs-cache/`). Keep it that way; check
  `git status` before committing.
- Do not edit `run_overnight.bat` or the legacy scripts while a scrape is
  running (cmd.exe re-reads .bat files per line).
- Do not push anywhere without explicit user confirmation (see git-dev skill).
- Versioning: `pyproject.toml [project] version`. Repo is pre-release (0.x);
  first public release = 1.0.0.

## Verify changes

```bash
python -m sfdocs --help                     # CLI loads
python -m sfdocs products --source dev      # network listing
python -m sfdocs get "<any docs url>" -o -  # single page
python -m sfdocs dump --source dev --product api-catalog -o /tmp/t --json   # smallest dump
```
