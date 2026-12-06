# ADR-002 — One Netra client, one 30 RPM window, one usage log

- **Status:** accepted
- **Date:** 2026-12-04
- **Deciders:** orchestrator
- **Affects:** PLT-02, REC-01, INV-01…04, ACT-*, gate G3, and the Top-20 tool list

## Context

DeepSeek Uncensored via Netra is mandatory, not optional: a submission with no AI
usage trace is *incomplete* (`HB §4.2`). The budget is **30 requests per minute per
key** (`HB §4.1`), shared by the whole team because there is one key. Excess requests
answer `429`, which is explicitly not a penalty (`HB §13.3`) — so a naive retry loop is
survivable but wasteful, and four agents each calling `api.netra.sh` directly will
spend most of the window collecting 429s.

The same section creates the evidence problem: the usage trace must be shown, either as
the dashboard log or as `ai_used` plus a methods paragraph. A log built by hand after
the fact is exactly the kind of claim `HB §6.3` is designed to catch.

## Options

| Option | Pros | Cons | Cost |
|---|---|---|---|
| A. Each agent calls the API directly | no tooling | shared window races; no per-call record; key ends up in shell history and scripts | re-collecting usage evidence by hand, at 02:00 |
| B. One client with a client-side rolling window + JSONL log | ceiling respected before the request leaves; usage evidence is a by-product; key never logged | one more script to maintain; a bottleneck if it stalls | about 40 lines of throttle logic |
| C. A hosted proxy | central rate limit, server-side count | new infrastructure, credentials, availability risk inside a 24-hour window | far too much, and `HB §13.1` gives no reward for it |

## Decision

We will route every model call through `scripts/netra_client.py`, which keeps a
rolling 60-second deque of send times, blocks before exceeding **30 requests per
minute**, retries `429` and `5xx` with exponential backoff (honouring `Retry-After`),
and appends one JSONL row per call to `evidence/ai_calls.jsonl` containing the
instant, tag, model id, prompt/completion character and token counts, elapsed time,
and an **8-hex SHA-256 prefix** of the key — never the key itself. `usage log` replays
that file into the Top-20 tool account (`HB §7.3`); `expand` generates keyword
hypotheses with an explicit warning that hypotheses are not findings
(`HB §9.2 no. 14`).

Enforcement: the client itself (there is no other code path), plus G3's requirement
that `ai_used` name both the model and the Netra channel.

## Consequences

- The 30 RPM ceiling is respected before the request is sent, so `429`s become rare
  instead of routine. A 429 that does arrive is still retried, because the handbook
  says it is free.
- Usage evidence accumulates automatically. The Top-20 tools list is a read of the log
  rather than a reconstruction, which matters because the write-up is a condition of
  prize disbursement for the top three (`HB §7.3`).
- The key never appears in a log, a screenshot or a PDF — the only bytes recorded are
  8 hex characters of its hash, which cannot be inverted and cannot be reused.
- Agents cannot use a different model or endpoint without editing the client, which is
  an orchestrator-owned file. That is the point: model drift is a compliance problem,
  not a preference.
- The client is a single point of failure. If it hangs, every agent waits; the throttle
  prints why it is sleeping so the wait is visible rather than mysterious.

## Scoring impact

| Quantity | Before | After |
|---|---|---|
| Cluster points (pre/post cap) | unchanged | unchanged |
| Team multiplier affected | — | — |
| Full-point submissions spent | — | — |
| Full-value cluster slot used | — | — |

G3 is pass/fail on admissibility, so this decision protects every submission's
eligibility without moving a point.

## Rollback

Delete the client and call the API directly — but only if the JSONL log is preserved
first, because deleting it removes the G3 evidence. Rolling back also means accepting
that the shared rate window is no longer coordinated, so rollback is only sensible
with a single agent running. Time: minutes before the window, effectively impossible
mid-window without losing usage history (and a dossier may not be repaired after
submission, `HB §9.2 no. 13`).

## Follow-up tasks

- [x] PLT-02 — client, throttle, backoff, JSONL log
- [x] REC-01 — `expand` writes hypotheses with a warning
- [ ] AUD-02 — tools list generated from `usage log`
