# ADR-005 — The ledger is the only authority on cooldown, updates and caps

- **Status:** accepted
- **Date:** 2026-12-04
- **Deciders:** orchestrator
- **Affects:** PLT-04, DOS-03, DOS-02, AUD-01, gate G7

## Context

Four limits are enforced per **team**, not per submission or per agent (`HB §5.3`,
`§6.1`): one new submission every **5 minutes**; at most **5 evidence updates** per
submission; **60** full-point submissions before everything scores ×0.5; and only the
first **4** clusters at full value. Get one wrong and the loss is silent — the
submission is accepted, then scores half, and nobody notices until the provisional
board looks wrong.

The team is also the unit that the audit examines: "kewajaran satu tim dengan banyak
seed di klaster yang sama" is an explicit integrity check (`HB §7.1` no. 5). A record
of who submitted what, when, is therefore both a scoring aid and a defensible answer to
that question.

## Options

| Option | Pros | Cons | Cost |
|---|---|---|---|
| A. Track the limits in a shared chat message | no tooling | races, no history, and the count is wrong by the third hour | re-deriving state under pressure |
| B. A JSON ledger with a `check`/`record` protocol | one authoritative count; refuses a submission before it is sent; the history answers audit questions | one more file; a stale ledger is worse than none | a script and discipline about `record` |
| C. Compute the caps from the dashboard after the fact | authoritative source | the dashboard tells you after the send, not before; the cooldown has already been spent | unrecoverable mistakes |

## Decision

We will keep `state/quota.json` (git-ignored) as the working record of submissions,
instants, cluster ids, full-point status and update counts, and no submission is sent
unless `python3 scripts/quota_ledger.py check --submission <id> --cluster <cid>` exits
0. `record` writes the row immediately after a send; `update` counts evidence top-ups
and refuses a sixth. `check` refuses four things by name: outside the submit window,
inside the 5-minute cooldown, a `submission_id` already recorded (re-submission is
idempotent, `HB §5.3`), and — as a report rather than a refusal — a full-point slot that
is already spent or a cluster that would take slot 5+ at ×0.5.

The dashboard remains the *authoritative* record for scoring; the ledger is the working
copy that prevents a mistake before it happens. When they disagree, the dashboard wins
and the ledger is corrected.

Enforcement: G7 (`quota_ledger.py`) plus DOS-03's rule that the ledger is consulted
before every send.

## Consequences

- The 5-minute cooldown becomes a hard stop rather than a habit, which matters because
  violation is not a correction — a send inside the cooldown is simply not a new
  submission.
- The full-point budget is visible at all times: `status` prints `n of 60`, so a team
  can decide to stop rather than drift over the line and lose half of everything after.
- Cluster multipliers are assigned on first use, so cluster five is visibly ×0.5 before
  a dossier is written for it — the cap becomes a planning input instead of a surprise.
- The ledger is git-ignored, so it is local state. Two machines mean two ledgers; the
  rule is one submitter, one machine, and the dashboard as tie-breaker.
- Update counts are tracked per submission, so "we can always add evidence later" is
  bounded at five and does not silently become the plan.

## Scoring impact

| Quantity | Before | After |
|---|---|---|
| Cluster points (pre/post cap) | unchanged | reported per cluster, capped at 20 |
| Team multiplier affected | submission 61+ ×0.5, cluster 5+ ×0.5 | both visible before the send |
| Full-point submissions spent | untracked | `n of 60` at all times |
| Full-value cluster slot used | untracked | assigned on first recording |

## Rollback

Delete `state/quota.json` and re-enter the state from the dashboard. Time: minutes,
because the dashboard holds the truth. Losing it mid-window means re-entering every
submission id and instant, so the ledger is worth backing up alongside the evidence
tree — it contains no secrets, only ids and timestamps.

## Follow-up tasks

- [x] PLT-04 — ledger with `init`, `status`, `check`, `record`, `update`
- [ ] DOS-03 — first paced submission using `check` → send → `record`
- [ ] AUD-01 — ledger snapshot archived with the submission evidence
