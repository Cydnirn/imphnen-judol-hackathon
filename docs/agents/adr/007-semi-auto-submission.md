# ADR-007 — Gated Semi-Auto Submission Pipeline & Live 2026-12-06..07 Window

- **Status:** accepted
- **Date:** 2026-12-06
- **Deciders:** human owner, orchestrator
- **Affects:** DOS-03, G7, `scripts/quota_ledger.py`, `scripts/auto_submit.py`, `scripts/submit/*`

## Context

Two operational gaps surfaced during the live Hackathon 303 submission window on 2026-12-06:

1. **Stale local ledger window:** Live `https://imphnen.dev/hackaton-anti-judol` shows the submission window runs **6–7 Dec 2026** and closes **Mon 7 Dec 2026, 00:00 WIB**. Both `scripts/quota_ledger.py` (ADR-005) and `state/quota.json` hardcoded the earlier `2026-12-05T00:00:00+07:00 .. 2026-12-06T00:00:00+07:00` range, causing `quota_ledger.py check` and Gate G7 to refuse every valid submission.
2. **Submission ergonomics vs. anti-bot / human-in-the-loop compliance:** Submitting `seed_domain`, `claims.json`, and `dossier.pdf` manually across up to 60 paced submissions invites human copy-paste mistakes, cooldown drift, and forgotten `quota_ledger.py record` / evidence freeze steps. At the same time, `imphnen.dev` uses Better Auth (`/hackaton-anti-judol/masuk`, Google OAuth / magic link) and loads `https://challenges.cloudflare.com` (Cloudflare Turnstile) in its CSP, while `AGENTS.md` §9 and `HB §5.3` keep final submission and cluster-slot commitment under explicit human control.

This ADR does **not** relax any `[DQ]` or `[KOREKSI]` rule (`HB §9`): it never automates credentials, never bypasses Turnstile/CAPTCHA, never clicks Submit unattended, and never bypasses a Gate `FAIL` or unresolved `WARN`.

## Options

| Option | Pros | Cons | Cost |
|---|---|---|---|
| A. Pure-stdlib headed CDP semi-auto submitter (`scripts/auto_submit.py` + `scripts/submit/`) with human approval/Turnstile pause | Zero pip/npm dependencies; enforces G0–G7, WARN sign-off, escalation guard, 5-min pacing, `submitted.json`, and read-only evidence freeze; works even when Turnstile is active | Requires one-time `--inspect` calibration after logging in; operator still reviews and clicks Submit in visible browser | ~1 hour build (parallel Hermes workers); 0 external deps |
| B. Headless HTTP `multipart/form-data` daemon using exported session cookie | Unattended queue submission | Blocked whenever Cloudflare Turnstile protects `/submit`; cookie rotation breaks mid-window; violates human-owner approval boundary in `AGENTS.md` §9 | High `[KOREKSI]`/operational failure risk |
| C. Manual browser upload + manual `quota_ledger.py` calls (status quo) | No new code | Stale `5–6 Dec` ledger refuses all submits; easy to miss cooldown, `seed_domain` idempotency, WARN sign-off, or post-submit `chmod a-w` freeze | Repeated manual friction across 14 hours |

## Decision

We will adopt **Option A**:

1. Update `scripts/quota_ledger.py` (`TEMPLATE["window"]`) and `state/quota.json` to the live portal window **`2026-12-06T00:00:00+07:00 .. 2026-12-07T00:00:00+07:00`**, format window-refusal messages dynamically from state, and enforce `seed_domain` idempotency (`HB §5.3`) alongside `portal_submission_id` tracking.
2. Ship `scripts/auto_submit.py` and `scripts/submit/` (`contract.py`, `cdp_client.py`, `portal.py`, `selectors.json`, `runner.py`) using Python 3.14 stdlib only:
   - **Preflight:** Runs G0–G7 (`run_gates.py`), hard-blocks on any `FAIL`, requires recorded human sign-off in `submissions/<id>/warn_decisions.json` (keyed by `notes_digest`) for every `WARN`, and enforces `AGENTS.md` §9 escalation confirmation before consuming a new full-point cluster slot (#1–4 / overflow #5+) or crossing the 60-submission cap.
   - **Browser handoff:** Launches headed Brave/Chrome/Chromium via CDP with a persistent profile stored **outside the repository** at `~/.cache/hackathon303/browser-profile` (`SUBMIT_BROWSER_PROFILE` override) so `gitleaks detect --no-git` (Gate G6) never scans browser cookies or caches. Pre-fills `seed_domain` and attaches `claims.json` + `dossier.pdf`, then pauses for human review, Turnstile completion, and Submit click.
   - **Post-submit archival:** Writes `submissions/<id>/submitted.json` atomically with SHA-256 digests, records `quota_ledger.py record` (or `update`, max 5 without consuming cooldown), prints an explicit `RECOVERY:` CLI command if ledger recording fails after a confirmed portal submit, and freezes submitted `evidence/` regular files read-only (`chmod a-w`, leaving `evidence/updates/` writable for top-ups).

## Consequences

- **Easier:** One command (`auto_submit.py submit` / `queue` / `update` / `inspect`) enforces every mechanical gate, WARN sign-off, cooldown timer, and archival invariant consistently.
- **Harder / forbidden:** No submission can reach the browser with a Gate `FAIL` or an unsigned `WARN`; no browser profile or session cookie ever touches the repository tree; no unattended click bypasses Turnstile or human verification.
- **Gate enforcement:** G0–G7 remain enforced by `run_gates.py`, `validate_submission.py`, and `quota_ledger.py`; `auto_submit.py` is strictly an outer coordinator that turns unresolved WARNs into explicit human sign-offs (`warn_decisions.json`).
- **Portal calibration:** Before the first live submission, the operator runs `python3 scripts/auto_submit.py inspect --write-selectors` once after signing in to `imphnen.dev/hackaton-anti-judol/masuk` to lock exact live DOM selectors into `scripts/submit/selectors.json`.

## Scoring impact

| Quantity | Before | After |
|---|---|---|
| Cluster points (pre/post cap) | Unchanged (20/cluster cap) | Unchanged |
| Team multiplier affected | Blocked by stale `5–6 Dec` ledger | Accurate `6–7 Dec` window + cluster #1–4 / #5+ escalation prompt |
| Full-point submissions spent | Tracked by `submission_id` only | Tracked by `submission_id` + `seed_domain` idempotency guard (60 cap) |
| Full-value cluster slot used | Visible on `check` | Explicitly confirmed via escalation guard before browser opens |

## Rollback

Revert the merge commits touching `scripts/auto_submit.py`, `scripts/submit/`, and `scripts/quota_ledger.py` (keep the `2026-12-06..07` window in `state/quota.json`). Already-submitted portal records cannot be unsubmitted (`HB §9.2 no. 13`). Time to revert code: < 2 minutes.

## Follow-up tasks

- [x] Build `scripts/submit/` CDP driver & gated runner via parallel Hermes Agent workers (`Cydnirn/submit-cdp`, `Cydnirn/submit-runner`)
- [ ] Run `python3 scripts/auto_submit.py inspect --write-selectors` once logged into `imphnen.dev/hackaton-anti-judol/submit` to calibrate live selectors
- [ ] Complete `DOS-03` first paced submission using `scripts/auto_submit.py submit`
