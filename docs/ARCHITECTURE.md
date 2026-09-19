# Architecture

```
sfdocs/
├── cli.py            argparse CLI + interactive menus (entry: sfdocs / python -m sfdocs)
├── http.py           FetchClient: TLS impersonation, global rate limiter, backoff
├── convert.py        HTML->Markdown converters (dita / help-xhtml / LWR)
├── store.py          DumpStore: output layout, manifest.json, resume, retry passes
└── sources/
    ├── base.py       Source / Container / Page / TreeNode contracts
    ├── devdocs.py    developer.salesforce.com/docs
    └── helpportal.py help.salesforce.com
```

## Source: developer docs (`dev`)

Endpoints (all GET, guest access):

| Endpoint | Returns |
|---|---|
| `GET /docs/llms.txt` | master index → `llms-<product>.txt` files (47 products) |
| `GET /docs/llms-<product>.txt` | page list. Two entry formats: `.md` URLs (fetch directly) and `.htm` atlas URLs (see below) |
| `GET /docs/get_document/<guide>.meta` | JSON: `deliverable`, `version.doc_version`, `toc` (jsTree = ground-truth page list with titles) |
| `GET /docs/get_document_content/<deliverable>/<page>.htm/en-us/<doc_version>` | JSON: `{id, title, content}` — DITA-style HTML |
| `GET <page>.html` (new-style URLs) | SSR HTML containing `<doc-content-layout>` (LWR converter) |
| `GET <page>.md` | works only for llms `.md`-format pages |

Atlas quirks:
- llms.txt contains stale `.htm` URLs; the per-guide TOC is the ground truth —
  pages absent from the TOC are skipped (`stale`).
- Relative links inside content are resolved against the canonical page URL
  `/docs/<guide>/<deliverable>/…`.
- Code blocks carry `class="codeblock brush:<lang>"` → converted to fenced
  blocks with language.

Edge behavior: non-browser TLS fingerprints get 403 (Akamai-style). All
requests go through `FetchClient` (curl_cffi `impersonate="chrome"`), with a
global ~8 req/s limiter, cooldown + rotation on 403/429, and 2 retry passes.

## Source: help portal (`help`)

| Endpoint | Returns |
|---|---|
| `GET /apex/Help_SiteMapExternal?page=N&producttype=<area>` | 100 article ids per page |
| `POST /s/sfsites/aura` (`Help_ArticleDataController.getData`) | article record: `Content__c` (XHTML), `Title__c`, `ToC_Topic_Id__c`, … |

The Aura POST needs three form fields: `message` (action envelope),
`aura.context` (contains `fwuid`, taken from any page shell), `aura.token`
(literal `null` — guest access). `fwuid` changes with site deployments; if
dumps suddenly return fallback content, refresh it from any article page's
HTML and pass `--fwuid`.

Hierarchy (`ToC_Topic_Id__c`) groups articles into books but the exact TOC
tree is not exposed by an API — grouping is derived per article.

## Output layout

```
<out>/
├── manifest.json          {"<relative page path>": "ok|no_md|no_content|fail_*"}
└── <source>/<container>/… # mirrors the site's own path structure
```

## Extending

Implement `sfdocs/sources/base.py:Source` (containers / iter_pages /
fetch_page / tree / resolve), register it in `sfdocs/sources/__init__.py` and
add CLI plumbing in `cli.py`. Candidate future sources: Trailhead, architect
center, release notes.
