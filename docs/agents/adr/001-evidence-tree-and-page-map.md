# ADR-001 — One immutable evidence tree, and a dossier whose page N *is* section N

- **Status:** accepted
- **Date:** 2026-12-04
- **Deciders:** orchestrator (human-owner review pending; nothing here touches an escalation gate)
- **Affects:** PLT-03, PLT-04, PLT-05, DOS-01, DOS-02, AUD-01, gates G1 and G4

## Context

Two handbook rules collide with the obvious way to build a dossier. First, the
committee re-fetches every claim independently (`HB §6.3`) and accepts that a site may
die before it does (`HB §13.7`), so the only durable proof is the artefact on disk plus
its hash — not the PDF. Second, `claims.json` points at `evidence_page` integers
(`HB §5.1`), and a wrong pointer is "mengklaim item tanpa halaman bukti yang
benar-benar mendukung" (`HB §9.1 no. 4`), which is `[KOREKSI]` on the first offence
and `[DQ]` if repeated.

The committee's own dummy demonstrates the failure mode: its `claims.json` points
`ACT_TICKET` at page 9 of an 8-page PDF, and its ad sections sit one page later than
claimed. Hand-maintained page numbers drift the moment one section grows a row.

## Options

| Option | Pros | Cons | Cost |
|---|---|---|---|
| A. Hand-written PDF, page numbers checked by eye at the end | flexible layout | drifts on every edit; the dummy proves how easy the error is | re-reading the whole PDF before each submit, inside a 24-hour window |
| B. One section per page, generated, page count asserted | `evidence_page` is a physical fact; drift fails the build instead of shipping | a long section must be split explicitly; less layout freedom | one `<!--pagebreak-->` per oversized section |
| C. Track pages in a sidecar file only | no build constraint | the sidecar can disagree with the rendered PDF, and nobody notices | the same failure as A, with more confidence |

## Decision

We will keep one directory per submission, `submissions/<id>/evidence/`, holding the
raw artefacts (`headers.txt`, `dns.txt`, `whois.txt`, `page.html`, `shot.png`,
`ai_calls.jsonl`) with their SHA-256 in `manifest.json`, and nothing in that directory
is ever rewritten after a claim cites it. The dossier is built by
`scripts/build_dossier.py` from `dossier.md`, one Lampiran D section per **physical
page**, with `Halaman N / M` printed in the footer and `dossier.page-map.json`
recording the mapping. The build **fails** when the rendered page count differs from
the block count; `scripts/validate_submission.py` then checks that each
`evidence_page` sits on a page carrying its own section heading, and reports a
page that straddles two sections as a WARN for a human to confirm.

Enforcement: `build_dossier.py` exit code, `validate_submission.py` G4 lines,
`capture_evidence.py --check-reuse` for the reused-artefact rule (`HB §9.1 no. 3`).

## Consequences

- A page reference cannot silently shift: the build refuses to produce a PDF that
  would make `claims.json` wrong.
- An oversized section is a build failure, not a layout problem to eyeball — the fix
  is an explicit `<!--pagebreak-->` where the evidence naturally breaks, which also
  makes the dossier easier to read.
- A section that straddles two pages produces a WARN, never a PASS: only a human can
  say whether the cited table is on the upper or lower half.
- Evidence is append-only per submission, so the audit re-check in `AUD-01` can
  compare hashes rather than trust a timestamp.
- The PDF is a *view* of the evidence, not the evidence. Nothing in the workflow
  depends on the PDF being the only copy, which is what `HB §8 no. 8` asks for.

## Scoring impact

| Quantity | Before | After |
|---|---|---|
| Cluster points (pre/post cap) | unchanged | unchanged |
| Team multiplier affected | — | — |
| Full-point submissions spent | — | — |
| Full-value cluster slot used | — | — |

The effect is on admissibility, not points: a wrong `evidence_page` costs the item on
the first offence and can cost the team on repetition.

## Rollback

Revert `build_dossier.py` to a single-flow layout and regenerate every dossier PDF.
That is safe **only before submission**: after a dossier is sent it is a historical
record and may not be edited (`HB §9.2 no. 13`), so the rollback window closes at the
moment of the first submit. Time to roll back before that point: under 15 minutes,
because `dossier.md` is the source and the PDF is derived.

## Follow-up tasks

- [x] PLT-05 — builder with the page-count assertion and `<!--pagebreak-->`
- [x] PLT-04 — page→section mapping check in the validator
- [ ] DOS-01 — first real dossier built from this path
