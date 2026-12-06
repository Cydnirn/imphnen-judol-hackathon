# ADR-004 — Gates are scripts with exit codes, and an unrunnable gate is blocked

- **Status:** accepted
- **Date:** 2026-12-04
- **Deciders:** orchestrator
- **Affects:** PLT-04, PLT-05, DOS-02, gates G0–G7, `scripts/run_gates.py`

## Context

The committee's verification protocol is layered and re-derives everything itself
(`HB §6.3`). A team-side "looks fine" is therefore worth nothing; what matters is
whether a *specific* check ran and what it returned. The handbook's own warning is
that a PDF can look convincing while the claim inside it cannot be reproduced —
"klaim yang tidak bisa direproduksi tidak akan bertahan, sekalipun terlihat meyakinkan
di PDF".

The temptation under a 24-hour clock is the opposite: declare a checklist done because
the tool was slow, or because the section "obviously" passes. A manual checklist with
no exit code cannot distinguish "checked and passed" from "forgotten", and the
difference is a `[KOREKSI]` at best and a `[DQ]` at worst (`HB §9.1 no. 5`).

## Options

| Option | Pros | Cons | Cost |
|---|---|---|---|
| A. A markdown checklist signed off by eye | zero tooling | cannot tell passed from skipped; drifts between agents | re-reading the whole dossier before each submit |
| B. Scripts with exit codes; three-level result PASS/WARN/FAIL | distinguishable outcomes; reproducible; a WARN carries the human decision | some checks genuinely need a human, and pretending otherwise would be worse | writing and maintaining six scripts |
| C. Fail on any uncertainty, including ambiguous cases | maximum strictness | blocks a legitimate submission on a false positive, which is its own failure mode inside a fixed window | an agent stuck on a boundary page at 04:00 |

## Decision

We will implement the mechanical part of each gate as a script that returns **0**
(pass), **1** (fail) or a WARN that carries the reason and the human decision required,
and we will treat a gate that cannot run as **blocked**, never as passed. Three levels
rather than two, because the honest answer to "is this phone number on a deposit page a
privacy violation?" is "that depends, here is the page and the value" — a binary gate
would force a guess. `run_gates.py` prints G0–G7, marks G1 as human work rather than
faking a pass, and returns non-zero only on FAIL. G2 and G4 follow the same rule: a page
that straddles two sections is a WARN naming both sections, not a silent pass.

Enforcement: `run_gates.py` exit code, which `DOS-02` requires to be 0, and the rule
that a WARN without a recorded decision counts as a FAIL at the QA step.

## Consequences

- "Done" has a definition that survives a different agent reading it the next morning.
- Ambiguity is surfaced instead of resolved by whoever happened to be at the keyboard.
- The gate suite is itself code that can be wrong. That is why the validator is tested
  against the committee's dummy — it must **fail** on the dummy's known page defect,
  or the validator has stopped being strict enough to mean anything.
- A slow or missing tool (`gitleaks` absent, Chromium moved) produces `blocked`, which
  is visible in the board, instead of a green gate that was never run.
- Some checks stay human by design (quote verification, signal independence). Naming
  them as human is more useful than a script that pretends to check them.

## Scoring impact

| Quantity | Before | After |
|---|---|---|
| Cluster points (pre/post cap) | unchanged | unchanged |
| Team multiplier affected | — | — |
| Full-point submissions spent | unchanged | unchanged |
| Full-value cluster slot used | — | — |

Admissibility only. The gates exist so a 20-point submission is not lost to a
five-minute bookkeeping error.

## Rollback

Re-run the gates by hand and record the commands in the task Notes — the scripts write
nothing outside `submissions/<id>/` and `state/`, so deleting them is safe. Time:
minutes. The rollback does not restore the ability to prove a check ran, which is the
reason to keep them.

## Follow-up tasks

- [x] PLT-04 — validator with the three-level result
- [x] PLT-05 — `run_gates.py`, `build_dossier.py` failing on page drift
- [ ] DOS-02 — first real submission through the full set
