# SearXNG Crawler & Passive Techstack — Team Implementation TODO

> **Spec & Governance:** [CRAWLER.md](../../agents/CRAWLER.md) · [ADR-008](../../agents/adr/008-searxng-brand-crawler-and-techstack.md) · [CONTRACTS.md §11](../../agents/CONTRACTS.md#11-compiled-crawl-dataset-contract-osint_crawl_datasetcsv) · [SCANNER.md](../../agents/SCANNER.md)  
> **Task Board:** [WORKLOAD.md](../../agents/WORKLOAD.md) (`REC-01`, `REC-02`)  
> **Sibling Plan:** [`2026-12-06-judol-discovery-scanner.md`](./2026-12-06-judol-discovery-scanner.md) is **implemented on `main`** (`scripts/scanner/`, `state/link.csv`, `docs/agents/SEEDS-live.csv`).  
> **Status:** Spec merged to `main`; the remaining pending crawler work (`T1`–`T5`) lives below. Claim a task by adding your name/handle in the **Owner** column and flipping `- [ ]` to `- [x]` in your PR.

---

## Current State vs. Target State (`main`)

| Component | Current on `main` | Target (`ADR-008`) |
|---|---|---|
| `scripts/crawler/seed_harvester.py` | Accepts `--input` (`.txt`/`.csv`/`.jsonl`) and `--crtsh-query` only | Add `--searxng-url` (`SEARXNG_URL` env, default `http://localhost:8888`), `--brand-file` (`datasets/judol_sites_unique.txt`), query templates, pacing/jitter, noise-domain filter, `seed_source="searxng"` |
| `scripts/crawler/signal_extractor.py` | Matches numbered series `^[a-z]{2,}\d{1,5}$` (misses `j200m`), lacks `gacha` and phrase-anchored `"slot hoki"` / `"link hoki"` / `"situs hoki"` / `"slot win"` keywords, has no techstack extractor, and its local `MULTI_SUFFIX` lacks `ADR-006` free-host suffixes | Extend `SERIES_PATTERNS` + compound-root matching, add missing `JUDOL_KEYWORDS` (guarding `AMBIGUOUS` tokens `"hoki"` / `"toto"` / `"4d"`), add offline `extract_techstack()` from headers/HTML, and sync `MULTI_SUFFIX` with `schema.MULTI_SUFFIX` |
| `scripts/crawler/schema.py` & `dataset_compiler.py` | 23 columns (`domain`…`evidence_dir`); `dataset_compiler.MULTI_SUFFIX` missing `weebly.com` (`ADR-006`) | Add 5 passive techstack columns (`tech_webserver`, `tech_cdn_waf`, `tech_language`, `tech_framework`, `tech_cms`), `LIST_FIELDS`, `ALIASES`, and sync `weebly.com` |
| `scripts/crawler/run_pipeline.py` | Runs 4 stages via `--input` (including `state/link.csv` / `docs/agents/SEEDS-live.csv` from `scripts/scanner/`) | Optional pass-through for `--searxng-url` and `--brand-file` while keeping `--input` intact |

---

## Integration with `scripts/scanner/` (`state/link.csv` & `SEEDS-live.csv`)

The sibling discovery scanner (`scripts/scanner/run_scan.py`, implemented on `main`) is **upstream** of Stage 1, not a separate pipeline:

- `run_scan.py` (urlscan.io Search API + Meta Ad Library) writes normalized leads to `state/link.csv` and exports snapshots to `docs/agents/SEEDS-live.csv`.
- `scripts/crawler/seed_harvester.py` already parses `.csv` inputs using `HOST_KEYS = ("domain", "url", "host", "hostname", "site")`, so `python3 scripts/crawler/run_pipeline.py --input state/link.csv` (or `--input docs/agents/SEEDS-live.csv`) bridges scanner leads directly into Stage 2–4 passive capture, offline signal extraction, and `state/osint_crawl_dataset.csv` compilation.
- SearXNG brand discovery (`T1`) complements `scanner` as an additional `seed_source="searxng"` input rather than replacing `urlscan` or `adlibrary` discovery.

---

## Guardrails (Must Not Violate)

1. **Python stdlib only** in `scripts/crawler/` — no `requests`, `beautifulsoup4`, `wappalyzer`, or third-party packages.
2. **Passive `GET`/`HEAD` only (`AGENTS.md §2 no. 7`, `CONTEXT.md`)** — never probe `/wp-json`, `.git`, `.env`, admin paths, or claim `DEEP_*` items.
3. **SearXNG results are Stage-1 hypotheses only (`HB §9.1 no. 2`)** — never put search-engine result pages/snippets into `claims.json` or dossier screenshots. Every surviving domain must be directly fetched by `passive_fetcher.py` / `capture_evidence.py`.
4. **Offline Stage 3 (`signal_extractor.py`)** — zero network calls; extract techstack only from already-captured headers (`headers` dict / `headers.txt`) and `page.html`. Leave cells empty (`""`) when absent.
5. **Keep existing unit tests green** before opening/merging a PR:
   ```bash
   python3 -m unittest discover -s scripts/tests -p 'test_*.py'
   ```

---

## Parallelizable Tasks (Split by File Ownership)

> Tasks 1, 2, and 3 touch disjoint crawler modules so up to 3 teammates can work in parallel with minimal merge conflicts.

| Task | Module / Files | Owner | Depends | Status |
|---|---|---|---|---|
| **T1** | `scripts/crawler/seed_harvester.py`, `scripts/tests/test_seed_harvester.py` | _unassigned_ | — | `todo` |
| **T2** | `scripts/crawler/signal_extractor.py`, `scripts/tests/test_signal_extractor.py` | _unassigned_ | — | `todo` |
| **T3** | `scripts/crawler/schema.py`, `scripts/crawler/dataset_compiler.py`, `scripts/tests/test_dataset_compiler.py`, `scripts/tests/test_suffix_lists_agree.py` | _unassigned_ | — | `todo` |
| **T4** | `scripts/crawler/run_pipeline.py` | _unassigned_ | T1 | `todo` |
| **T5** | `docs/agents/adr/008-searxng-brand-crawler-and-techstack.md`, `docs/agents/CRAWLER.md`, `docs/agents/CONTRACTS.md`, `docs/agents/WORKLOAD.md` | _unassigned_ | T1, T2, T3, T4 | `todo` |

---

### T1 — Stage 1: SearXNG Brand-to-Domain Harvester
**Files:** `scripts/crawler/seed_harvester.py`, `scripts/tests/test_seed_harvester.py`

- [ ] Add CLI flags `--searxng-url` (fallback to `os.environ.get("SEARXNG_URL", "http://localhost:8888")` when SearXNG mode is enabled) and `--brand-file` (e.g. `datasets/judol_sites_unique.txt`).
- [ ] Implement brand query expansion per `CRAWLER.md §4.1`:
  - `"<brand>" "link alternatif"`
  - `"<brand>" slot OR togel`
  - `"<brand>" login OR daftar`
- [ ] Query `<searxng_url>/search?q=...&format=json` using `urllib.request` with configurable delay + jitter (`1.5–3.0 s` default) and clean handling of HTTP `429` / non-JSON errors.
- [ ] Filter out noise domains (and their subdomains) before emitting `seeds.jsonl`, staying aligned with `scanner.precision.NOISE_HOSTS` (`scripts/scanner/precision.py`): Indonesian marketplaces & chat/map shorteners (`shopee.co.id`, `lazada.co.id`, `tokopedia.com`, `bukalapak.com`, `blibli.com`, `wa.me`, `maps.app.goo.gl`, `amazon.com`), social media (`youtube.com`, `youtu.be`, `facebook.com`, `instagram.com`, `tiktok.com`, `x.com`, `twitter.com`, `reddit.com`), wikis/forums (`wikipedia.org`, `kaskus.co.id`, `quora.com`), app stores (`play.google.com`, `apps.apple.com`), and code/doc hosts (`github.com`). Reuse or keep synchronized with `scanner.precision.NOISE_HOSTS`.
- [ ] Normalize URLs with `schema.normalize_domain()`, dedupe on `schema.extract_etld1()`, and tag emitted records with `seed_source="searxng"` (or caller-provided `--seed-source`).
- [ ] Add mocked HTTP unit tests in `scripts/tests/test_seed_harvester.py` (no live network in tests).

### T2 — Stage 3: Brand Patterns, Offline Techstack & `MULTI_SUFFIX` Sync
**Files:** `scripts/crawler/signal_extractor.py`, `scripts/tests/test_signal_extractor.py`

- [ ] Extend `SERIES_PATTERNS` to match digit-embedded brands like `j200m` (`^[a-z]{1,4}\d{2,4}[a-z]{1,3}$`) and support Class 2 compound-judol brands (`pulauwin`, `garudahoki`, `koislot`, `pokerbola`) when paired with `JUDOL_KEYWORDS` hits (`CRAWLER.md §4.2`).
- [ ] Add missing dataset roots to `JUDOL_KEYWORDS`: `"gacha"` plus phrase-anchored variants (`"slot hoki"`, `"link hoki"`, `"situs hoki"`, `"slot win"`). Do **not** add bare `"hoki"` (or bare `"win"`) as a standalone decisive `JUDOL_KEYWORDS` hit without corroboration, matching `scripts/scanner/precision.py` (`AMBIGUOUS` classifies `"hoki"` alongside `"toto"` / `"4d"` as requiring review on a single hit); either phrase-anchor as above or flag `"hoki"` / `"toto"` / `"4d"` as ambiguous tokens requiring `>= 2` distinct hits or `SERIES_PATTERNS` / brand-series corroboration before treating a page as a judol candidate.
- [ ] Implement offline passive techstack extraction (`extract_techstack(headers, page_html)`) producing:
  - `tech_webserver` (str): non-CDN origin server from `Server` header (`nginx`, `apache`, `litespeed`, `openresty`, `caddy`)
  - `tech_cdn_waf` (list[str]): `cloudflare`, `cloudfront`, `sucuri`, `akamai`, `fastly` from headers (`Server`, `CF-Ray`, `X-CDN`, `Via`, `X-Sucuri-ID`, `X-Amz-Cf-Id`) and HTML (`cdn-cgi`)
  - `tech_language` (list[str]): `php`, `nodejs`, `aspnet`, `java`, `python` from `X-Powered-By`, `Set-Cookie` (`PHPSESSID`, `JSESSIONID`, `ASP.NET_SessionId`, `csrftoken`), and passive HTML hints
  - `tech_framework` (list[str]): `laravel`, `nextjs`, `nuxt`, `react`, `vue`, `angular`, `express` from headers/cookies/HTML markers (`/_next/static/`, `/_nuxt/`, `ng-version`, `data-reactroot`, `id="__next"`)
  - `tech_cms` (list[str]): `wordpress`, `joomla`, `drupal`, `shopify` from `<meta name="generator">`, `X-Generator`, and HTML paths (`/wp-content/`, `/wp-includes/`, `/templates/`, `Shopify.theme`)
- [ ] Sync `signal_extractor.MULTI_SUFFIX` with `schema.MULTI_SUFFIX` (including the 10 free-host suffixes from `ADR-006`) so `etld1()` never collapses `*.pages.dev` or `*.blogspot.com` differently across stages.
- [ ] Add unit tests in `scripts/tests/test_signal_extractor.py` covering `j200m`, compound roots, new keywords, all 5 `tech_*` fields (including empty-when-absent), and free-host `etld1`.

### T3 — Stage 4: Schema & Compiler Techstack Columns
**Files:** `scripts/crawler/schema.py`, `scripts/crawler/dataset_compiler.py`, `scripts/tests/test_dataset_compiler.py`, `scripts/tests/test_suffix_lists_agree.py`

- [ ] Append `tech_webserver`, `tech_cdn_waf`, `tech_language`, `tech_framework`, `tech_cms` to `schema.CSV_COLUMNS` and `dataset_compiler.COLUMNS` (keep existing 23 columns in exact order for backward compatibility).
- [ ] Add `tech_cdn_waf`, `tech_language`, `tech_framework`, `tech_cms` to `dataset_compiler.LIST_FIELDS` and add `ALIASES` entries for all 5 columns.
- [ ] Sync `weebly.com` into `dataset_compiler.MULTI_SUFFIX` (tracked follow-up from `ADR-006`).
- [ ] Verify `scripts/tests/test_suffix_lists_agree.py` and `scripts/tests/test_dataset_compiler.py` pass with the new columns.

### T4 — Pipeline Wrapper Integration
**Files:** `scripts/crawler/run_pipeline.py`

- [ ] Add optional `--searxng-url` and `--brand-file` arguments to `run_pipeline.py` and pass them to `seed_harvester.py` when supplied, leaving existing `--input` usage unchanged.

### T5 — Finalize Docs After Code Lands
**Files:** `docs/agents/adr/008-searxng-brand-crawler-and-techstack.md`, `docs/agents/CRAWLER.md`, `docs/agents/CONTRACTS.md`, `docs/agents/WORKLOAD.md`

- [ ] Run full test suite (`python3 -m unittest discover -s scripts/tests -p 'test_*.py'`) and confirm all tests pass.
- [ ] Flip `ADR-008` status from `proposed` to `accepted` in `008-searxng-brand-crawler-and-techstack.md` and `WORKLOAD.md`.
- [ ] Remove the "pending implementation" caveats from `CRAWLER.md`, `CONTRACTS.md` §11, and `ENVIRONMENT.md`.
