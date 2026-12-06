# ADR-NNN — <short decision title>

- **Status:** proposed | accepted | superseded by ADR-NNN
- **Date:** YYYY-MM-DD
- **Deciders:** <human owner>, orchestrator
- **Affects:** <task IDs, submission IDs, clusters>

## Context

What forces a decision now. Cite the handbook section (`HB §6.1`, `Lampiran A.3`) or
the contract clause that creates the constraint, and say what breaks if the decision
is deferred. On a 24-hour clock, deferral is itself a decision — name its cost. Two
paragraphs maximum.

If the decision touches a prohibited act (HB §9 `[DQ]`), say so here. A decision
record cannot authorise something the handbook forbids; it can only document why the
team chose one permitted path over another.

## Options

| Option | Pros | Cons | Cost |
|---|---|---|---|
| A | | | |
| B | | | |
| C (do nothing) | | | |

"Cost" means what it spends: hours inside the 24-hour window, a full-point
submission, one of the four full-value cluster slots, a Netra request budget slice,
or pages of a 25 MB dossier. A decision that spends none of these is rarely worth an
ADR.

## Decision

One paragraph, present tense: "We will …". State the exact values — the cluster ID,
the claim items, the template, the cap — not the intent. "We will submit
`KLASTER_3` and `PAY_*` for CL-00441 before chasing deeper access on a second seed"
is a decision; "we will prioritise quality" is not.

## Consequences

- What becomes easy.
- What becomes harder or forbidden.
- Which gate is now doing the enforcement, and what happens if it WARNs instead of
  passing.
- What must be true before this can be reversed.

## Scoring impact

The arithmetic this decision changes, per `CONTRACTS.md` §5. Leave the row blank if
the decision is not scoring-related.

| Quantity | Before | After |
|---|---|---|
| Cluster points (pre/post cap) | | |
| Team multiplier affected | | |
| Full-point submissions spent | | |
| Full-value cluster slot used | | |

## Rollback

The concrete steps and the time they take. If rollback is impossible — a submitted
dossier, a filed abuse report, a spent cluster slot — say so here, in those words.
That fact must be visible before the decision is accepted, because a submission is a
historical record: it cannot be edited afterwards to match a changed mind
(HB §9.2 no. 13).

## Follow-up tasks

- [ ] <task ID> — <what it unblocks>
