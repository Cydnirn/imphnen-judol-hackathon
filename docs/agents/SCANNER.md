# Scanner — judol discovery

Harvests **candidate** judol domains from public search APIs into `state/link.csv`.
It is a discovery tool, not a submission tool: a row here is a lead, not a claim.

```
python3 scripts/scanner/run_scan.py --source urlscan --limit 200
python3 scripts/scanner/run_scan.py --source urlscan --keyword slot --keyword togel --dry-run
python3 scripts/scanner/run_scan.py --export-snapshot      # refresh docs/agents/SEEDS-live.csv
```

Tests: `python3 -m unittest discover -s scripts/tests -p 'test_*.py'`

## What it does not do

- It never writes under `submissions/`. Promotion of a row into a submission is a
  separate, deliberate step by an investigation agent (AGENTS.md §3).
- It never fetches a candidate domain. Sources are queried; the domain is recorded
  as a string. That is the public-page-only rule (AGENTS.md §2.7).
- It never authenticates, never sends a POST/PUT/DELETE to a target, and never
  probes `.git`, `.env`, or admin paths. All `DEEP_*` items are out of scope.
- A row is **not** a claim. HB §9.2 no. 14: "the model said it is judol" is not
  evidence, and neither is a scanner verdict. Every claim still needs its own
  evidence page in the dossier.

## Sources, and their measured precision

Measured 2026-12-06, same day, same query style (100 rows each):

| Source | Query | Precision | Notes |
|---|---|---|---|
| **urlscan.io** Search API | `page.title:slot` | **100 %** (1/100 noise) | Primary. No key, no login, ~1.3 s/query. Returns `ip`, `asnname`, `server`, `tlsIssuer`, `domainAgeDays`, `title`, a screenshot URL and a permanent result permalink. |
| urlscan.io | `page.title:togel` | 100 % (0 noise) | |
| urlscan.io | `page.title:zeus` | 100 % | One false positive: an electrical contractor. |
| Meta Ad Library | `"slot gacor"` exact phrase, `country=ID` | **0 %** | ~2,900 results claimed, 14 cards render (virtualised DOM). Returned property ads and Vietnamese real-estate copy. |

So **urlscan is the discovery engine**; Ad Library is kept only because it supplies
`ad_library_id` + advertiser, which is what an `ADS_NETWORK` / `ADS_REDIRECT` claim
rests on. The Ad Library adapter stamps every row `needs_review` on purpose.

## Sources deliberately excluded

Measured the same day. Each is blocked for a reason that would survive an audit
question, not just because it was inconvenient:

| Surface | Evidence | Why excluded |
|---|---|---|
| Instagram | `robots.txt` → `User-agent: * / Disallow: /`; Meta's notice prohibits automated collection without written permission. Logged-out `#slotgacor` returned a 668-character page with **zero posts**. | Robots-disallowed **and** login-walled. |
| X / Twitter | `x.com/search` → **403** `Access to x.com was denied`. | Auth required. |
| TikTok | `robots.txt`: `Disallow: /` for AI/crawler agents; `*` allows only `/tag`, `/discover`, `/share`. `/tag/slotgacor` → "Couldn't find this hashtag / Log in". | Robots-disallowed **and** login-walled. |

Scraping any of them would be an argument at audit for a `[DQ]`, and the sourced
alternative (urlscan) is measurably better anyway.

## The free-host grouping bug this fixed

`scripts/crawler/schema.py` `MULTI_SUFFIX` knew about `co.id`, `ac.id` and friends
but not the free-host registries judol actually uses. Before the fix:

```
ac-loginhtml-amp.pages.dev   -> etld1 "pages.dev"     WRONG
akun-login.pages.dev         -> etld1 "pages.dev"     WRONG   (collides with the above)
slotgacor88.blogspot.com     -> etld1 "blogspot.com"  WRONG
```

`seed_harvester` dedupes on eTLD+1, so every judol site on Pages, Blogspot, Vercel,
Netlify, GitHub Pages, Weebly, Firebase and Workers collapsed into one row and all
but the first was silently discarded. ADR-006 fixes it; the first real run produced
**74 distinct free-host domains** where the old code would have kept one.

## `state/link.csv` columns

`domain, etld1, source, source_query, first_seen, title, ip, asn, server, tls_issuer,
domain_age_days, judol_score, precision_verdict, ad_library_id, advertiser,
screenshot_url, result_url, notes`

- `state/link.csv` is git-ignored: it holds third-party page data and churns.
- `docs/agents/SEEDS-live.csv` is the **committed, dated snapshot** — `judol` rows
  only, ranked by `judol_score`, capped at 200, with a `# snapshot: <ISO>` header.
  This is the file a write-up cites.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | every keyword ran and its rows were written |
| 2 | setup problem (unreadable state dir, bad flag, empty ledger for `--export-snapshot`) |
| 3 | one or more keywords were skipped after retries; the rows that did land are still written |

A skipped keyword is never silently reported as an empty one — that distinction is
what stops a dead source from looking like a clean run.
