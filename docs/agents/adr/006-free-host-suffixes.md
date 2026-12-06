# ADR-006 — Free-host registries are suffixes, not registrable domains

- **Status:** accepted
- **Date:** 2026-12-06
- **Deciders:** human owner (Q7, 2026-12-06), orchestrator
- **Affects:** `scripts/crawler/schema.py`, `scripts/crawler/dataset_compiler.py`, `scripts/scanner/`, gate G2, every `KLASTER_*` claim

## Context

Judol operators rotate onto free static hosts because a fresh site costs nothing and
the registry blocks `*.pages.dev` long after the operator has moved on. While building
the discovery scanner (2026-12-06) two live judol sites were seen on
`akun-login.pages.dev` and `ac-loginhtml-amp.pages.dev`. `scripts/crawler/schema.py`
did not list `pages.dev` in `MULTI_SUFFIX`, so `extract_etld1` returned `pages.dev`
for both: two operators became one identity and the second was dropped as a duplicate.
The same collision applies to `*.blogspot.com`, `*.vercel.app` and the other free
registries, which is a direct threat to `KLASTER_*` sizes (HB §6.3 no. 4) and to the
"no subdomain farming" correction (HB §9.2 no. 12, §13.6).

The handbook does not define a registrable domain; it requires that a cluster not
double-count one operator's hosts. Deferring the fix means every seed harvested from a
free host is mis-grouped, and the error is silent because the CSV still has a row.

## Options

| Option | Pros | Cons | Cost |
|---|---|---|---|
| A. Vendor the full Public Suffix List | correct for every registry, forever | a new third-party data dependency and a refresh duty the repo has so far avoided; ~9 000 lines for ten suffixes that matter | hours inside the 24-hour window; a dependency nobody owns at audit |
| B. Hardcode the ten free registries seen in judol footprints | no dependency; reviewable in one diff; matches `dataset_compiler`'s existing list | a new free registry needs the same one-line edit | ~10 minutes, one ADR |
| C. Do nothing | no change | two judol sites on `*.pages.dev` keep collapsing to one; silent data loss | a wrong cluster size at audit |

## Decision

We will treat `pages.dev`, `blogspot.com`, `vercel.app`, `netlify.app`, `github.io`,
`weebly.com`, `web.app`, `firebaseapp.com`, `r2.dev` and `workers.dev` as public
suffixes in `MULTI_SUFFIX`, so the registrable domain of `akun-login.pages.dev` is
`akun-login.pages.dev`. The original Indonesian and regional suffixes stay unchanged;
the module docstring now names the free-host class so a later maintainer does not
delete it as "not Indonesian". Enforcement is `scripts/tests/test_schema_freehost.py`
(5 regression tests) plus the scanner's ledger dedupe test, which proves two free-host
rows both persist.

## Consequences

- `seed_harvester`, `dataset_compiler` and the discovery scanner now emit one row per
  free-host *site* instead of one row per registry.
- `KLASTER_*` counts stay honest: ten `*.pages.dev` judol sites are ten registrable
  domains, not one.
- A genuinely new free registry is a one-line addition here and in
  `dataset_compiler.MULTI_SUFFIX`; nothing breaks if the lists drift, but the two
  should be kept in step.
- G2's `cluster_claim:etld+1` check is the enforcement point; if it WARNs, a human
  reads the table. It must not silently pass a registry-collapsed cluster.

## Scoring impact

Not scoring-related by itself: it changes what counts as one domain, not how many
points a cluster is worth. Its effect is indirect (a `KLASTER_3` stays a real 3).

| Quantity | Before | After |
|---|---|---|
| Cluster points (pre/post cap) | unchanged | unchanged |
| Team multiplier affected | none | none |
| Full-point submissions spent | unchanged | unchanged |
| Full-value cluster slot used | unchanged | unchanged |

## Rollback

Revert the ten entries in `scripts/crawler/schema.py` and delete
`scripts/tests/test_schema_freehost.py`; no schema change, no migration, about two
minutes. Rollback is not possible for a dossier already submitted with a cluster built
on the old grouping (HB §9.2 no. 13), so free-host seeds should not be submitted until
this ADR is deployed.

## Follow-up tasks

- [x] Task 1 — `MULTI_SUFFIX` gains the ten registries, with a regression test
- [ ] Keep `scripts/crawler/dataset_compiler.py` `MULTI_SUFFIX` in step (it already
  carries nine of the ten; `weebly.com` is still missing there)
