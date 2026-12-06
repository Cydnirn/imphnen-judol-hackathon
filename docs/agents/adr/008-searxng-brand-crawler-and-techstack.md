# ADR-008 — SearXNG brand discovery, pattern learning, and passive techstack compilation

- **Status:** proposed
- **Date:** 2026-12-06
- **Deciders:** human owner, orchestrator
- **Affects:** REC-01, REC-02, INV-01, `scripts/crawler/`

## Context

`datasets/judol_sites_unique.txt` holds 48 deduplicated judol brand names extracted from social/comment spam (`alexis17`, `mandalika77`, `pulauwin`, `j200m`, etc.), not resolvable domain names. Today `scripts/crawler/seed_harvester.py` only ingests existing domain lists or `crt.sh` wildcard queries, and `scripts/crawler/dataset_compiler.py` (`CSV_COLUMNS`) records only `server_header` with no structured web-technology breakdown.

To turn brand lists into live, clustered, tech-annotated seed datasets without violating `HB §9.1 no. 2` (search-engine results are never evidence) or `AGENTS.md §2 no. 7` / `HB §9.2 no. 10` (public-page, passive `GET`/`HEAD` only; no `DEEP_*` probing), the pipeline needs a documented Stage-1 search bridge, updated brand/keyword patterns, and a passive-only techstack schema before any crawler code is modified.

## Options

| Option | Pros | Cons | Cost |
|---|---|---|---|
| A — SearXNG (`SEARXNG_URL`, default local `localhost:8888`) for Stage-1 brand-to-domain discovery + `judol_sites_unique.txt` pattern expansion + 5 passive techstack columns in `CSV_COLUMNS` | Free/self-hosted metasearch, reproducible query templates, zero active probing, backward-compatible CSV schema | Requires local Docker/Podman SearXNG (or remote `SEARXNG_URL`) with `json` format enabled; upstream engines may throttle bursts | ~1–2 h implementation (future PR); 0 Netra RPM |
| B — Commercial SERP API (SerpAPI/Google CSE) + Wappalyzer/active probe | Higher initial SERP stability | Paid API key management, active tech probing risks `HB §9.2 no. 10` / `DEEP_*` rejection | API cost + audit risk |
| C (do nothing) | Zero changes | 48 brand names in `datasets/judol_sites_unique.txt` remain unresolvable by Stage 1; dataset lacks techstack columns | Manual domain lookup during 24 h window |

## Decision

We will adopt **Option A** as the crawler specification in `docs/agents/CRAWLER.md`:

1. **Stage-1 SearXNG discovery:** `seed_harvester.py` will support `--searxng-url` (defaulting to `SEARXNG_URL` or `http://localhost:8888`) and `--brand-file` (e.g. `datasets/judol_sites_unique.txt`), issuing paced JSON queries (`?q=...&format=json`), filtering social/video/aggregator noise hosts, and tagging outputs with `seed_source="searxng"`. SearXNG results are strictly Stage-1 hypotheses and never enter `claims.json` or dossier screenshots (`HB §9.1 no. 2`).
2. **Learned site patterns:** `signal_extractor.py` will incorporate the three pattern classes observed in `datasets/judol_sites_unique.txt` (numbered brand series, compound judol roots without digits, and digit-embedded brands like `j200m`) and extend `JUDOL_KEYWORDS` with missing roots (`gacha`, `hoki`, `win`).
3. **Passive techstack compilation:** `schema.CSV_COLUMNS` and `dataset_compiler.py` will add five passive-only columns—`tech_webserver`, `tech_cdn_waf`, `tech_language`, `tech_framework`, `tech_cms`—derived offline in `signal_extractor.py` from already-captured `headers.txt` and `page.html`, keeping `server_header` for backward compatibility.

## Consequences

- **Easier:** Turning comment-mined brand names (`datasets/judol_sites_unique.txt`) into normalized `eTLD+1` seeds and grouping clusters that share identical web/CDN/CMS stacks.
- **Harder / Forbidden:** Active tech-stack probing (version endpoints, `/wp-json` fuzzing, `DEEP_*` paths) remains strictly forbidden.
- **Gates:** G1 (`re-fetch reproduces`) continues to rely on Stage-2 `passive_fetcher.py` raw captures, never SearXNG snippets. G2 (`eTLD+1` dedup) still collapses subdomains before cluster counting.
- **Reversibility:** Removing SearXNG or techstack columns only requires dropping optional Stage-1 flags and trailing CSV columns.

## Scoring impact

Not directly scoring-related; improves Stage-1 seed yield and cluster-grouping triage for `REC-01`–`REC-03` and `INV-01`.

## Rollback

Revert `docs/agents/CRAWLER.md` and this ADR before code implementation; once implemented, the five new CSV columns are additive and optional.

## Follow-up tasks

Tracked collaboratively with exact file boundaries and test commands in [`docs/superpowers/plans/2026-12-06-searxng-crawler-todo.md`](../../superpowers/plans/2026-12-06-searxng-crawler-todo.md):

- [ ] Implement `--searxng-url`, `--brand-file`, and noise-domain filtering in `scripts/crawler/seed_harvester.py` + tests in `scripts/tests/test_seed_harvester.py`.
- [ ] Extend `JUDOL_KEYWORDS`, `SERIES_PATTERNS` / compound-brand matching, offline techstack extraction, and `MULTI_SUFFIX` sync (`ADR-006`) in `scripts/crawler/signal_extractor.py` + tests in `scripts/tests/test_signal_extractor.py`.
- [ ] Add `tech_webserver`, `tech_cdn_waf`, `tech_language`, `tech_framework`, `tech_cms` to `scripts/crawler/schema.py` and `scripts/crawler/dataset_compiler.py` (plus sync `weebly.com` in `dataset_compiler.MULTI_SUFFIX` per `ADR-006`) + tests.
- [ ] Pass optional `--searxng-url` / `--brand-file` through `scripts/crawler/run_pipeline.py` without breaking existing `--input` flows.
