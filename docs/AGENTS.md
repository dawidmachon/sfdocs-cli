# Using sfdocs from AI agents

Complete flag reference and recipes: [USAGE.md](USAGE.md).


`sfdocs` is designed for a *explore → pick → retrieve* loop. All listing
commands accept `--format json`; single pages can be printed straight to
stdout so an agent can read them without touching the filesystem.

## Recommended loop

```bash
# 1. what sections exist?
sfdocs products --source dev   --format json
sfdocs products --source help  --format json

# 2. drill into one section (exact page list + titles; cached per guide)
sfdocs tree --source dev --product pardot --deep --format json

# 3a. retrieve exactly one page (stdout)
sfdocs get "https://developer.salesforce.com/docs/atlas.en-us.object_reference.meta/object_reference/sforce_api_objects_account.htm" -o -

# 3b. or dump a whole section / book subset
sfdocs dump --source dev --product pardot -o out/ --json
sfdocs dump --source dev --product product-docs --guides apexref -o out/ --json
sfdocs dump --source help --area data -o out/ --json
```

## Command semantics an agent can rely on

| Behavior | Guarantee |
|---|---|
| `--format json` | machine-readable listings/summaries, UTF-8, no ANSI noise |
| `sfdocs get <url> -o -` | page Markdown on stdout; exit code 1 + stderr message if unavailable |
| `sfdocs dump --json` | prints `{"source","container","out","totals":{status:count}}` |
| interrupted dump | rerun the same command — `manifest.json` resumes; `--fresh` resets |
| statuses in manifest | `ok` fetched · `no_md`/`no_content`/`not_found`-class = page genuinely absent · `fail_*` = transient, retry by rerun |
| `tree --deep` | titles come from the site's own guide TOCs (ground truth) |

## More commands

- `sfdocs search "query" -o DIR --format json` — full-text search over dumped pages
- `sfdocs guides --product ID --format json` — atlas guide list + page titles
- `sfdocs stats -o DIR --format json` — dump counts + size
- `sfdocs fwuid` — inspect the help-portal framework uid (debug)
- `sfdocs crawl -o DIR --dry-run` — preview self-healing link-crawl

## Tips

- Prefer `tree --deep --format json` over scraping HTML yourself — the tool
  already handles stale index URLs and three different page formats.
- For targeted questions, `sfdocs get <page-url> -o -` is cheapest (1–3 HTTP
  requests); dumps are for bulk.
- Section ids are stable slugs (`pardot`, `data-cloud`, `mktg`, `service`…);
  store them in your plan rather than full URLs.
- Rate limiting is built in; do not add your own parallel fetches against
  Salesforce on top of a running dump.
