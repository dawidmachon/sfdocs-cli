# SF Help Docs Retrieval CLI

A small command-line tool that saves Salesforce documentation as Markdown files.
It works with two places Salesforce publishes docs:

- **Developer documentation** - developer.salesforce.com (Apex, LWC, APIs,
  Object Reference, Marketing Cloud, Data Cloud, Commerce and more)
- **Salesforce Help** - help.salesforce.com (Marketing Cloud, Service Cloud,
  Sales Cloud, Data Cloud, Industries and more)

You can grab one page, one section, or everything. The output is plain Markdown
you can read, search, feed to an LLM, or keep as an offline copy.

This repository contains the tool only. Salesforce owns the documentation, so
keep fetched files for yourself - do not republish them. See [LEGAL.md](LEGAL.md).

## Install

You need Python 3.10 or newer.

Windows (PowerShell):

```
pip install git+https://github.com/dawidmachon/sfdocs-cli.git
```

macOS / Linux:

```
pip3 install git+https://github.com/dawidmachon/sfdocs-cli.git
```

Prefer a manual install? Clone the repo and run `pip install .` inside it.

Check that it works:

```
sfdocs --version
```

## How it works

Salesforce doc sites block plain scripts and render pages with JavaScript, so
`sfdocs` talks to the same internal endpoints the websites use (with a browser
identity) and converts what they return into clean Markdown. It stays polite:
built-in rate limiting, retries, and cooldowns. Interrupted runs continue where
they stopped - just rerun the same command.

## The basics

See what is available:

```
sfdocs products --source dev
sfdocs products --source help
```

Explore one section (page list with titles):

```
sfdocs tree --source dev --product marketing-cloud --deep
```

Fetch one page and print it to the screen:

```
sfdocs get "https://developer.salesforce.com/docs/marketing/marketing-cloud/guide/rate-limiting.md" -o -
```

Save one help article to a file:

```
sfdocs get "mktg.mc_overview_limits_api.htm" -o api-limits.md
```

Dump a whole section into a folder (safe to stop and rerun):

```
sfdocs dump --source dev --product marketing-cloud -o mc-docs
```

Search inside what you already downloaded:

```
sfdocs search "rate limit" -o mc-docs
```

## Common requests, step by step

**Marketing Cloud developer documentation** (SOAP, REST, AMPscript, SSJS):

```
sfdocs tree --source dev --product marketing-cloud --deep --format json
sfdocs dump --source dev --product marketing-cloud -o mc-dev-docs
```

**Marketing Cloud on Salesforce Help** (setup guides, limits, Email Studio,
Automation Studio, Journey Builder):

```
sfdocs dump --source help --area mktg -o mc-help
sfdocs search "data view" -o mc-help
```

**Service Cloud help**:

```
sfdocs dump --source help --area service -o service-help
```

**Service Cloud developer documentation**:

```
sfdocs dump --source dev --product service-cloud -o service-dev-docs
```

**Data Cloud help**:

```
sfdocs dump --source help --area data -o data-cloud-help
```

**Data Cloud developer documentation**:

```
sfdocs dump --source dev --product data-cloud -o data-cloud-dev-docs
```

**Everything at once**:

```
sfdocs dump-all -o out
```

## All commands

| Command | What it does |
|---|---|
| `sfdocs products --source dev\|help` | list the available sections |
| `sfdocs tree --source S [--product ID \| --area ID] [--deep]` | show the pages inside a section |
| `sfdocs dump --source S (--product ID \| --area ID) [-o DIR]` | download a section (resumable) |
| `sfdocs dump-all [-o DIR]` | download everything |
| `sfdocs get <url or article-id> [-o FILE\|-]` | fetch one page (`-o -` prints it) |
| `sfdocs search "text" -o DIR` | search inside downloaded files |
| `sfdocs guides --product ID` | list the sub-guides of a dev product |
| `sfdocs stats -o DIR` | counts and size of a dump |
| `sfdocs verify -o DIR` | check a dump for problems |
| `sfdocs fwuid` | show the help portal token used internally (debugging) |
| `sfdocs crawl -o DIR` | fetch pages linked from an existing dump |

Useful flags: `--workers N` (speed), `--limit N` (try a small run first),
`--fresh` (ignore previous progress), `--format json` (machine-readable
output), `--guides word1 word2` (only these sub-guides).

## Tips for AI agents

Every listing command accepts `--format json`, and `sfdocs get ... -o -`
returns a single page on stdout. A typical agent loop:

1. `sfdocs products --source dev --format json` and pick a section
2. `sfdocs tree --source dev --product ID --deep --format json` to see exact pages
3. `sfdocs get "<page url>" -o -` to read one page, or
   `sfdocs dump --source dev --product ID -o DIR --json` for bulk

More details in [docs/AGENTS.md](docs/AGENTS.md).

## Troubleshooting

- **403 errors** - Salesforce blocks non-browser traffic; the tool impersonates
  Chrome via `curl-cffi`. Keep the package up to date.
- **Help pages come back empty** - the help portal rotates an internal token
  after site updates. Run `sfdocs fwuid` and dump again; the tool also
  refreshes it automatically.
- **A run stopped halfway** - rerun the exact same command. Finished pages are
  skipped, only what is missing gets fetched.

## Learn more

**Full guide with every flag and copy-paste recipes:
[docs/USAGE.md](docs/USAGE.md)**

## Documentation

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) - endpoints, page formats, how
  the converters work
- [docs/AGENTS.md](docs/AGENTS.md) - notes for AI agents
- [docs/LOCAL-MIRROR.md](docs/LOCAL-MIRROR.md) - building a complete offline
  mirror of both portals
- [CHANGELOG.md](CHANGELOG.md) - version history

## License

MIT for the tool code. Salesforce documentation stays the property of
Salesforce, Inc. See [LEGAL.md](LEGAL.md).
