# Workload — what the team runs, and in what order

> This is the task board. IDs are stable; do not renumber. A task is worked only
> when its `Status` is `ready` and every task in `Depends` is `done`.
> The rules live in `docs/handbook-hackathon-303.md` (v1.0, 3 Dec 2026); the shapes
> live in `CONTRACTS.md`. When this table and the handbook disagree, the handbook
> wins and this table is corrected in the same change.

## How this board was derived

1. **The submission pipeline was read backwards from the handbook.** §5 says one
   submission is a seed domain + `claims.json` + one dossier PDF; §6 says what
   scores; Lampiran A lists the 40 `item_code`s. Those three sections define the
   deliverable, so the board is organised by the pipeline that produces one, not by
   software layers.
2. **Lampiran A was walked group by group.** A.1 (basic evidence) and A.2 (cluster)
   become `REC`/`INV` work; A.3 (deeper access) and A.4 (money and legal) become
   `INV`; A.5 (verified action, milestone) becomes `ACT`. No `item_code` is left
   without a task that can produce it.
3. **Lampiran C and Lampiran D became gates, not prose.** The 12-item pre-submit
   checklist and the 10-section dossier layout are acceptance criteria — they appear
   as `DOS` tasks and as Gates G0–G7 in `AGENTS.md` §7.
4. **Cap and quota rules became `PLT` work.** The 30 RPM budget, the 5-minute
   cooldown, 5 updates per submission, 60 full-point submissions, 4 full-value
   clusters and the 2×24 h audit duty are all things a script or a ledger must
   enforce; an agent enforcing them from memory gets one wrong at 03:00.
5. **Every phase must produce something the committee scores.** P1 produces seeds,
   P2 produces A.2–A.4 claims, P3 produces A.5 (the only route to point 5), P4
   produces an admissible dossier and P5 protects what was already earned. A phase
   with no scored artefact would not be on this board.
6. **Audit obligations are tasks.** §7.2 (reply within 2×24 h) and §7.3 (Top-20
   package within 3×24 h) are conditions of prize disbursement and certificate
   issue, so `AUD-*` exists before the window closes rather than after.

## Status legend

`ready` · `in_progress` · `blocked` · `done` · `cancelled`

Statuses were set on 2026-12-04, before the submit window. `PLT-*` rows are `done`
with the command and result that closed them in Notes. Other rows are `ready` only
when their tooling exists and their dependencies are satisfied; otherwise `blocked`
with the missing thing named. **`ready` never implies a gate has passed** — no real
target has been investigated yet, so no real submission has been gated.
`Owner` names the responsible role, not an active claim; an active claim is
`in_progress` with the worker named in Notes.

Sizes: **S** ≤ 1 hour · **M** 1–3 hours · **L** 3–8 hours · **XL** must be split
before it is claimed. The whole window is 24 hours and the cooldown is 5 minutes, so
**nothing larger than L belongs on this board** — an XL task is a planning defect,
not a busy agent.

## Decisions (ADR) — accepted unless marked open

Five decisions are settled and listed so no agent re-opens them. Each cites the
handbook clause that settles it, and each has a one-page record under
`docs/agents/adr/` with the options considered, the consequences and a rollback note.
Read the record before arguing with the row: the record is where the cost is written
down.

| ADR | Decision | Status | Unblocks |
|---|---|---|---|
| [ADR-001](adr/001-evidence-tree-and-page-map.md) | One immutable evidence tree per submission, `submissions/<id>/evidence/`, every artefact sha256-hashed in `manifest.json`; the dossier emits **one Lampiran D section per page** so `evidence_page` is a physical page number by construction (HB §8 no. 8, §6.3, Lampiran D) | **accepted** | PLT-03, PLT-05, DOS-01, AUD-01 |
| [ADR-002](adr/002-netra-single-client.md) | All model calls go through `scripts/netra_client.py`: 30 RPM rolling window enforced client-side, 429 retried with backoff, one JSONL row per call, key never logged (HB §4.1, §4.2) | **accepted** | PLT-02, REC-01, INV-01 |
| [ADR-003](adr/003-cluster-identity-etld1.md) | A cluster is a set of **eTLD+1** registrable domains; members are deduped by eTLD+1 before any size claim; a cluster needs ≥2 independent signal classes, and NS pair / shared IP / ASN are **weak** and never the sole basis (HB §6.3 no. 4, §8 no. 4, §13.6) | **accepted** | REC-03, INV-01, G2 |
| [ADR-004](adr/004-deterministic-gates.md) | Gates are scripts with exit codes and printed reasons; a gate that cannot run is `blocked`, never `PASS`; ambiguous cases are WARN with the decision named, never silent passes | **accepted** | PLT-04, PLT-05, DOS-02 |
| [ADR-005](adr/005-quota-ledger.md) | `state/quota.json` is the only authority on cooldown, update counts, full-point slots and cluster multipliers; a submission the ledger refuses is not sent (HB §5.3, §6.1) | **accepted** | DOS-03, AUD-01 |
| [ADR-006](adr/006-free-host-suffixes.md) | Treat free-host registries (`pages.dev`, `blogspot.com`, `vercel.app`, `netlify.app`, `github.io`, etc.) as suffixes in eTLD+1 grouping | **accepted** | REC-02, G2 |
| [ADR-007](adr/007-semi-auto-submission.md) | Gated semi-auto submission pipeline (`scripts/auto_submit.py` + pure-stdlib CDP driver in `scripts/submit/`) with live `2026-12-06..07` ledger window, mandatory WARN sign-off, escalation guard, and out-of-repo browser profile for G6 hygiene | **accepted** | DOS-03, G7 |
| [ADR-008](adr/008-searxng-brand-crawler-and-techstack.md) | SearXNG (`SEARXNG_URL`, default `http://localhost:8888`) resolves brand names from `datasets/judol_sites_unique.txt` into Stage-1 seeds only; Stage 3–4 extract 5 passive techstack columns offline from captured headers/HTML (`HB §9.1 no. 2`, `HB §9.2 no. 10`) | **proposed** | REC-01, REC-02 |

An ADR is one page: context, options, decision, consequences, rollback. It lives at
`docs/agents/adr/NNN-title.md`, starts from `adr/000-template.md`, is written by the
orchestrator and accepted by the human owner. **Open** decisions block the tasks that
depend on them; none is open on this board. A decision touching privacy handling,
external reporting, or non-public probing is never taken by an agent (`AGENTS.md` §9).

## Phase P0 — Setup, environment and Netra AI wiring

Nothing in P1 starts until P0's exit criterion is met. P0 closes **before** the
window opens, because 00:00 WIB on 5 December is not the moment to discover that the
PDF renderer emitted an image-only page.

Exit criterion: `run_gates.py` exits 0 on a regression fixture, `gitleaks detect` is
clean, the dummy dossier pair's *known* defects are detected rather than waved
through, and a Netra smoke call returns text.

Status 2026-12-04: the first three are met and recorded in
[`REPORT-2026-12-04-gates.md`](REPORT-2026-12-04-gates.md). The **fourth is not**:
no live completion has been made, because the key is issued at window open
(2026-12-05 00:00 WIB) and is not in `.env` yet. `GET /v1/models` was confirmed live
and returns `deepseek/deepseek-v4.1-flash:uncensored`, which proves the endpoint and
the model id exist — not that the authorised call path works. P0 is therefore
**closed for the tooling it can prove, open on one line**: the first successful
`netra_client.py ask` closes it, and its tag and timestamp belong in this paragraph
when it runs. Until then a submission cannot pass G3 with a real usage trace, so no
submission ships on tooling alone.

| ID | Task | Refs | Owner | Depends | Size | Done when | Status | Notes |
|---|---|---|---|---|---|---|---|---|
| PLT-01 | Environment and secrets hygiene: `.env.example` with **empty** `NETRA_API_KEY`/`TEAM_NAME`/`TEAM_CONTACT_EMAIL`, ignore rules for `.env`/`state/`/raw evidence, gitleaks clean | HB §4.3 no. 1, §9.2 no. 9; G6 | Orch | — | S | `git ls-files` shows no `.env`; `gitleaks detect --no-git` exit 0; every key documented with an empty value | done | Closed 2026-12-04. `git ls-files` → no `.env` (repo has no commits yet, so nothing is tracked); `gitleaks detect --no-git --redact` → "no leaks found". The real key lives only in ignored `.env`. A leaked key is a team-level `[DQ]`, not a key-level inconvenience. |
| PLT-02 | Netra 30 RPM client: rolling-window ceiling, 429/5xx backoff, per-call JSONL usage log that never contains key material | HB §4.1, §4.2, §13.3; ADR-002 | Orch | PLT-01 | M | throttle proven by timing; a 429 is retried not dropped; `usage log` prints counts by tag and only a key hash | done | Closed 2026-12-04. 30 calls in-window → sleeps 60.0 s; 29 in-window → no sleep; window expired (61 s) → no sleep. Mocked 429 → retried once and returned text. Log holds an 8-hex SHA-256 prefix only; grepping the fake key out of the log returns nothing. `GET /v1/models` confirms `deepseek/deepseek-v4.1-flash:uncensored` (1,048,576 ctx, 131,072 max output). |
| PLT-03 | OSINT and screenshot pipeline: headers, DNS (A/AAAA/CNAME/NS/MX/TXT), WHOIS, raw body, screenshot with URL+timestamp burned into a caption strip **below** the viewport, sha256 manifest, cross-submission reuse check | HB §8 no. 1–2, §9.1 no. 3, Lampiran C #9 | Orch | PLT-01 | M | one command yields five artefacts + manifest; the caption is legible; `--check-reuse` fails on a duplicated artefact | done | Closed 2026-12-04 against `example.com`. Caption read back by an image pass: `https://example.com/ | 2026-12-04T20:49:47+0700 | body sha256 25ddf2c8…`. The strip is appended **under** the render, never into the page — burning a timestamp into the page is DOM editing (§9.1 no. 1). WHOIS timed out at 40 s and was raised to 90 s. |
| PLT-04 | `claims.json` + PDF gate validator: schema, normalisation, 24 h window, page range, page→section mapping, ACT milestone maths, point-5 and JURI gates, eTLD+1 dedup, size/text-layer/PII checks | HB §5.1–5.2, §6.1, Lampiran C; ADR-004 | Orch | PLT-01 | M | the 40-code catalogue is cross-checked against `CONTRACTS.md`; the sample reproduces 32→20; a page-reference error is a FAIL | done | Closed 2026-12-04. 40/40 codes agree with `CONTRACTS.md` (23 AUTO / 14 SEMI / 3 JURI). **Against the dummy pair it correctly FAILs** `ACT_TICKET→p9` on an 8-page PDF and the p7 ad-section mapping, and WARNs the privacy conflict — the dummy is a format example with a real off-by-one, not a passing fixture. Against the clean fixture `submissions/_SAMPLE` (replayed with `--now 2026-12-05T15:02:00+07:00`): 19 pass / 1 warn / 0 fail, the warn being the 32→20 score line. |
| PLT-05 | Dossier builder (one Lampiran D section per page, `Halaman N / M`, page-map JSON, hard fail on page-count drift) plus the one-command gate runner | Lampiran D, Lampiran C #11; ADR-001, ADR-004 | Orch | PLT-03, PLT-04 | M | page N holds section N by construction; an overflowing section fails the build instead of shifting references; `run_gates.py` prints G0–G7 | done | Closed 2026-12-04. 12 sections → 12 pages. A deliberately long section produced 22 pages for 12 blocks and the build **failed**, as intended; `<!--pagebreak-->` splits a long block without breaking the count. `min-height` rather than a fixed-height page is what makes overflow visible instead of clipped — clipping would hide evidence and keep the count clean, the worst possible combination. |

### PLT-03 capture plan

- **Files:** `scripts/capture_evidence.py`; output under `submissions/<ID>/evidence/`.
- **Test:** `--check-reuse` across two directories, caption legibility, manifest re-hash after the run.
- **Risk:** a site may serve different content to headless Chrome than to the committee's fetcher. Mitigation: the claim rests on the raw `page.html` bytes and their hash, not on the screenshot alone.
- **Rollback:** delete that submission's `evidence/` directory; nothing outside it is touched.

### PLT-04 validator plan

- **Files:** `scripts/validate_submission.py`; the catalogue is duplicated from `CONTRACTS.md` and asserted equal on every run, so a typo in either is a gate failure rather than a silent scoring error.
- **Test:** the dummy pair must FAIL exactly its known defects; the clean fixture must PASS; a mutated claim must FAIL.
- **Risk:** a false PASS is worse than a noisy FAIL. Section-boundary pages and phone numbers on deposit pages are WARN with the reason printed.
- **Rollback:** the validator never writes to a submission.

## Phase P1 — Target discovery and seed triage

Exit criterion: a ranked seed list exists; every candidate is verified live **at
capture time**; and at most four clusters are chosen for full depth, with a written
reason for each and an explicit note that a fifth is worth half.

| ID | Task | Refs | Owner | Depends | Size | Done when | Status | Notes |
|---|---|---|---|---|---|---|---|---|
| REC-01 | Netra-assisted keyword/domain-pattern expansion plus (planned, ADR-008) SearXNG brand-to-domain discovery from `datasets/judol_sites_unique.txt`; output is **hypotheses**, never findings | HB §4.2, §9.1 no. 2, §9.2 no. 14; ADR-002, ADR-008; [CRAWLER.md](CRAWLER.md) | Recon | PLT-02 | S | each pattern logged with its prompt tag; SearXNG results (once ADR-008 lands) filtered & deduped to `eTLD+1`; nothing from Netra or SearXNG enters `cluster_claim` without its own evidence page | blocked | Needs the key issued at window open (5 Dec 00:00 WIB) for Netra. SearXNG (`SEARXNG_URL`) + `datasets/judol_sites_unique.txt` brand-pattern queries are specified for Stage 1 (`seed_harvester.py`) in `docs/superpowers/plans/2026-12-06-searxng-crawler-todo.md` (not yet implemented on `main`); search-engine pages are forbidden as evidence (§9.1 no. 2). |
| REC-02 | Active-site verification and baseline capture for every candidate: HTTP status, title, judol keyword hits, passive techstack (planned, ADR-008), archive permalink, first screenshot | HB §5.1 `found_at`, §8 no. 1–2; ADR-008; [CRAWLER.md](CRAWLER.md) | Recon | PLT-03 | M | each surviving candidate has `evidence/` with headers + screenshot + timestamp and compiled row in `state/osint_crawl_dataset.csv`; dead/parked/non-judol sites are dropped **before** they become claims | ready | Existing Stage 1–4 tooling (`seed_harvester.py --input/--crtsh-query` → `passive_fetcher.py` → `signal_extractor.py` → `dataset_compiler.py`) works now; passive techstack columns (`tech_webserver`, `tech_cdn_waf`, `tech_language`, `tech_framework`, `tech_cms`) are pending `ADR-008` implementation (`docs/superpowers/plans/2026-12-06-searxng-crawler-todo.md`). Dropping dead sites avoids the −2-per-finding penalty and third-strike `[DQ]` (§9.1 no. 6). |
| REC-03 | High-value cluster seed selection: rank candidates by signal richness (favicon, tracker, SAN, APK, NS pair, name series) and commit to ≤4 clusters at full depth | HB §6.1 (4-cluster cap), §8 no. 4; ADR-003 | Orch | REC-02 | S | four cluster ids assigned with a one-line reason each; every further candidate is parked as ×0.5 in writing | blocked | Waiting on REC-02. The cap makes this a real decision: a fifth cluster is worth half, so it must be a deliberate choice rather than an accident of ordering. |

## Phase P2 — Deep investigation

Exit criterion: each chosen cluster has ≥10 verified domains across ≥2 independent
signal classes, an extracted payment rail, and an ad/redirect audit — enough for
`KLASTER_10`, `PAY_*`, `ADS_*` and, later, a point-5-capable action (public-page
evidence only; `DEEP_*` items are excluded on `imphnen.dev`).

| ID | Task | Refs | Owner | Depends | Size | Done when | Status | Notes |
|---|---|---|---|---|---|---|---|---|
| INV-01 | Cluster expansion to ≥10 domains per cluster across ≥2 independent signal classes, deduped by eTLD+1, each member with its own evidence page | Lampiran A.2, HB §6.3 no. 4, §13.6; ADR-003 | Cluster analyst | REC-03 | L | `KLASTER_10` is defensible: 10+ registrable domains, per-domain evidence, one row per signal class, weak signals labelled weak | blocked | Waiting on REC-03. A weak-signal-only cluster is refused by `AGENTS.md` §2, not merely discouraged — `KLASTER_SIG1` is 1 point because one signal class alone is not a cluster claim. |
| INV-02 | Payment rail extraction from the public deposit page: bank, e-wallet, QRIS/NMID, VA prefix, minimums, hours | Lampiran A.4 `PAY_*`, HB §12 no. 1 | Payment analyst | INV-01 | M | `PAY_BANK`/`PAY_EWALLET`/`PAY_QRIS`/`PAY_VA` each have a deposit-page screenshot where the value is readable; holder names are the ones displayed on that page | blocked | Waiting on INV-01. `PAY_VA` is AUTO (the prefix identifies the gateway); naming the gateway is a SEMI inference and is written as one. Account numbers and holder names are public here — including them is correct (§12.1). |
| INV-03 | Ad network, tracker audit and redirect chain (≤5 hops) captured from the DevTools network panel | Lampiran A.4 `ADS_*`, HB §8 no. 4 | Cluster analyst | INV-01 | M | tracker ids (GA/GTM/AdSense/Pixel), the ad network, and a numbered hop-by-hop chain with the shared `clickid` | blocked | Waiting on INV-01. `ADS_REDIRECT` caps at 5 hops — a longer chain is truncated and said to be truncated, not extended. `LEGAL_INCONSISTENT` is SEMI: state the inconsistency, not an accusation. |
| INV-04 | *(Deprecated)* Passive deep-access checks (`.git`, `.env`, log viewers, etc.) | `CONTEXT.md` (live portal rules) | Takedown | INV-01, PLT-03 | M | N/A — skipped because `imphnen.dev` rejects all `DEEP_*` items (public-page evidence only) | skipped | Disabled per live `imphnen.dev` rules (`CONTEXT.md`). Do not probe non-public endpoints or claim `DEEP_*`. |

## Phase P3 — Verified actions and effect tracking

Exit criterion: at least one action rail per cluster carries a real reference number,
and a baseline exists that predates the first filing — so point 5 is provable rather
than hoped for.

| ID | Task | Refs | Owner | Depends | Size | Done when | Status | Notes |
|---|---|---|---|---|---|---|---|---|
| ACT-01 | File reports to abuse desks (registrar, hosting, CDN, ad network, Play Store) and Komdigi/TrustPositif complaints; record the exact reference id and a screenshot of the confirmation page | Lampiran A.5 `ACT_TICKET`/`ACT_ADUAN`, HB §8 no. 7 | Takedown | INV-01, INV-02 | M | every filing has a channel, a timestamp, a `ref_id` transcribed exactly as shown, and a confirmation screenshot | blocked | **Escalation gate:** external filings are sent by the human owner, not an agent (§9). The agent prepares the package and the exact text. A fabricated `ref_id` is `[DQ]` (§9.1 no. 5), not `[KOREKSI]`. |
| ACT-02 | Response tracking: abuse-desk acknowledgements, ticket state changes, app removal, PG suspension | Lampiran A.5 `ACT_ACK`/`ACT_AD`/`ACT_MULTIRAIL` | Takedown | ACT-01 | M | each status change is timestamped with a screenshot; milestones recorded as **highest reached** | blocked | Waiting on ACT-01. `ACT_*` is max-only, so recording every intermediate step is harmless but must never be summed (HB §6.1, A.5). |
| ACT-03 | Before/after baseline delta for point 5: index count, Safe Browsing flag, DNS state, app listing | Lampiran A.5 `ACT_NXDOMAIN`/`ACT_BLOCK`, HB §7.1 no. 4 | QA verifier | ACT-01, PLT-03 | M | a baseline captured **before** the action and a re-check **after**, both timestamped, both in the same dossier | blocked | The baseline must precede the action or the delta is unprovable, which is why the capture in REC-02/INV-01 matters as much as the filing. Unobservable effects stay unclaimed. |

## Phase P4 — Dossier compilation, pre-submit gates and submission

Exit criterion: one submission passes G0–G7 and is recorded by the ledger. Sixty
full-point submissions are not the goal; sixty *passing* ones are, and depth beats
volume once a cluster hits the 20-point cap.

| ID | Task | Refs | Owner | Depends | Size | Done when | Status | Notes |
|---|---|---|---|---|---|---|---|---|
| DOS-01 | Build the 10-section text-layer PDF: cover with integrity statement, verbatim `claims.json`, active evidence, judol elements, cluster, payments, ads, AI method, actions, closing | Lampiran D, `CONTEXT.md`, HB §5.2, §9.1 no. 7 | Dossier & QA | INV-02, INV-03, ACT-03, PLT-05 | L | `build_dossier.py` exits 0; page N holds section N; every `evidence_page` resolves; integrity statement matches what was actually done | blocked | Tooling done (PLT-05); content blocked on INV/ACT. One PDF per submission — a find-and-replace reuse across seeds is `[KOREKSI]` (§9.1 no. 7). State the pre-cap and post-cap number instead of hiding the cap. |
| DOS-02 | Run the Lampiran C pre-submit gate check (G0–G7) and fix every FAIL before the form is opened | Lampiran C, HB §5.1–5.2; ADR-004 | QA verifier | DOS-01, PLT-04 | S | `run_gates.py` prints no FAIL; every WARN has a one-line human decision recorded | blocked | Waiting on DOS-01. A WARN with no recorded decision is treated as a FAIL by the QA verifier, so "we'll look at it later" cannot reach the submit form. |
| DOS-03 | Paced submission at 5-minute intervals, ledger consulted before each send, raw evidence archived immediately after | HB §5.3, §5.4; ADR-005, ADR-007 | Orch + human owner | DOS-02, PLT-04 | M | `auto_submit.py submit` / `queue` gates clean, human reviews & clicks Submit in visible browser, `quota_ledger.py record` updated, `submissions/<ID>/submitted.json` written, `evidence/` frozen read-only | blocked | Tooling built (`scripts/auto_submit.py`, `scripts/submit/`); content blocked on DOS-02 and one-time `auto_submit.py inspect --write-selectors` calibration. Human owner remains the sole Submit/Turnstile approver (`AGENTS.md` §9); one submitter at a time preserves the 5-minute team cooldown. |

## Phase P5 — Audit readiness and Top-20 obligations

Exit criterion: a 2×24 h response runbook that works at 03:00, and a Top-20 package
assembled from records already kept rather than reconstructed from memory.

| ID | Task | Refs | Owner | Depends | Size | Done when | Status | Notes |
|---|---|---|---|---|---|---|---|---|
| AUD-01 | 2×24 h audit response runbook: named responder per 12 h block across 6–14 Dec, response template, re-fetch checklist, escalation path, appeal window; evidence tree frozen read-only | HB §7.2, §10.1, §10.3, §9.2 no. 13 | Orch | DOS-03 | S | a named responder for every 12 h block; template ready; a missed-message fallback exists; every submitted artefact re-hashes to its recorded digest | blocked | Waiting on DOS-03. Non-response is a `[DQ]` path (§9.2 no. 16), so this is a disqualification control, not administration. Hidden or deleted dossier sections after submit are `[KOREKSI]` (§9.2 no. 13). |
| AUD-02 | Top-20 package within 3×24 h: tool list with model/version/purpose, 500–1500 word write-up, feedback | HB §7.3, §11.1 | Orch + human owner | AUD-01 | M | three artefacts drafted from the `tools_used`/`ai_used` log and the ADR trail; word count inside 500–1500 | blocked | Waiting on AUD-01. Cheap here because `netra_client.py` has been logging calls and the ADRs record why each choice was made — both are the write-up's raw material. Missing the pack blocks prize disbursement for the top 3 and the certificate for 4–20. |

## Out of scope / forbidden — do not build, do not do

These are not backlog items. A request for any of them is a stop-and-escalate.

- **Any write or non-public probing on a target site** — `imphnen.dev` accepts
  public-page evidence only and rejects all `DEEP_*` items (`CONTEXT.md`, `AGENTS.md` §2 no. 7, §9).
- **Harvesting or publishing victim/user PII or raw credentials** — redact all
  victim/user NIK, personal phone numbers, addresses, emails, and credentials.
- **Subdomain farming**: listing many subdomains of one operator as separate findings.
  Extra subdomains are confirmation credit at best (HB §9.2 no. 12, §13.6).
- **Mass reporting** dead, parked or non-judol domains to inflate volume
  (HB §9.1 no. 6: −2 each, third strike `[DQ]`).
- **Reusing one dossier PDF** across submissions without adaptation (§9.1 no. 7), or
  reusing a screenshot across domains (§9.1 no. 3).
- **Editing the DOM**, or presenting a search-engine results page as a site
  screenshot (§9.1 no. 1–2).
- **Contacting jurors individually** or filing anything through an unofficial channel
  (§9.2 no. 15: not processed).
- **Letting the model decide**: no `item_code`, category or score assigned by the AI
  (§9.2 no. 10, no. 14).
- **Deleting evidence** after submission (§9.2 no. 13).
- **Storing victim PII beyond the single record that proves a claim** — see
  `CONTRACTS.md` §9.1 for the Lampiran C / §12.2 conflict; it is escalated, not decided
  by an agent.
- **Building a general-purpose crawler, scanner or exploitation framework.** The
  scripts in `scripts/` exist to make one submission reproducible, nothing more. An
  automated mass-submitter is also pointless: the cooldown is per team and the score
  rewards depth (§5.3, §6.1).
- **Deploying any artefact here to a public host.** The deliverable is a PDF and a
  JSON file.

## Suggested parallel pairs

Two agents may work at once, and only on rows that do not write the same submission
directory.

| Lane A | Lane B | Shared artefact | Why they can run together |
|---|---|---|---|
| REC-02 site verification | PLT-02 usage-log review | `evidence/ai_calls.jsonl` | read-only on both sides |
| INV-02 payment rail | INV-03 ads and redirect chain | `claims.json` `PAY_*` vs `ADS_*` | different evidence pages, same cluster, no shared file |
| INV-04 deep access | DOS-01 dossier skeleton for a finished cluster | section 8 vs sections 1–2 | the skeleton needs only the claim list |
| ACT-01 filing package | ACT-03 baseline capture | `ref_id` + timestamps | the baseline must precede the filing, so ACT-03 starts first |
| DOS-01 dossier assembly | AUD-02 tools list and write-up | the evidence tree and the ledger | both read, neither writes the other's file |

Do **not** run two dossiers for the same cluster in parallel: `KLASTER_DOSSIER`,
`KLASTER_10`, `PAY_*` and `ACT_*` go to the *best evidence package*, so two
half-packages from the same team compete with each other for the same points
(HB §6.1 attribution).

## Board maintenance

- One row per task; never renumber. Split a task by adding `-a`, `-b` suffixes.
- Update `Status` in the same change that closes the work, and put the command and
  result — not a summary of the intent — in Notes.
- If a task grows beyond **L**, stop and split it before continuing. On a 24-hour
  clock an oversized task is how a submission misses the window.
- A cancelled task stays in the table with a one-line reason: deletion loses the
  decision trail, and the Top-20 write-up is partly the story of what was dropped.
- The gate verification record for the P0 closure is
  [`REPORT-2026-12-04-gates.md`](REPORT-2026-12-04-gates.md): what ran, what it
  returned, and what is explicitly *not* proven.
- A `blocked` row names the missing thing, not the person. "Needs the API key issued
  at window open" is actionable; "waiting on Seno" is not.
- When a handbook reading changes, the orchestrator freezes the affected rows, writes
  the reading into `CONTRACTS.md`, and re-issues the tasks.
