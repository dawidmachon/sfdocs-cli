#!/usr/bin/env python3
"""Count articles per producttype in help.salesforce.com sitemaps."""
import re, sys, time
from concurrent.futures import ThreadPoolExecutor, as_completed
from curl_cffi import requests

BASE = "https://help.salesforce.com/apex/Help_SiteMapExternal?page={p}&producttype={pt}"
TYPES = ["data", "service", "sales", "platform", "experience", "commerce",
         "analytics", "ai", "ind", "cc", "xcloud", "slack", "sfdo"]
s = requests.Session(impersonate="chrome")

def walk(pt, max_pages=600):
    ids, page, empty_streak = set(), 1, 0
    while page <= max_pages:
        try:
            r = s.get(BASE.format(p=page, pt=pt), timeout=60)
            if r.status_code != 200:
                break
            found = set(re.findall(r"id=([a-zA-Z0-9_.]+\.htm)", r.text))
        except Exception:
            time.sleep(2)
            continue
        new = found - ids
        if not new:
            break
        ids |= new
        page += 1
        time.sleep(0.15)
    return pt, len(ids), page - 1

results = {}
with ThreadPoolExecutor(max_workers=5) as ex:
    futs = {ex.submit(walk, pt): pt for pt in TYPES}
    for f in as_completed(futs):
        pt, n, pages = f.result()
        results[pt] = (n, pages)
        print(f"{pt:12} {n:6} articles  ({pages} sitemap pages)", flush=True)

total = sum(n for n, _ in results.values()) + 6064  # mktg known
print(f"\nmktg         {6064:6} (done)")
print(f"TOTAL listed: {total} articles across {len(results)+1} product types")
