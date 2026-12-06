# ADR-003 — A cluster is a set of eTLD+1s, and weak signals never stand alone

- **Status:** accepted
- **Date:** 2026-12-04
- **Deciders:** orchestrator (the weak-signal rule is the handbook's, not ours)
- **Affects:** REC-03, INV-01, DOS-01, gate G2, and every `KLASTER_*` claim

## Context

Cluster claims are where most of the available points sit — `KLASTER_SIG1` through
`KLASTER_10` plus `KLASTER_DOSSIER` — and they are also the claims the committee
inspects hardest. Two rules shape them. "Pemeriksaan konsistensi klaster. Sinyal yang
Anda pakai untuk mengelompokkan domain diuji independensinya, dan sinyal lemah tidak
diterima sebagai bukti tunggal" (`HB §6.3` step 4), and "Wajib lintas kelas sinyal"
(`HB §8 no. 4`). The glossary is explicit that NS pair, shared IP and ASN are the weak
class.

The second constraint is arithmetic. A cluster is capped at **20 points** however many
domains it holds (`HB §6.1`), and only the first **four** clusters count at full value,
so inflating a cluster with ten subdomains of one operator buys nothing and risks the
anti-farming correction (`HB §9.2 no. 12`, `§13.6`).

## Options

| Option | Pros | Cons | Cost |
|---|---|---|---|
| A. Count hosts; treat shared hosting as a cluster | large impressive numbers | fails independence; subdomain farming is a named `[KOREKSI]` | points lost at audit, credibility lost across the dossier |
| B. Count eTLD+1, require ≥2 independent classes, label weak signals | survives re-fetch and audit; matches the handbook's own test | smaller numbers; some plausible clusters must be dropped | the discipline of proving two classes per cluster |
| C. Cluster only on favicon hash | fast, deterministic, machine-checkable | one class; a shared theme or a copied favicon produces a false cluster | `KLASTER_SIG1` only, 1 point, and a WARN at G2 |

## Decision

We will treat a cluster as a set of **eTLD+1 registrable domains**, deduped before any
size claim (`scripts/validate_submission.py` groups by eTLD+1 with a two-label suffix
list covering `co.id`, `my.id`, `web.id`, `ac.id` and similar). A cluster claim above
`KLASTER_SIG1` requires **at least two independent signal classes** drawn from
content/tracker, certificate, infrastructure, APK/API, and naming series. NS pair,
shared IP and ASN are recorded in the dossier's signal table as **weak** and are never
the sole basis; the dossier states the caveat in prose, as the committee's example does.
Subdomains of the seed beyond the first are counted as confirmation credit only.

Enforcement: G2 (`cluster_claim:normalization`, `cluster_claim:etld+1`, `cluster size`)
plus a human read of the section 4 table, which is why G2 is only partly mechanical.

## Consequences

- Cluster sizes are smaller and defensible. `KLASTER_10` means ten *registrable*
  domains, each with its own evidence page — not ten rows pointing at one page.
- A tempting cluster built on a shared Cloudflare NS pair cannot be claimed until a
  second class is found. That is a real cost: some genuine clusters will be dropped
  for lack of a second class inside the window.
- The `cluster_claim` array in `claims.json` cannot exceed the number of distinct
  eTLD+1s, so the JSON and the dossier table agree by construction.
- Padding beyond the 20-point cap is pointless: extra members change neither the score
  nor the audit outcome, only the page count.

## Scoring impact

| Quantity | Before | After |
|---|---|---|
| Cluster points (pre/post cap) | e.g. 32 raw | 20 after the per-cluster cap |
| Team multiplier affected | 5th cluster ×0.5 | four clusters at ×1.0, the rest parked |
| Full-point submissions spent | unchanged | unchanged |
| Full-value cluster slot used | 4 max | 4 max, assigned by the orchestrator |

## Rollback

Re-cluster from the raw signal tables — they are kept in `evidence/` and in the
dossier's section 4, so a merge or split is reproducible. Time: an hour for a real
cluster. Not reversible after submission: the cluster attribution is scored at audit
(`HB §6.1`) and a sent dossier may not be edited (`HB §9.2 no. 13`).

## Follow-up tasks

- [x] PLT-04 — eTLD+1 grouping and cluster-size checks
- [ ] REC-03 — commit to ≤4 clusters, park the rest in writing
- [ ] INV-01 — first cluster table with a weak-signal column
