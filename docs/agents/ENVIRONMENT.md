# Environment — how this repository runs

> Everything here was verified on this host on 2026-12-04. A command listed as
> verified was run and its output read; anything unverified is marked as such.
> Gates are defined in `AGENTS.md` §7 and specified in `CONTRACTS.md`; this file is
> only how to run them.

## 1. Prerequisites

| Tool | Version here | Used for | Notes |
|---|---|---|---|
| `python3` | 3.14.8 | every script in `scripts/` | stdlib only; no venv needed |
| `curl` | present | HTTP capture (`capture_evidence.py`) | follow redirects with `-L`; record the final URL |
| `dig` | present | A/AAAA/NS/MX/TXT/CNAME capture | `dig +short` for values, `+noall +answer` when the section matters |
| `whois` | present | registrar, dates, status, name servers | trim output to the fields the claim cites |
| `pdftotext` | poppler-utils | text-layer gate (G4), quote checks | absence of a text layer is a **FAIL**, not a warning |
| `pdfinfo` | poppler-utils | page count, size, `Encrypted:` | page count is what `evidence_page` is validated against |
| Chromium or Brave | `brave-browser` on this host | timestamped screenshots, dossier rendering | headless; `--headless=new --screenshot` |
| `markitdown` | present | reading handbook/dossier PDFs as text | convenience only, never a gate |
| `gitleaks` | present | Gate G6 secret scan | `run_gates.py` turns its absence into a WARN, not a PASS |
| `node` | present (mise) | only if a helper needs it | not required by any gate |
| `docker` / `podman` | present | optional local SearXNG container (`localhost:8888`) | only needed for local Stage-1 SearXNG brand discovery (`CRAWLER.md`) |

Playwright's bundled Chromium is the default for `build_dossier.py`:

```bash
~/.cache/ms-playwright/chromium-1254/chrome-linux64/chrome
```

If it is absent, pass the local browser explicitly — a missing browser is a blocked
task, never a skipped gate:

```bash
CHROME=$(command -v brave-browser) python3 scripts/build_dossier.py --submission submissions/SUB-000123
```

## 2. Repository layout

```
docs/                       ← read-only reference; never edited by an agent
  handbook-hackathon-303.md    the rules (v1.0, 3 Dec 2026)
  handbook-hackathon-303.pdf
  contoh-submission.md         dummy dossier, format model (has a known page defect)
  contoh-submission.pdf
  contoh-claims.json           canonical claims.json (Lampiran B)
  agents/
    WORKLOAD.md                the task board
    CONTRACTS.md               claims schema, catalogue, scoring, PDF + Netra contracts
    CRAWLER.md                 SearXNG seed discovery, brand patterns & passive techstack pipeline
    ENVIRONMENT.md             this file
    adr/000-template.md        one-page decision record
    adr/008-searxng-brand-crawler-and-techstack.md  SearXNG + pattern learning + techstack ADR (proposed)
  superpowers/plans/
    2026-12-06-searxng-crawler-todo.md  collaborative crawler implementation TODOs
scripts/                     ← mechanical gates; behaviour changes need an ADR
  crawler/                   4-stage passive OSINT pipeline (`run_pipeline.py`)
  submission_helper.py       submission scaffolding, manifest, LaTeX compile, preflight
  capture_evidence.py          headers, DNS, WHOIS, raw HTML, timestamped screenshot
  netra_client.py              30 RPM-ceiling Netra client + usage log
  quota_ledger.py              cooldown, update quota, 60/4/20 caps
  build_dossier.py             dossier.md → dossier.pdf, one section per page
  validate_submission.py       G0–G5 checks on one submission
  run_gates.py                 G0–G7 for one submission directory
submissions/<submission_id>/ ← one directory per submission, one owner
  claims.json  dossier.md  dossier.pdf  dossier.page-map.json
  evidence/    manifest.json, headers.txt, dns.txt, whois.txt, page.html,
               shot.png, ai_calls.jsonl
  reports/     abuse confirmations, aduan receipts
state/                       ← git-ignored: quota ledger state
```

`docs/` is read-only for every agent, including the orchestrator. A change to the
handbook is a new file from the committee, not an edit.

## 3. Environment files and secrets hygiene

Only `.env.example` is tracked, and every value in it is empty.

```bash
# .env.example — tracked, no real values, ever
NETRA_API_KEY=
TEAM_NAME=
TEAM_CONTACT_EMAIL=
```

```bash
# .env — ignored, real values, never committed, never in a dossier
NETRA_API_KEY=...            # from the imphnen dashboard, issued to the team lead
TEAM_NAME=...
TEAM_CONTACT_EMAIL=...
SEARXNG_URL=http://localhost:8888  # optional (planned ADR-008): local or remote SearXNG JSON endpoint (CRAWLER.md)
```

`.gitignore` must contain at least (this is the tracked file, verbatim):

```gitignore
.env
.env.*
!.env.example

state/

submissions/*/evidence/
submissions/*/dossier.pdf
submissions/*/dossier.page-map.json
submissions/*/reports/

__pycache__/
*.pyc
```

Verified: `git check-ignore -v .env state/quota.json submissions/_SAMPLE/dossier.pdf`
matches all three rules, `git ls-files | grep -E '^\.env$'` returns nothing, and
`gitleaks detect --no-git --redact` reports "no leaks found".

Rules that follow from HB §4.3 no. 1 and §9.2 no. 9 — a leaked key is a `[DQ]` for
the team, not just for the key:

- The key is read from the environment only. `netra_client.py` never writes it to
  disk and logs only an 8-hex SHA-256 prefix so two keys can be told apart.
- Never paste the key into a prompt, a chat, a commit message, a dossier page, or a
  screenshot. `run_gates.py` G6 scans the repository root and the PDF text for it.
- `submissions/*/evidence/` is ignored because it holds raw third-party pages and
  captured personal data. It stays on disk through the audit window (HB §8 no. 8) and
  is never pushed.
- A real `.env` present in `git ls-files` is a G6 FAIL, not a warning.

## 4. Commands

All commands run from the repository root.

### 4.1 Set up once per shell

```bash
set -a; . ./.env; set +a          # export NETRA_API_KEY, TEAM_NAME, TEAM_CONTACT_EMAIL
python3 scripts/quota_ledger.py init
python3 scripts/quota_ledger.py status
```

### 4.2 Capture evidence for a seed

```bash
python3 scripts/capture_evidence.py --submission SUB-000123 --domain contoh-slot123.xyz
python3 scripts/capture_evidence.py --dir submissions/SUB-000123 --check-reuse
```

The second command re-hashes an existing tree and fails if any artefact is
byte-identical to one in another submission directory — that is the mechanical half
of the "no reused screenshot" rule (HB §9.1 no. 3).

### 4.3 AI calls (shared 30 RPM budget)

```bash
python3 scripts/netra_client.py ask  --prompt "classify: <page text>" --tag classify
python3 scripts/netra_client.py json --prompt-file /tmp/p.txt --schema /tmp/outline.json --tag cluster
python3 scripts/netra_client.py expand --seed contoh-slot123.xyz --n 20
python3 scripts/netra_client.py usage log     # replay evidence/ai_calls.jsonl
python3 scripts/netra_client.py usage rpm     # measure the real throttle (~60 s)
```

A `429` is not a penalty (HB §13.3): back off and retry. Do not raise the ceiling,
and do not call the API outside this client — a second caller races the shared
window.

### 4.4 Build the dossier

```bash
python3 scripts/build_dossier.py --submission submissions/SUB-000123
python3 scripts/build_dossier.py --submission submissions/SUB-000123 --check-only
```

One Lampiran D section per physical page, `Halaman N / M` in the footer, and the
build **fails** if the rendered page count differs from the section count. That
failure is the point: an overflowed section shifts every later `evidence_page` by
one, which is exactly the defect present in `docs/contoh-submission.pdf` (see
`CONTRACTS.md` §9.2).

### 4.5 Run the gates

```bash
python3 scripts/run_gates.py --submission submissions/SUB-000123            # read-only
python3 scripts/run_gates.py --submission submissions/SUB-000123 --prepare  # build first
python3 scripts/run_gates.py --submission submissions/SUB-000123 --cluster CL-00441 --json /tmp/gates.json
```

Exit code 0 only when no gate is FAIL. `WARN` means a human must decide, and the
decision is printed — a WARN is never silently upgraded to PASS.

### 4.6 Record the submission

```bash
python3 scripts/quota_ledger.py check  --submission SUB-000124 --cluster CL-00441 --points 20
python3 scripts/quota_ledger.py record --submission SUB-000124 --cluster CL-00441 --points 20
python3 scripts/quota_ledger.py update --submission SUB-000124     # evidence top-up (max 5)
python3 scripts/quota_ledger.py status
```

`check` is a dry run and refuses a submission that breaks the 5-minute cooldown; it
also reports the full-point slot and — when `--cluster` is passed — which counting
slot that cluster would take (×1.0 for the first four, ×0.5 after). `record` writes
the row and is the only command that advances the cooldown clock. `--points` is
consumed by `record` (it accumulates into the cluster row, capped at 20); on `check`
it is accepted and ignored, so the multiplier shown is a prediction, not a score.
Exactly one agent runs these two.

The ledger state lives in `state/quota.json`, so a replay or a test must be pointed
elsewhere with `--state`; the default file is the team's real record:

```bash
python3 scripts/quota_ledger.py --state /tmp/quota-test.json init --force
```

### 4.7 Gated semi-auto submission (`scripts/auto_submit.py`, ADR-007)

```bash
# 1. One-time calibration after signing in to imphnen.dev/hackaton-anti-judol/masuk:
python3 scripts/auto_submit.py inspect --write-selectors

# 2. Dry-run preflight (G0-G7, WARN sign-off, quota check — no browser, no state mutation):
python3 scripts/auto_submit.py submit --submission submissions/SUB-000123 --cluster CL-00441 --points 20 --dry-run

# 3. Single submission (pre-fills browser, pauses for human review / Turnstile / Submit click):
python3 scripts/auto_submit.py submit --submission submissions/SUB-000123 --cluster CL-00441 --points 20 --wait-cooldown

# 4. Paced multi-submission queue (5-minute cooldown countdown between confirmed submits):
python3 scripts/auto_submit.py queue --submissions submissions/SUB-000123 submissions/SUB-000124 --cluster CL-00441

# 5. Evidence top-up (max 5 per submission; does not consume the 5-minute cooldown):
python3 scripts/auto_submit.py update --submission submissions/SUB-000123 --portal-id SUB-000123
```

The persistent Chromium/Brave profile lives **outside the repository** at
`~/.cache/hackathon303/browser-profile` (`SUBMIT_BROWSER_PROFILE` or `--profile-dir`
overrides) so `gitleaks detect --no-git` (Gate G6) never scans browser cookies or
caches. `auto_submit.py` never automates credentials, never bypasses Turnstile, and
never clicks Submit without the human operator.

## 5. Gate commands, one by one

The exact command and the pass condition for each gate. `run_gates.py` wraps them;
run them individually when a gate fails and the reason is not obvious.

| Gate | Command | Passes when |
|---|---|---|
| **G0** schema & normalization | `python3 scripts/validate_submission.py --claims submissions/SUB-000123/claims.json --pdf submissions/SUB-000123/dossier.pdf --catalogue docs/agents/CONTRACTS.md` | every `G0` line PASS: keys, `seed_domain`, `category_claim`, `found_at` ≤24 h, `item_code`, `evidence_page`, no duplicate |
| **G1** reproducibility & quotes | `python3 scripts/capture_evidence.py --dir submissions/SUB-000123 --check-reuse`, then re-hash each artefact | `manifest.json` digests all match; every quoted string exists in `evidence/page.html`, not only in the PDF |
| **G2** cluster independence & dedup | `validate_submission.py` (G2 lines) + read dossier §5 | ≥2 independent classes; 3+ registered domains for `KLASTER_3`, 10+ for `KLASTER_10`; no eTLD+1 double count |
| **G3** Netra usage proof | `validate_submission.py` (G3 lines); `netra_client.py usage log` | `ai_used` names the exact model **and** `netra`; `tools_used` non-empty; the log has rows |
| **G4** PDF integrity | `pdfinfo submissions/SUB-000123/dossier.pdf`; `pdftotext -f N -l N …`; `validate_submission.py` page mapping | ≤25 MB, 1 PDF, `Encrypted: no`, text layer on every page, claim pages in the right section |
| **G5** anti-DQ & privacy | `validate_submission.py` (G5 lines) + a human read of the PDF | no edited-DOM/search-result/reused screenshot, no unbacked claim, no fabricated `ref_id`, no mass dead-domain list; PII per `CONTRACTS.md` §9.1 |
| **G6** secrets hygiene | `gitleaks detect --no-git --redact --exit-code 7`; `git ls-files \| grep -E '^\.env$'`; `pdftotext dossier.pdf - \| grep -c "$NETRA_API_KEY"` | gitleaks exit 0; no real env file tracked; zero key occurrences in the PDF |
| **G7** archival & quota | `python3 scripts/quota_ledger.py status`; `python3 scripts/quota_ledger.py check --submission …` | ledger accepts: cooldown respected, ≤5 updates, full-point count and cluster slot recorded |

Minimum PDF checks by hand, when a gate result needs explaining:

```bash
pdfinfo submissions/SUB-000123/dossier.pdf | grep -E 'Pages|Page size|Encrypted'
stat -c %s submissions/SUB-000123/dossier.pdf          # must be <= 26214400
for p in $(seq 1 $(pdfinfo submissions/SUB-000123/dossier.pdf | awk '/^Pages/{print $2}')); do
  printf 'p%-3s %s\n' "$p" "$(pdftotext -f $p -l $p submissions/SUB-000123/dossier.pdf - | tr -d '[:space:]' | wc -c)"
done                                                    # no page should be near zero
```

## 6. Known state, 2026-12-04

Verified on this host:

- `pdftotext`, `pdfinfo`, `dig`, `whois`, `curl`, `python3`, `markitdown`,
  `gitleaks` are on `PATH`; `brave-browser` is installed, Playwright's Chromium is at
  the path above.
- `docs/contoh-submission.pdf` → `Pages: 8`, `Encrypted: no`, 0.39 MB (414 187 B), 11 580
  non-space characters, minimum 985 on the thinnest page (p7). Its text layer passes G4; its page
  **mapping does not**, and that is a defect in the sample, not a target.
- `validate_submission.py --claims docs/contoh-claims.json --pdf
  docs/contoh-submission.pdf --now 2026-12-05T15:02:00+07:00 --catalogue
  docs/agents/CONTRACTS.md` → 17 pass, 2 warn, 2 fail. The two FAILs are
  `ACT_TICKET -> page 9` (the PDF has 8 pages) and `ADS_NETWORK`/`ADS_REDIRECT ->
  page 7` (page 7 holds section 9, not section 6). The catalogue cross-check passes
  40/40, so the validator and `CONTRACTS.md` §4 agree.
- The score line for that sample reads `raw 32 -> ACT highest 3 -> 32 -> capped
  20/20`, matching the cover of `docs/contoh-submission.md`.
- `submissions/_SAMPLE` is the repaired fixture: same claims, one section per page,
  page map consistent. With `--now 2026-12-05T15:02:00+07:00` it gives **19 pass,
  1 warn, 0 fail**, the warn being the 32→20 score line. Without `--now` its
  `found_at` of 2026-12-05 is in the future and G0 correctly fails — that is the
  24-hour window check working, not a fixture defect.
- `scripts/run_gates.py`, `scripts/build_dossier.py` and `state/` exist; the ledger
  and gate runner are wired.

Not verified, and not to be claimed as green:

- A full `run_gates.py --prepare` cycle on a real target has not run. P0 is closed
  against fixtures; no live seed has produced a submission yet, so no real
  submission has passed G0–G7.
- `netra_client.py usage rpm` has been timed against a mocked clock, not a live key.
  The 30 RPM ceiling is enforced client-side before the request leaves the machine,
  so the first real call is the first real proof. `GET /v1/models` was confirmed
  against the live endpoint.
- No hostile target has been captured. `capture_evidence.py` has been exercised
  against `example.com` only — a Cloudflare-style interstitial is the case most
  likely to produce a screenshot without the URL bar.

## 7. Troubleshooting

| Symptom | Cause | Do |
|---|---|---|
| `FATAL: NETRA_API_KEY is not set` | `.env` not exported in this shell | `set -a; . ./.env; set +a` |
| `429` from Netra | 30 RPM window exhausted | wait, retry — not a penalty (HB §13.3) |
| G4 "text layer" FAIL on one page | that page is an image (a pasted screenshot alone) | add the caption/table as text; a screenshot alone is never a page |
| G4 page-mapping FAIL | a section overflowed onto a second page | let `build_dossier.py` fail, shorten the section, rebuild — never renumber by hand |
| G4 size FAIL | full-resolution screenshots | downscale to viewport width; the claim is legibility, not pixel count |
| G2 "counted more than once after eTLD+1" | subdomains listed as separate cluster members | collapse to the registered domain; subdomains are confirmation credit only |
| G6 FAIL | key or `.env` content reachable under the repo root | remove it, rotate nothing (the key is per-team and cannot be rotated mid-window), re-scan |
| `--check-reuse` FAIL | an artefact is byte-identical to another submission's | re-capture; a reused screenshot drops the visual points (HB §9.1 no. 3) |
| `quota_ledger.py check` refuses | inside the 5-minute cooldown, or the 60-submission cap is spent | wait, or accept the ×0.5 and say so in the report |

## 8. What "the environment is green" means

The toolchain is installed, `.env` is exported, `quota_ledger.py status` reads
cleanly, and `run_gates.py --submission <id>` exits 0 for a real submission — with
every WARN either resolved or recorded as a human decision in the task report. A
printout of tool versions is not green; a submission the gates accept is.
