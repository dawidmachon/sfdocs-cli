# Legal / usage notes

## The tool

The code in this repository is MIT-licensed and contains **no Salesforce
content**.

## Fetched content

Salesforce documentation (developer.salesforce.com/docs and
help.salesforce.com) is proprietary: **© Salesforce, Inc. All rights reserved.**

What this means for users of this tool:

- ✅ You may fetch pages for **personal or internal use**: offline reference,
  local search, RAG / LLM context, migrations of your own integrations.
- ✅ Salesforce explicitly publishes `llms.txt` indexes on
  `developer.salesforce.com` for machine (LLM/agent) consumption, and
  `help.salesforce.com/robots.txt` allows crawling `/docs`-style article
  endpoints.
- ❌ You may **not republish** fetched content — public mirrors, doc dumps,
  websites or repositories containing Salesforce documentation text violate
  Salesforce's [Trademark & Copyright Usage Guidelines]
  (https://www.salesforce.com/company/legal/tmcusageguidelines/) ("Use of
  Copyrighted Content: you may not use or display any of Salesforce's content…
  for any purpose") absent written authorization.
- ❌ Do not use Salesforce trademarks in product/repo names that imply
  affiliation, and keep the required attribution when quoting works.

Keep fetched content **local**. If you build something public on top of this
tool, ship the tool — not the data.
