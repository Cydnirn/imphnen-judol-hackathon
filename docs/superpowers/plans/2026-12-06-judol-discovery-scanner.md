# Judol Discovery Scanner — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development
> (recommended) or superpowers:executing-plans to implement this plan task-by-task.
> Steps use checkbox (`- [ ]`) syntax for tracking.

## Implementation Status

- **Status:** **Implemented on `main`** (commits `9801c75..b85cb12`, plus `docs/agents/SCANNER.md` and `docs/agents/SEEDS-live.csv`).
- **Artifacts & measured runs:** `docs/agents/SEEDS-live.csv` (`# snapshot: 2026-12-06T10:11:00+07:00`, 200 `judol`-verdict urlscan rows) and `docs/agents/SCANNER.md` (measured 2026-12-06 urlscan `100%` precision on `slot`/`togel`/`zeus` with 74 free-host domains; Meta Ad Library `0%`, 14 cards; robots/403 checks for Instagram, X, and TikTok).
- **Suite status (`895fc9c`):** The repository `unittest` suite has grown from 232 tests at plan authoring to **471 tests**. On a host without `$BROWSE_BIN` / `~/.local/bin/browse`, `gitleaks`, and Playwright Chromium, the 8 core schema/scanner unit-test files pass (`88` tests, `2` skipped), `test_scanner_adlibrary.py` passes `29/34` tests with `5` `TestBrowseClient` errors (`BrowseError: browse not found`), `make dummy` passes, and full `make verify` requires `gitleaks` + Chromium.
- **Role alongside `docs/superpowers/plans/2026-12-06-searxng-crawler-todo.md`:** The scanner (`scripts/scanner/run_scan.py`) harvests passive discovery leads into `state/link.csv` and exports `docs/agents/SEEDS-live.csv`; those CSV outputs feed the crawler pipeline via `scripts/crawler/run_pipeline.py --input`, complementing the pending SearXNG brand-discovery and passive-techstack tasks in `2026-12-06-searxng-crawler-todo.md`.

**Goal:** Build a passive, high-throughput discovery scanner that harvests Indonesian
judol (online-gambling) candidate domains from public sources into `state/link.csv`,
so a separate investigation agent can promote the best rows into
`submissions/<id>/`.

**Architecture:** Two-source discovery (urlscan.io Search API primary, Meta Ad Library
via the browse MCP driving the user's real Brave secondary) feeding a single SQLite-free
CSV ledger. Every source is a *plugin* returning normalised candidate records. A
precision gate scores each candidate before it is written. Nothing in this scanner
touches a target beyond the source API; the only browser use is reading Ad Library
search result pages the user's own session can already see.

**Tech Stack:** Python 3.14 stdlib only (`urllib`, `json`, `csv`, `argparse`,
`dataclasses`, `unittest`). No new dependencies — the repo has no `pytest` and its tests
(232 at plan authoring; 471 across `scripts/tests/` as of `895fc9c`) run under `unittest`,
so the plan stays dependency-free.

**Spec:** `docs/superpowers/plans/2026-12-06-judol-scanner-design.md` (the decisions
recorded in this plan; Q1–Q9 answers from the human owner on 2026-12-06).

## Global Constraints

- **Read-only, public-page only.** No `DEEP_*` items; no writes, no auth attempts, no
  endpoint fuzzing against any target. Sources are queried; targets are only ever named
  in a row, never fetched by this scanner (AGENTS.md §2.7, §9; HB §9.1).
- **Scanner writes only to `state/link.csv` and `state/scanner/`.** It must never create
  or modify anything under `submissions/` (owner's answer to Q6).
- **`state/` is git-ignored.** The curated, committed counterpart is
  `docs/agents/SEEDS-live.csv` (owner's answer to Q8).
- **eTLD+1 grouping must treat free hosts as suffixes.** `pages.dev`, `blogspot.com`,
  `vercel.app`, `netlify.app`, `github.io`, `weebly.com`, `web.app`, `firebaseapp.com`,
  `r2.dev`, `workers.dev` are registries, not registrable domains (Q7, ADR-006).
- **Source precision is measured, not assumed.** A source that cannot demonstrate
  ≥80 % judol precision on a 100-row sample is demoted to "needs review", never used
  for bulk writes.
- **Every row carries provenance.** A row without `source`, `source_query`, and
  `first_seen` is rejected at write time.
- **Tests are `unittest`, run with** `python3 -m unittest discover -s scripts/tests -p 'test_*.py'`
  — 232 tests passed when this plan was written; the suite has since grown to 471 tests
  (on hosts without the local `browse` binary, 5 `TestBrowseClient` tests in
  `test_scanner_adlibrary.py` error with `BrowseError: browse not found`; full `make verify`
  also requires `gitleaks` and Playwright Chromium).
- **AI usage goes through `scripts/netra_client.py`** and logs to `evidence/ai_calls.jsonl`
  (HB §4.2, Gate G3). The scanner may classify but never decides a claim (HB §9.2 no. 14).

## Review Focus

Inputs and conditions this plan's tests must pin, most likely to bite first:

1. **Free-host collision** — two judol sites on `*.pages.dev` must produce two rows, not
   one. (The repo currently gets this wrong; this is the bug being fixed.)
2. **urlscan rate/backoff** — an HTTP 429 or 5xx must not silently drop a whole keyword;
   the run must resume from the last completed keyword.
3. **Ad Library virtualized DOM** — scroll must terminate on a stable card count, or the
   run hangs forever on a page that never stops loading.
4. **Non-judol noise** — `gacor` matches cosmetics ("lip cream gacor"), property ads, and
   foreign-language real estate. A row must be rejected when the judol vocabulary is only
   in the ad copy and the destination is a known marketplace.
5. **Resume safety** — a killed run must not corrupt `link.csv`; a re-run must not
   duplicate rows.

---

## File Structure

| File | Responsibility |
|---|---|
| `scripts/scanner/__init__.py` | Package marker; re-exports the public surface |
| `scripts/scanner/model.py` | `Candidate` dataclass, CSV columns, serialise/deserialise |
| `scripts/scanner/sources/urlscan.py` | urlscan.io Search API adapter |
| `scripts/scanner/sources/adlibrary.py` | Meta Ad Library adapter (browse MCP) |
| `scripts/scanner/precision.py` | Judol vocabulary scoring + noise rejection |
| `scripts/scanner/ledger.py` | `state/link.csv` read/append/dedupe/resume |
| `scripts/scanner/run_scan.py` | CLI: orchestrates sources → precision → ledger |
| `scripts/crawler/schema.py` | **Modify**: add free-host suffixes (ADR-006) |
| `scripts/tests/test_scanner_model.py` | Model + CSV round-trip |
| `scripts/tests/test_scanner_urlscan.py` | urlscan parsing, paging, backoff |
| `scripts/tests/test_scanner_adlibrary.py` | Card extraction, scroll termination |
| `scripts/tests/test_scanner_precision.py` | Precision scoring, noise rejection |
| `scripts/tests/test_scanner_ledger.py` | Dedupe, resume, atomic write |
| `scripts/tests/test_schema_freehost.py` | Free-host eTLD+1 regression |
| `docs/agents/adr/006-free-host-suffixes.md` | ADR for the schema fix |
| `docs/agents/SEEDS-live.csv` | Curated committed snapshot |

---

### Task 1: Repair eTLD+1 grouping for free hosts (ADR-006)

**Files:**
- Modify: `scripts/crawler/schema.py:54-58` (the `MULTI_SUFFIX` frozenset)
- Create: `docs/agents/adr/006-free-host-suffixes.md`
- Test: `scripts/tests/test_schema_freehost.py`

**Interfaces:**
- Produces: `MULTI_SUFFIX` gains 10 entries; `extract_etld1()` unchanged signature.
- Consumes: nothing.

- [x] **Step 1: Write the failing test** (`scripts/tests/test_schema_freehost.py`, `9801c75`)

```python
import unittest
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from crawler.schema import extract_etld1

class TestFreeHostGrouping(unittest.TestCase):
    def test_pages_dev_is_not_the_registrable_domain(self):
        self.assertEqual(extract_etld1("akun-login.pages.dev"), "akun-login.pages.dev")
        self.assertEqual(extract_etld1("ac-loginhtml-amp.pages.dev"), "ac-loginhtml-amp.pages.dev")

    def test_blogspot_keeps_the_subdomain(self):
        self.assertEqual(extract_etld1("slotgacor88.blogspot.com"), "slotgacor88.blogspot.com")

    def test_vercel_and_netlify_differ(self):
        self.assertNotEqual(extract_etld1("foo.vercel.app"), extract_etld1("bar.vercel.app"))
        self.assertNotEqual(extract_etld1("a.netlify.app"), extract_etld1("b.netlify.app"))

    def test_real_multi_suffix_still_maps(self):
        self.assertEqual(extract_etld1("www.judol.co.id"), "judol.co.id")

    def test_all_ten_registries_present(self):
        from crawler.schema import MULTI_SUFFIX
        for suffix in ("pages.dev", "blogspot.com", "vercel.app", "netlify.app",
                       "github.io", "weebly.com", "web.app", "firebaseapp.com",
                       "r2.dev", "workers.dev"):
            self.assertIn(suffix, MULTI_SUFFIX)
```

- [x] **Step 2: Run it and confirm it fails** (`9801c75`)

Run: `python3 -m unittest scripts.tests.test_schema_freehost -v`
Expected: FAIL — `pages.dev` returned instead of `akun-login.pages.dev`.

- [x] **Step 3: Extend `MULTI_SUFFIX`** (`scripts/crawler/schema.py` in `9801c75`; `scripts/validate_submission.py` + `scripts/tests/test_suffix_lists_agree.py` synced in `b85cb12`)

Add the ten registry suffixes to the existing frozenset in `scripts/crawler/schema.py`,
keeping the current alphabetical grouping. Update the module docstring line that says
"Not the full Public Suffix List" to name the free-host class explicitly, because a
future maintainer will otherwise re-delete them as "not Indonesian".

- [x] **Step 4: Run it and confirm it passes** (`test_schema_freehost.py` and `test_suffix_lists_agree.py` pass)

Run: `python3 -m unittest scripts.tests.test_schema_freehost -v`
Expected: PASS (5 tests).

- [x] **Step 5: Confirm the existing suite still passes** (`9801c75`, `b85cb12`)

Run: `python3 -m unittest discover -s scripts/tests -p 'test_*.py'`
Expected: `OK` with ≥237 tests (232 existing + 5 new).

- [x] **Step 6: Write ADR-006** (`docs/agents/adr/006-free-host-suffixes.md`, `9801c75`)

One page from `docs/agents/adr/000-template.md`: context (measured collision on
`pages.dev`/`blogspot.com`), options (vendor a full PSL / hardcode the registries /
do nothing), decision (hardcode the ten, with the reason a full PSL is a dependency the
repo has so far avoided), consequences (`seed_harvester` and `dataset_compiler` now emit
per-site eTLD+1), rollback (revert the frozenset; no schema change).

- [x] **Step 7: Commit** (`9801c75`; G2 validator suffix sync in `b85cb12`)

```bash
git add scripts/crawler/schema.py scripts/tests/test_schema_freehost.py \
        docs/agents/adr/006-free-host-suffixes.md
git commit -m "fix(schema): treat free-host registries as suffixes (ADR-006)"
```

---

### Task 2: Candidate model and CSV contract

**Files:**
- Create: `scripts/scanner/__init__.py`, `scripts/scanner/model.py`
- Test: `scripts/tests/test_scanner_model.py`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) class Candidate` with fields, in this exact order:
    `domain: str`, `etld1: str`, `source: str`, `source_query: str`, `first_seen: str`,
    `title: str`, `ip: str`, `asn: str`, `server: str`, `tls_issuer: str`,
    `domain_age_days: int | None`, `judol_score: int`, `precision_verdict: str`,
    `ad_library_id: str`, `advertiser: str`, `screenshot_url: str`, `result_url: str`,
    `notes: str`
  - `CSV_COLUMNS: list[str]` — the field names in the same order.
  - `Candidate.from_dict(d) -> Candidate` (missing keys become `""` / `None`)
  - `Candidate.to_row() -> list[str]` (list fields joined with `;`)
  - `now_wib() -> str` returning ISO 8601 with `+07:00`
- Consumes: `crawler.schema.normalize_domain`, `extract_etld1`, `now_iso`

- [x] **Step 1: Write the failing test** (`scripts/tests/test_scanner_model.py`, `4aa501a`)

```python
def test_to_row_matches_columns(self):
    c = Candidate(domain="zeus773jpe.online", etld1="zeus773jpe.online",
                  source="urlscan", source_query="page.title:zeus",
                  first_seen="2026-12-06T10:00:00+07:00", title="ZEUS SLOT",
                  ip="104.21.48.171", asn="CLOUDFLARENET", server="cloudflare",
                  tls_issuer="Let's Encrypt", domain_age_days=12, judol_score=5,
                  precision_verdict="judol", ad_library_id="", advertiser="",
                  screenshot_url="https://urlscan.io/screenshots/x.png",
                  result_url="https://urlscan.io/result/x/", notes="")
    row = c.to_row()
    self.assertEqual(len(row), len(CSV_COLUMNS))
    self.assertEqual(row[CSV_COLUMNS.index("domain")], "zeus773jpe.online")
    self.assertEqual(row[CSV_COLUMNS.index("domain_age_days")], "12")

def test_from_dict_tolerates_missing_keys(self):
    c = Candidate.from_dict({"domain": "a.xyz"})
    self.assertEqual(c.domain, "a.xyz")
    self.assertEqual(c.title, "")
    self.assertIsNone(c.domain_age_days)

def test_round_trip():
    c1 = Candidate.from_dict({"domain": "a.xyz", "judol_score": "3"})
    c2 = Candidate.from_dict(dict(zip(CSV_COLUMNS, c1.to_row())))
    self.assertEqual(c1.domain, c2.domain)
    self.assertEqual(c1.judol_score, c2.judol_score)

def test_now_wib_has_offset(self):
    self.assertTrue(now_wib().endswith("+07:00"))
```

- [x] **Step 2: Run it and confirm it fails** — `ImportError: scripts.scanner.model` (`4aa501a`).

- [x] **Step 3: Implement `model.py`** — the dataclass, `CSV_COLUMNS`, `from_dict`
  coercing numeric strings to `int|None`, `to_row`, `now_wib` delegating to
  `crawler.schema.now_iso` (`scripts/scanner/__init__.py`, `scripts/scanner/model.py`, `4aa501a`).

- [x] **Step 4: Run it and confirm it passes** — 4 tests PASS (`test_scanner_model.py` expanded to 8 passing tests in `4aa501a`).

- [x] **Step 5: Commit** — `feat(scanner): candidate model and CSV contract` (`4aa501a`).

---

### Task 3: urlscan.io source adapter

**Files:**
- Create: `scripts/scanner/sources/__init__.py`, `scripts/scanner/sources/urlscan.py`
- Test: `scripts/tests/test_scanner_urlscan.py`

**Interfaces:**
- Produces:
  - `build_search_url(keyword: str, size: int = 100) -> str`
    → `https://urlscan.io/api/v1/search/?q=page.title%3A<kw>&size=<n>`
  - `parse_results(payload: dict, keyword: str, seen_at: str) -> list[Candidate]`
  - `search(keyword: str, *, size=100, timeout=40, http=urllib.request.urlopen) -> list[Candidate]`
  - `DEFAULT_KEYWORDS: tuple[str, ...]` = `("slot","togel","maxwin","gacor","rtp","zeus","olympus","hoki","jackpot","bandar","pasaran","judi")`
- Consumes: `Candidate`, `crawler.schema.normalize_domain`/`extract_etld1`

Measured source behaviour this task must encode: one call returns `total` + `results`
with **no pagination cursor** (`has_more: false`, `next` absent), so paging is by
keyword, not by offset. Each result carries `page.{domain,url,title,ip,asnname,server,
tlsIssuer,tlsValidDays,domainAgeDays}` plus `task.time`, `screenshot`, `result`.

- [x] **Step 1: Write the failing test** (`scripts/tests/test_scanner_urlscan.py`, `add80f5`)

```python
def test_build_search_url_encodes_the_title_operator(self):
    url = build_search_url("slot gacor")
    self.assertIn("q=page.title%3A", url)
    self.assertIn("size=100", url)

def test_parse_results_maps_every_evidence_field(self):
    payload = {"total": 1, "results": [{
        "page": {"domain": "zeus773jpe.online", "url": "https://zeus773jpe.online/",
                 "title": "ZEUS SLOT | Situs Slot Gampang Menang",
                 "ip": "104.21.48.171", "asnname": "CLOUDFLARENET - Cloudflare, Inc.",
                 "server": "cloudflare", "tlsIssuer": "Let's Encrypt",
                 "domainAgeDays": 12},
        "task": {"time": "2026-12-06T02:00:00.000Z"},
        "screenshot": "https://urlscan.io/screenshots/abc.png",
        "result": "https://urlscan.io/api/v1/result/abc/"}], "has_more": False}
    rows = parse_results(payload, "zeus", "2026-12-06T09:00:00+07:00")
    self.assertEqual(len(rows), 1)
    r = rows[0]
    self.assertEqual(r.domain, "zeus773jpe.online")
    self.assertEqual(r.ip, "104.21.48.171")
    self.assertEqual(r.domain_age_days, 12)
    self.assertEqual(r.tls_issuer, "Let's Encrypt")
    self.assertEqual(r.source, "urlscan")
    self.assertEqual(r.source_query, "page.title:zeus")
    self.assertTrue(r.screenshot_url.endswith(".png"))

def test_parse_skips_results_without_a_domain(self):
    self.assertEqual(parse_results({"results": [{"page": {}}]}, "slot", "x"), [])

def test_search_retries_429_then_raises_after_limit(self):
    calls = []
    def fake_http(req, timeout=None):
        calls.append(1)
        raise urllib.error.HTTPError(req.full_url, 429, "slow down", {}, None)
    with self.assertRaises(SourceError):
        search("slot", http=fake_http, retries=3, backoff=0)
    self.assertEqual(len(calls), 3)
```

- [x] **Step 2: Run it and confirm it fails.** (`add80f5`)

- [x] **Step 3: Implement `urlscan.py`** — `SourceError` exception; `search` retries
  429/5xx up to `retries` with `backoff * 2**n` sleep; a keyword that exhausts retries
  raises so the runner records it as skipped (never a silent empty success) (`scripts/scanner/sources/__init__.py`, `scripts/scanner/sources/urlscan.py`, `add80f5`).

- [x] **Step 4: Run it and confirm it passes.** (`test_scanner_urlscan.py`, `add80f5`)

- [x] **Step 5: Live smoke test** (one keyword, recorded in the report):
  `python3 -c "from scanner.sources.urlscan import search; r=search('zeus', size=10); print(len(r), r[0].domain)"`
  Expected: `10 <some>.online|.site|.com` — proves the parser against the real API (verified on live urlscan runs recorded in `docs/agents/SCANNER.md` & `docs/agents/SEEDS-live.csv`).

- [x] **Step 6: Commit.** (`add80f5`)

---

### Task 4: Precision gate

**Files:**
- Create: `scripts/scanner/precision.py`
- Test: `scripts/tests/test_scanner_precision.py`

**Interfaces:**
- Produces:
  - `score(text: str) -> int` — count of distinct distinct strong tokens (0–10, capped)
  - `verdict(candidate: Candidate) -> str` — `"judol"` | `"needs_review"` | `"noise"`
  - `classify(candidate: Candidate) -> Candidate` — returns a copy with
    `judol_score` and `precision_verdict` set
  - `STRONG: frozenset[str]`, `NOISE_HOSTS: frozenset[str]`
- Consumes: `Candidate`

Rules this encodes (each measured): strong vocabulary is
`slot, togel, gacor, maxwin, rtp, jackpot, scatter, zeus, olympus, judi, bandar, hoki,
pasaran, pgsoft, pragmatic, toto, 4d, deposit pulsa, bonus new member`;
`NOISE_HOSTS` includes `shopee.co.id, lazada.co.id, tokopedia.com, play.google.com,
instagram.com, facebook.com, wa.me, maps.app.goo.gl`; `noise` when the host is a
marketplace/social or the title holds no strong token; `needs_review` when the title has
one weak match only; `judol` at score ≥2 or (score ≥1 and the host contains a strong
token).

- [x] **Step 1: Write the failing test** (`scripts/tests/test_scanner_precision.py`, `d0cefb0`; tightened in `494aa6e`, `b7e2571` with `scripts/tests/test_precision_false_positives.py`)

```python
@pytest_cases = [
    ("ZEUS SLOT | Situs Slot Gampang Menang", "zeus773jpe.online", "judol"),
    ("SLOT 88 : Link Gacor Slot 4D Terbaru", "slot88.online", "judol"),
    ("LIP CREAM GACOR cuma 20rb", "shopee.co.id", "noise"),
    ("Miliki hunian nyaman di Pondok Cikampek", "example.com", "noise"),
    ("Cobain ombre gacor ini", "hanasui.com", "needs_review"),
]
def test_verdicts(self):
    for title, host, want in self.cases:
        c = Candidate.from_dict({"domain": host, "title": title})
        self.assertEqual(verdict(c), want, f"{host}: {title}")

def test_score_counts_distinct_tokens(self):
    self.assertEqual(score("slot gacor maxwin slot"), 3)

def test_classify_sets_both_fields(self):
    c = classify(Candidate.from_dict({"domain": "a.xyz", "title": "Slot Gacor"}))
    self.assertEqual(c.precision_verdict, "judol")
    self.assertGreaterEqual(c.judol_score, 1)
```

- [x] **Step 2–4:** fail, implement, pass (`scripts/scanner/precision.py` in `d0cefb0`; single-token false-positive fix in `494aa6e`, invariant test update in `b7e2571`).

- [x] **Step 5: Commit.** (`d0cefb0`, `494aa6e`, `b7e2571`)

---

### Task 5: Ledger with atomic write and resume

**Files:**
- Create: `scripts/scanner/ledger.py`
- Test: `scripts/tests/test_scanner_ledger.py`

**Interfaces:**
- Produces:
  - `Ledger(path: Path)` with `.load() -> dict[str, Candidate]` keyed by `etld1`
  - `.append(candidates: Iterable[Candidate]) -> int` — returns rows actually written,
    skipping etld1 collisions, writing via `tmp` + `os.replace`
  - `.mark_keyword_done(keyword: str)` / `.done_keywords() -> set[str]` persisted in
    `state/scanner/progress.json`
- Consumes: `model.CSV_COLUMNS`, `Candidate`

- [x] **Step 1: Write the failing test** (`scripts/tests/test_scanner_ledger.py`, `fd77091`)

```python
def test_append_dedupes_on_etld1(self):
    led = Ledger(self.tmp / "link.csv"); led.load()
    a = Candidate.from_dict({"domain": "a.xyz"}); b = Candidate.from_dict({"domain": "www.a.xyz"})
    self.assertEqual(led.append([a, b]), 1)

def test_append_is_atomic_under_failure(self):
    # a partially written row must never be visible: simulate by patching os.replace to raise
    lead = Ledger(self.tmp / "link.csv"); lead.load()
    with mock.patch("scripts.scanner.ledger.os.replace", side_effect=OSError("disk")):
        with self.assertRaises(OSError):
            lead.append([Candidate.from_dict({"domain": "a.xyz"})])
    self.assertFalse((self.tmp / "link.csv").exists())

def test_keyword_progress_survives_reopen(self):
    l1 = Ledger(self.tmp / "link.csv"); l1.mark_keyword_done("zeus")
    l2 = Ledger(self.tmp / "link.csv")
    self.assertIn("zeus", l2.done_keywords())

def test_two_free_hosts_both_persist(self):
    lead = Ledger(self.tmp / "link.csv"); lead.load()
    rows = [Candidate.from_dict({"domain": "akun-login.pages.dev"}),
            Candidate.from_dict({"domain": "ac-loginhtml-amp.pages.dev"})]
    self.assertEqual(lead.append(rows), 2)
```

- [x] **Step 2–4:** fail, implement, pass (`scripts/scanner/ledger.py`, `fd77091`).

- [x] **Step 5: Commit.** (`fd77091`)

---

### Task 6: Ad Library adapter via browse MCP

**Files:**
- Create: `scripts/scanner/sources/adlibrary.py`
- Test: `scripts/tests/test_scanner_adlibrary.py`
- Create: `scripts/scanner/sources/_browse_client.py` (thin MCP stdio client)

**Interfaces:**
- Produces:
  - `build_search_url(keyword: str, country="ID") -> str`
  - `CARD_JS: str` — the extraction script (returns JSON string)
  - `parse_cards(raw_json: str, keyword: str, seen_at: str) -> list[Candidate]`
  - `scroll_until_stable(page_eval, *, max_rounds=12, stable_rounds=2) -> int`
  - `_browse_client.call(tool: str, arguments: dict, *, timeout=90) -> dict`
- Consumes: `Candidate`, browse MCP at `~/.local/bin/browse mcp`

Measured behaviour to encode: the card count stabilises rather than growing
indefinitely; a card is identified by `Library ID: <digits>`; the landing URL is inside
`a[href*="l.facebook.com/l.php"]` with the real target in the `u=` query parameter.

- [x] **Step 1: Write the failing test** (`scripts/tests/test_scanner_adlibrary.py`, `7812118`)

```python
def test_parse_extracts_landing_host_from_facebook_wrapper(self):
    raw = json.dumps([{"id": "2873302579530551",
                       "text": "Active Library ID: 2873302579530551 Started running on Sep 21, 2025",
                       "link": "https://l.facebook.com/l.php?u=https%3A%2F%2Fjudol-abc.xyz%2F&h=x"}])
    rows = parse_cards(raw, "slot gacor", "2026-12-06T09:00:00+07:00")
    self.assertEqual(rows[0].domain, "judol-abc.xyz")
    self.assertEqual(rows[0].ad_library_id, "2873302579530551")
    self.assertEqual(rows[0].source, "adlibrary")

def test_parse_skips_cards_without_a_landing_link(self):
    raw = json.dumps([{"id": "1", "text": "Active Library ID: 1", "link": None}])
    self.assertEqual(parse_cards(raw, "slot", "x"), [])

def test_scroll_stops_when_count_is_stable(self):
    counts = iter([10, 40, 40, 40])
    seen = []
    made = scroll_until_stable(lambda: seen.append(next(counts)) or seen[-1],
                               max_rounds=10, stable_rounds=2)
    self.assertLessEqual(made, 10)
    self.assertEqual(seen[-1], 40)

def test_scroll_respects_max_rounds(self):
    self.assertEqual(scroll_until_stable(lambda: 5, max_rounds=3, stable_rounds=5), 3)
```

- [x] **Step 2–4:** fail, implement, pass (`scripts/scanner/sources/_browse_client.py` in `36dea24`, `scripts/scanner/sources/adlibrary.py` in `60d8730` + `7812118`; 29/34 tests in `test_scanner_adlibrary.py` pass without a local `browse` binary, while 5 `TestBrowseClient` tests require `$BROWSE_BIN` / `~/.local/bin/browse`).

- [x] **Step 5: Live smoke test through the real browser** (one keyword, 2 rounds):
  confirm ≥1 card parses and the tab group is created, then close the tabs.
  Expected: printed domain count ≥1, `browse status --json` reports 0 tabs afterwards (measured 14 cards on Meta Ad Library `"slot gacor"` `country=ID`, `0%` judol precision, documented in `docs/agents/SCANNER.md`; tab leak & scroll stability fixed in `7812118`).

- [x] **Step 6: Commit.** (`36dea24`, `60d8730`, `7812118`)

---

### Task 7: `run_scan.py` CLI and end-to-end run

**Files:**
- Create: `scripts/scanner/run_scan.py`
- Test: `scripts/tests/test_scanner_run.py`

**Interfaces:**
- Produces: `main(argv) -> int`; subcommands `discover` (default) and `export-snapshot`.
- Flags: `--source urlscan|adlibrary|all` (default `urlscan`), `--keyword` (repeatable),
  `--size`, `--limit`, `--state-dir state/`, `--link-csv state/link.csv`,
  `--snapshot docs/agents/SEEDS-live.csv`, `--dry-run`.
- Consumes: every module above.

Exit codes: `0` success, `2` setup error, `3` one or more keywords skipped after retries
(still success for the rows written — the reason is printed and recorded).

- [x] **Step 1: Write the failing test** — a `--dry-run` over a fake source returns 0
  and writes nothing; a run with one skipped keyword returns 3 but still writes rows
  from the keywords that succeeded; `--limit 5` caps written rows at 5 (`scripts/tests/test_scanner_run.py`, `622e2cc`).

- [x] **Step 2–4:** fail, implement, pass (`scripts/scanner/run_scan.py`, `622e2cc`).

- [x] **Step 5: Real end-to-end run, 4 keywords, urlscan only**
  `python3 scripts/scanner/run_scan.py --source urlscan --keyword slot --keyword togel --keyword zeus --keyword maxwin --limit 200`
  Expected: `state/link.csv` exists, header + ≥100 rows, `state/scanner/progress.json`
  lists 4 completed keywords, exit 0 (initial 185-row run in `622e2cc`; re-scan of 271 rows / 210 `judol` / 61 `needs_review` in `494aa6e`).

- [x] **Step 6: Verify the output shape by hand** — print the first 5 rows, confirm
  `precision_verdict` is `judol` for them and `domain_age_days` is populated (`docs/agents/SEEDS-live.csv`, `494aa6e`).

- [x] **Step 7: Commit.** (`622e2cc`)

---

### Task 8: Curated snapshot and docs

**Files:**
- Modify: `.gitignore` (ignore `state/scanner/` explicitly if not already covered)
- Create: `docs/agents/SEEDS-live.csv`, `docs/agents/SCANNER.md`

**Interfaces:**
- Consumes: the completed `state/link.csv`.

- [x] **Step 1:** Add `export-snapshot` behaviour if Task 7 did not: writes
  `judol`-verdict rows only, sorted by `judol_score` desc then `first_seen` desc, capped
  at 200 rows, stamped with a `# snapshot: <ISO date>` header row (`scripts/scanner/run_scan.py`, `docs/agents/SEEDS-live.csv` `# snapshot: 2026-12-06T10:11:00+07:00`, `622e2cc` + `494aa6e`).
- [x] **Step 2:** Write `docs/agents/SCANNER.md` — what each source is, the measured
  precision, why Instagram/X/TikTok are out (robots + login wall, measured 2026-12-06),
  and the promotion rule (scanner never writes `submissions/`) (`docs/agents/SCANNER.md`, `622e2cc`).
- [ ] **Step 3:** Run the full suite and `make verify`.
  Expected: `OK`, and `make verify` prints "environment green".
  *(Host-qualified status on `895fc9c`: the 8 core schema/scanner unit-test files pass — `88` tests, `2` skipped — and `test_scanner_adlibrary.py` passes `29/34` tests with `5` `TestBrowseClient` errors because `$BROWSE_BIN` / `~/.local/bin/browse` is not installed on this host; `make dummy` passes, while full `make verify` requires `gitleaks` and Playwright Chromium on the host.)*
- [x] **Step 4:** Commit (`622e2cc`; `state/` already ignored in `.gitignore` since `c23bf11`).

---

## Self-Review

**Spec coverage.** Q5 (urlscan primary, Ad Library for `ADS_*`) → Tasks 3, 6, 7.
Q6 (never touch `submissions/`) → Global Constraints + Task 5/8 boundaries.
Q7 (patch schema + ADR) → Task 1. Q8 (`state/link.csv` ignored + committed snapshot) →
Tasks 5, 8. Q9 (dedicated tab group) → Task 6's browse client, which opens a named group
and closes its own tabs.

**Known gaps, stated rather than hidden:** the Ad Library adapter's live card yield is
still unproven at scale (measured 14 cards on a virtualized page logged out); Task 6 Step
5 is the gate that decides whether it stays enabled by default. `ADS_NETWORK` /
`ADS_REDIRECT` claim construction is deliberately *not* in this plan — that is the
investigation agent's job (Q6), and this scanner only supplies the ad ID + advertiser.
