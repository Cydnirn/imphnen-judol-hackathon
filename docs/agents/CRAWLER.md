# Crawler & Dataset Compilation — SearXNG, Brand Patterns & Passive Techstack

> Authoritative specification for the passive OSINT pipeline (`scripts/crawler/`) from
> seed discovery through compiled CSV/JSON datasets. Governed by `AGENTS.md` §2,
> `CONTEXT.md`, and [ADR-008](adr/008-searxng-brand-crawler-and-techstack.md).
>
> **Implementation Status (`main`):** Base Stage 1–4 scripts (`seed_harvester.py --input/--crtsh-query`,
> `passive_fetcher.py`, `signal_extractor.py`, `dataset_compiler.py`, `run_pipeline.py`) are live on `main`
> with 23 CSV columns (`domain`…`evidence_dir`). The **SearXNG bridge (`--searxng-url`, `--brand-file`),
> brand-pattern extensions (§4.2), and 5 passive techstack columns (§5.1)** are **proposed (`ADR-008`) and
> not yet implemented** in `scripts/crawler/` — see the team task checklist in
> [`docs/superpowers/plans/2026-12-06-searxng-crawler-todo.md`](../superpowers/plans/2026-12-06-searxng-crawler-todo.md).

---

## 1. Compliance Boundary (Non-Negotiable)

1. **Public-page, passive `GET`/`HEAD` only (`AGENTS.md §2 no. 7`, `CONTEXT.md`):** Never fuzz paths, probe `/wp-json` or admin panels, submit forms, or claim `DEEP_*` items.
2. **SearXNG is for seed discovery only (`HB §9.1 no. 2`):** Search-engine result pages and snippets are **forbidden as evidence**. Every domain discovered via SearXNG enters Stage 1 as a hypothesis (`seed_source="searxng"`) and must be fetched directly by Stage 2 (`passive_fetcher.py`) to produce reproducible raw evidence.
3. **Registrable domain identity (`ADR-003`, `HB §6.3 no. 4`):** All deduplication and cluster sizing operate on `eTLD+1` (using `schema.MULTI_SUFFIX`), never raw hostnames.
4. **AI separation (`HB §9.2 no. 14`):** The crawler pipeline is 100% deterministic (Python stdlib). Netra AI (`deepseek/deepseek-v4.1-flash:uncensored`) may supply keyword/brand lists externally (`REC-01`), never decide claims or scores inside the crawler.

---

## 2. End-to-End Pipeline

```
datasets/judol_sites_unique.txt (48 brand names) + manual/Netra seeds + crt.sh
   │
   ▼  SearXNG JSON API (SEARXNG_URL, default http://localhost:8888)
   │  query templates + noise-domain exclusion + pacing (seed_source="searxng")
   ▼
Stage 1: seed_harvester.py ──► seeds.jsonl (normalized, eTLD+1 deduped)
   ▲
   │  --input state/link.csv or docs/agents/SEEDS-live.csv (via HOST_KEYS: domain)
   │  from scripts/scanner/run_scan.py (urlscan + Meta Ad Library, implemented on main)
   │
   ▼
Stage 2: passive_fetcher.py ──► fetched.jsonl + evidence/<etld1>/ (headers, dns, whois, page.html)
   │
   ▼  (zero network / offline)
Stage 3: signal_extractor.py ──► enriched.jsonl (keywords, raw quotes, trackers, ADR-003 classes, passive techstack)
   │
   ▼
Stage 4: dataset_compiler.py ──► state/osint_crawl_dataset.csv + state/osint_crawl_summary.json
```

**Handoff from `scripts/scanner/`:** `run_scan.py` (urlscan + Meta Ad Library) writes scored leads to `state/link.csv` and `docs/agents/SEEDS-live.csv`. Because `seed_harvester.py` already reads `.csv` rows via `HOST_KEYS = ("domain", "url", "host", "hostname", "site")`, `python3 scripts/crawler/run_pipeline.py --input state/link.csv` feeds scanner leads directly into Stage 2–4 passive capture and `state/osint_crawl_dataset.csv` compilation. SearXNG brand discovery (`seed_source="searxng"`) complements `scanner` rather than replacing `urlscan` or `adlibrary`.

---

## 3. SearXNG Setup & Configuration

### 3.1 Deployment (`SEARXNG_URL`)

The pipeline reads `SEARXNG_URL` from `.env` / environment (defaulting to `http://localhost:8888`). You may point `SEARXNG_URL` at either a local container or an existing remote SearXNG instance.

For a local Docker/Podman instance, `json` output **must** be enabled in SearXNG's `settings.yml` (SearXNG disables JSON format by default):

```yaml
# searxng/settings.yml (minimal overrides)
search:
  formats:
    - html
    - json
server:
  limiter: false   # disable internal bot-limiter only for local single-team use
```

```bash
# Example local Docker run (port 8888 avoids conflict with 8080)
docker run -d --name searxng -p 8888:8080 \
  -v "$(pwd)/state/searxng:/etc/searxng:rw" \
  searxng/searxng:latest
```

Verify JSON output before running Stage 1:

```bash
curl -sS "${SEARXNG_URL:-http://localhost:8888}/search?q=example&format=json" | head -c 300
```

### 3.2 Pacing & Noise Filtering

* **Pacing:** Space queries (recommended `1.5–3.0 s` delay + jitter per request) to avoid upstream search-engine CAPTCHAs and `429` blocks.
* **Noise-domain exclusion:** Drop non-target platforms (exact host or subdomain) before emitting `seeds.jsonl`, staying aligned with `scanner.precision.NOISE_HOSTS` (`scripts/scanner/precision.py`)—including Indonesian marketplaces & chat/map shorteners (`shopee.co.id`, `lazada.co.id`, `tokopedia.com`, `bukalapak.com`, `blibli.com`, `wa.me`, `maps.app.goo.gl`, `amazon.com`), social media (`youtube.com`, `youtu.be`, `facebook.com`, `instagram.com`, `tiktok.com`, `x.com`, `twitter.com`, `reddit.com`), wikis/forums (`wikipedia.org`, `kaskus.co.id`, `quora.com`), app stores (`play.google.com`, `apps.apple.com`), and code/doc hosts (`github.com`). Reuse or keep synchronized with `scanner.precision.NOISE_HOSTS`.

---

## 4. Site Pattern Learning from `datasets/judol_sites_unique.txt`

`datasets/judol_sites_unique.txt` contains **48 unique brand names** mined from comment spam (`judol_sites_unique.csv`). Analysis of these 48 brands yields three structural classes and two operational rules:

| Pattern class | Count | Examples in `judol_sites_unique.txt` | Regex / Lexical signature |
|---|---|---|---|
| **1. Numbered brand series** | 38 / 48 | `alexis17`, `mandalika77`, `sgi88`, `weton88`, `pulau777`, `pawpaw4d`, `btv168`, `hauswin138`, `probet855` | `<word><digits>` (`^[a-z]{2,}\d{1,5}$`, `^[a-z]{2,}\d{1,4}[a-z]{1,3}$`). Recurring suffixes: `88`, `777`, `77`, `138`, `168`, `328`, `99`, `4d`, `69`, `17`, `33`, `98`, `855`, `7`. |
| **2. Compound judol roots (no digits)** | 9 / 48 | `pulauwin`, `agustoto`, `dewadora`, `garudahoki`, `ahmadtoto`, `abgwin`, `koislot`, `isototo`, `pokerbola` | `<prefix><root>` or `<root><root>` using recurring roots: `toto`, `win`, `hoki`, `slot`, `bola`, `dora`, `bet`, `gacha`. |
| **3. Digit-embedded brand** | 1 / 48 | `j200m` | `<letter><digits><letter>` (`^[a-z]{1,4}\d{2,4}[a-z]{1,3}$`). |

### 4.1 How Patterns Drive SearXNG Queries (Stage 1)

Because `judol_sites_unique.txt` holds brand names rather than hostnames, Stage 1 expands each `<brand>` using high-signal Indonesian judol query templates:

1. `"<brand>" "link alternatif"`
2. `"<brand>" slot OR togel`
3. `"<brand>" login OR daftar`

Extracted result URLs are normalized via `schema.normalize_domain()` and collapsed via `schema.extract_etld1()` before Stage 2 fetches them.

### 4.2 How Patterns Extend Signal Extraction (Stage 3)

In `signal_extractor.py`:
* `SERIES_PATTERNS` already matches Class 1 (`alexis17`, `pawpaw4d`), and should be extended to cover Class 3 (`j200m`) and Class 2 compound-judol brands (`pulauwin`, `garudahoki`, `koislot`, `pokerbola`) when paired with `JUDOL_KEYWORDS` hits.
* `JUDOL_KEYWORDS` should include `"gacha"` and phrase-anchored high-frequency forms (`"slot hoki"`, `"link hoki"`, `"situs hoki"`, `"slot win"`). Do **not** add bare `"hoki"` (or bare `"win"`) as a standalone decisive `JUDOL_KEYWORDS` hit without corroboration: `scripts/scanner/precision.py` classifies `"hoki"` (alongside `"toto"`, `"bandar"`, `"4d"`, `"rtp"`, `"jackpot"`) in `AMBIGUOUS` because `"hoki"` is an ordinary Indonesian word meaning "lucky". Either phrase-anchor `"hoki"` as above or flag `"hoki"` / `"toto"` / `"4d"` as ambiguous tokens requiring `>= 2` distinct hits or `SERIES_PATTERNS` / brand-series corroboration before treating a page as a judol candidate.

---

## 5. Dataset Compilation & Passive Website Techstack

Stage 4 (`dataset_compiler.py`) compiles `enriched.jsonl` into `state/osint_crawl_dataset.csv` (one row per `eTLD+1`, ranked by `live_candidate` > `parked` > `dead` > `error`, then signal richness) and `state/osint_crawl_summary.json`.

### 5.1 Techstack Columns (Passive-Only, Planned per `ADR-008`)

In addition to `server_header` (already emitted in the 23-column CSV on `main`), `ADR-008` specifies adding **five passive techstack columns** to `schema.CSV_COLUMNS` and `dataset_compiler.COLUMNS`, populated offline in Stage 3 (`signal_extractor.py`) from already-captured headers and `page.html` (inline record headers / `headers.txt` when captured):

| Column | Type | Passive Signal Sources (Headers & Raw HTML only) | Example Values |
|---|---|---|---|
| `tech_webserver` | scalar | `Server` header (non-CDN origin servers) | `nginx`, `apache`, `litespeed`, `openresty`, `caddy` |
| `tech_cdn_waf` | list (`;`) | `Server`, `CF-Ray`, `X-CDN`, `Via`, `X-Sucuri-ID`, `X-Amz-Cf-Id`, HTML `cdn-cgi` | `cloudflare`, `cloudfront`, `sucuri`, `akamai`, `fastly` |
| `tech_language` | list (`;`) | `X-Powered-By`, `Set-Cookie` (`PHPSESSID`, `JSESSIONID`, `ASP.NET_SessionId`, `csrftoken`), HTML extensions/clues | `php`, `nodejs`, `aspnet`, `java`, `python` |
| `tech_framework` | list (`;`) | `X-Powered-By`, `Set-Cookie` (`laravel_session`, `XSRF-TOKEN`), HTML markers (`/_next/static/`, `/_nuxt/`, `ng-version`, `data-reactroot`, `id="__next"`) | `laravel`, `nextjs`, `nuxt`, `react`, `vue`, `angular`, `express` |
| `tech_cms` | list (`;`) | `<meta name="generator">`, `X-Generator`, HTML asset paths (`/wp-content/`, `/wp-includes/`, `/templates/`, `Shopify.theme`) | `wordpress`, `joomla`, `drupal`, `shopify` |

### 5.2 Rules for Techstack Data

* **Empty when absent:** If a header or HTML marker is not present in the passive `GET` response, leave the cell empty (`""`). Never guess or run active probes to fill it.
* **List serialization:** List-typed columns (`tech_cdn_waf`, `tech_language`, `tech_framework`, `tech_cms`) are sorted, deduplicated, and serialized as `;`-delimited strings in CSV, matching `dataset_compiler.LIST_FIELDS`.
* **Cluster correlation use:** Shared `tech_cms` / `tech_framework` / `tech_cdn_waf` values help analysts spot candidate clusters faster during `REC-03` / `INV-01`, but they **do not** replace `ADR-003`'s requirement of **≥2 independent signal classes** (`content_tracker`, `certificate`, `naming_series`, `api_apk`).
