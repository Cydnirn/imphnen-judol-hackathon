# Hackathon 303 — Agent Orchestration

> **Read this file first.** It is the entry point for every agent working in this
> repository: the routing rules, the work protocol, and the gates that decide when
> a submission is actually ready to send. Detail lives in `docs/agents/`; the
> authoritative source of scoring rules is the handbook, never this file.

---

## 1. What this repository is

This repository is the team's working area for **Hackathon 303 — Berantas Web
Ilegal di Indo** (IMPHNEN, 5–6 December 2026, supported by AMD and Netra Runtime).
For the concise competition brief, submission requirements, accepted 30-code
`item_code` catalogue, and live-adapted example submission, read `CONTEXT.md` first.

The deliverable is not software: it is a stream of **submissions**, built from
reproducible public-page evidence. Each submission consists of:
1. `seed_domain` (one normalized domain),
2. `claims.json`, and
3. one dossier PDF (max 25 MB, text layer required).

Submit via the Submit page at `imphnen.dev/hackaton-anti-judol` (sample
`claims.json` and dossier PDF are also downloadable there).

| Path | What it is | Owner agent | Edit policy |
|---|---|---|---|
| `CONTEXT.md` | **Live project & competition brief.** Follows what `imphnen.dev` actually accepts (overrides Handbook v1.0 on differences, e.g. `DEEP_*` items are not accepted). | Orchestrator | Orchestrator only |
| `docs/handbook-hackathon-303.md` / `.pdf` | **Handbook Peserta v1.0.** Full rules, scoring system, Lampiran A–E. Subordinate to live `imphnen.dev` acceptance rules (`CONTEXT.md`) where they differ. | none | **Read-only for all agents** |
| `docs/contoh-submission.md` / `.pdf` | Dummy dossier (SUB-000123). A format model, not a style limit. | none | **Read-only** |
| `docs/contoh-claims.json` | Canonical `claims.json` example referenced by Lampiran B. | none | **Read-only** |
| `docs/agents/` | Contract, workload board, environment, ADRs, reports. | Orchestrator | Orchestrator only |
| `scripts/` | Mechanical gates: evidence capture, Netra client, quota ledger, submission validator. | Orchestrator | Orchestrator only; behaviour changes need an ADR |
| `submissions/<submission_id>/` | One directory per submission: `claims.json`, `dossier.pdf`, `evidence/`. | the claiming agent | Its own submission directory only |
| `.` (root) | `AGENTS.md`, `.env.example`, `.gitignore` | Orchestrator | Orchestrator only |

Nothing here is a git submodule. A task that spans two submission directories is
**two tasks**, never one task with two owners — duplicate-claim accounting (HB §9.1
no. 3) is decided per submission, and one owner per directory is how that stays
auditable.

```
submissions/
  SUB-000123/
    claims.json                 ← exact schema, docs/agents/CONTRACTS.md §3
    dossier.pdf                 ← ≤25 MB, text layer, Lampiran D order
    evidence/
      manifest.json             ← sha256 of every artefact below
      headers.txt dns.txt whois.txt page.html shot.png
      ai_calls.jsonl            ← Netra usage trace (Gate G3)
    reports/                    ← optional: abuse tickets, screenshots of confirmations
scripts/
  capture_evidence.py           ← headers, DNS, WHOIS, raw HTML, timestamped screenshot
  netra_client.py               ← 30 RPM-ceiling Netra client; every call is logged
  quota_ledger.py               ← 5-min cooldown, update quota, 60/4/20 caps
  validate_submission.py        ← mechanical part of Gates G0–G5
```

### Decided constraints and stack (2026-12-03, Handbook v1.0 + live `imphnen.dev` rules)

Agents must not re-open these. Where Handbook v1.0 and live `imphnen.dev`
acceptance rules (`CONTEXT.md`) differ — specifically dropping `DEEP_*` items
(public-page evidence only), using `https://api.netraruntime.com/v1`, and
redacting victim/user PII — **live `imphnen.dev` rules (`CONTEXT.md`) win**.

| Concern | Decision |
|---|---|
| Timeline | Registration to 4 Dec 2026; API keys issued 5 Dec 00:00 WIB; **submit window 5 Dec 00:00 – 6 Dec 00:00 WIB (24 h, no extension)**; audit 6–14 Dec; announcement 14 Dec 00:00 WIB |
| Submission unit | 1 seed domain + `claims.json` + 1 dossier PDF. Nothing else is accepted as an attachment |
| Cooldown | **1 new submission per team every 5 minutes.** Re-submitting the same domain is idempotent: no cooldown cut, no double points |
| Evidence updates | Max **5 per existing submission**; updates do not consume the cooldown |
| Full-point cap | **60 full-point submissions per team.** Number 61 onward is still scored, at ×0.5 |
| PDF limit | **≤25 MB**, PDF, **text layer required** (not a pure image scan), 1 PDF per submission |
| Scoring scale | 1–5 per item; **cap 20 points per cluster** regardless of how many items are claimed |
| Cluster cap | **Max 4 clusters at full value** per team; cluster 5+ scores ×0.5 |
| Point-5 gate | A 5-point item is valid only if the same submission also has a valid 1–4 item |
| JURI gate | `JURI` items are not scored unless the same submission has at least one valid `AUTO` item |
| Milestones | `ACT_*` items are **not summed**; the highest one counts |
| Duplicates | Second finder of a cluster gets **0.1× cluster points, max 5** (confirmation credit) |
| Audit | Top 50 provisional submissions plus wildcard/discretionary slots; final score is binding, provisional is not |
| Mandatory AI | **Netra Runtime**, `https://api.netraruntime.com/v1` (OpenAI-compatible), model `deepseek/deepseek-v4.1-flash:uncensored`, **30 RPM** per key, zero data retention. Key active from opening until submit close (5 Dec 00:00 – 6 Dec 00:00 WIB) |
| AI proof | Either the imphnen dashboard usage log **or** `ai_used` in `claims.json` + a "Metode" paragraph in the dossier |
| Communication | Official email (team leader) and the participant WhatsApp group only. 2×24 h response duty during audit |
| Top-20 duty | Within 3×24 h of announcement: tools list (model, version, purpose), 500–1500 word write-up, feedback |

## 2. Non-negotiable rules

1. **Live portal rules (`CONTEXT.md`) + Handbook first.** Every claim, cap, and
   deadline cites `CONTEXT.md` or the handbook section it comes from (e.g.
   `HB §6.1`, `Lampiran A`). Where Handbook v1.0 and live `imphnen.dev` rules
   differ, live `imphnen.dev` rules (`CONTEXT.md`) win. If a rule is in neither,
   it is not a rule — it is a question for the human owner.
2. **Evidence before claim, and it must be reproducible.** A claim enters
   `claims.json` only after an artefact under `evidence/` supports it, the artefact
   is hashed in `manifest.json`, and a re-run of the same command this afternoon
   would still produce it. The committee re-fetches everything independently
   (HB §6.3) — a claim that only exists inside the PDF fails.
3. **The `[DQ]` / `[KOREKSI]` line is hard.** HB §9 lists 16 forbidden acts. Anything
   marked `[DQ]` is a stop-and-escalate (§9), never a judgement call: fabricated
   ticket numbers, sharing the Netra key, mass-reporting parked/dead domains,
   not answering audit correspondence. `[KOREKSI]` items cost points or the item
   itself — they are still failures, not "acceptable risk".
4. **Netra is mandatory and the key never leaks.** Every AI-assisted step goes
   through `scripts/netra_client.py`, which keeps the team under 30 RPM and logs
   each call to `evidence/ai_calls.jsonl`. The key lives only in an ignored `.env`.
   No key in a repo, a screenshot, a dossier page, a PDF metadata field, or a group
   chat (HB §4.3 no. 1 → `[DQ]`).
5. **Clusters rest on independent signal classes.** ≥2 classes from
   content/tracker, certificate, infrastructure, API/APK, naming series
   (HB §8 no. 4, §6.3 no. 4). NS pair, shared IP, or ASN alone is a **weak signal**
   and must never be the sole basis for a cluster. No subdomain farming: extra
   subdomains of the seed earn confirmation credit at most (HB §9.2 no. 12, §13.6).
6. **Raw evidence is retained.** The site can vanish mid-competition (HB §8 no. 8).
   `headers.txt`, `dns.txt`, `whois.txt`, `page.html`, `shot.png` stay on disk until
   the audit window closes, hashed, unmodified. Never delete or "clean up" an
   evidence directory after submitting.
7. **Public-page, read-only investigation only (no `DEEP_*` items).** Live
   `imphnen.dev` rules reject all `DEEP_*` items (`.git`, `.env`, log viewers,
   database dumps, `DEEP_WRITE`). Agents must collect evidence strictly from
   publicly accessible pages using read-only GET/HEAD requests — never write to,
   modify, or probe non-public endpoints on any target.
8. **Privacy follows live `imphnen.dev` public-dossier rules (`CONTEXT.md`).**
   Publicly displayed deposit account numbers, account holder names, e-wallets,
   and QRIS/NMIDs on deposit pages may be included. All **victim or user
   personal data** (NIK, personal phone numbers, addresses, user emails) and any
   **raw credentials** MUST be **redacted** before inclusion. The dossier is a
   public document the moment it is sent; treat it that way. The team's own
   secrets (§6) never enter the dossier.
9. **Every AI conclusion is re-checked by a human.** "The model said it is judol" is
   not evidence (HB §9.2 no. 14 → `[KOREKSI]`). AI may classify, extract, translate,
   summarize, and group; the claim and the score remain the team's.
10. **Stop at a gate.** If the next step would write to a target, file an external
    report, or commit a full-point cluster slot, stop and escalate (§9). Those are
    not agent decisions.

## 3. Roles and routing

| Role | Reads | Owns | Must not touch |
|---|---|---|---|
| **Orchestrator** | this file, `docs/agents/*`, handbook §5/§6/§9 | `docs/agents/`, `scripts/`, root env/ignore files, quota ledger state | another agent's `submissions/<id>/` |
| **Recon / Discovery agent** | handbook §8, `CONTRACTS.md` §3–4, `REC-*` rows | its own seed discovery notes, `scripts/netra_client.py expand` output | target sites beyond GET/HEAD; `claims.json` of another submission |
| **Cluster & Payment/Ads analyst** | handbook §6.3/§8 no. 4, Lampiran A.2/A.4, `INV-*` cluster rows | cluster tables, payment/ad extraction, signal-class evidence | submitting; editing dossier text outside its sections |
| **Takedown & Abuse agent** | `CONTEXT.md`, Lampiran A.5, HB §8 no. 7 | abuse/takedown tickets, `ref_id`s, and before/after effect tracking | any write or non-public probing on a target; external filings without escalation |
| **Dossier & QA verifier** | Lampiran D, Lampiran C, `validate_submission.py` | dossier assembly, page mapping, Gate runs, final `claims.json` | changing a claim's substance; inventing evidence to satisfy a gate |

Routing:

| The work is about… | Route to | Gate it must leave green |
|---|---|---|
| Finding new seeds, keyword variants, category triage | Recon | G0 |
| Grouping domains, favicon/tracker/SAN/APK correlation, payment and ad extraction | Cluster analyst | G1, G2 |
| Abuse-desk, registrar, CDN, ad-network, and Komdigi filings, effect tracking | Takedown & Abuse | G1, G5 |
| Dossier layout, page numbers, PDF limits, claims↔page consistency, pre-submit checklist | Dossier & QA | G4, G5 |
| Rate budget, cluster slots, cooldown, archival | Orchestrator | G3, G6, G7 |
| A rule conflict, a new category, a `tidak_yakin` call, a full-point slot decision | Human owner | — |

## 4. Work intake protocol (every task, every time)

1. **Pick** the smallest task in `docs/agents/WORKLOAD.md` whose status is `ready`
   and whose dependencies are `done`. Take the lowest ID when several qualify.
2. **Claim** it — set `Status=in_progress` and `Owner` in the table. Never work on a
   task another agent has claimed. One owner per `submissions/<id>/`.
3. **Read** the cited handbook section, the contract section, and the task's own
   Done-when. Do not start from memory or from a previous submission's PDF.
4. **Plan in five lines** in the task's Notes: target/seed, artefacts to capture,
   claim items aimed at, risk (which `[KOREKSI]` this could trip), and what would
   make you stop.
5. **Execute** in small steps, appending artefacts to `evidence/` as you go and
   re-hashing `manifest.json`, so a timeout never loses a capture.
6. **Run the gates** (§7) and keep the exact command and its output.
7. **Close** — `Status=done`, link the submission ID and the evidence directory, and
   write a handoff line: which claim items are now claimable, which page they belong
   on, and what the next task must not duplicate.
8. **If blocked**, set `Status=blocked` with a one-line reason and the question you
   need answered. Do not work around a prohibited action or an unread handbook rule.

## 5. Running agents in parallel

- At most **three** agents at once: one recon, one investigation, one dossier/QA.
  The orchestrator counts as the fourth and does not claim evidence work.
- **One Netra budget.** 30 RPM is per key, not per agent. All AI calls go through
  `scripts/netra_client.py` so the rolling window is shared; two agents calling the
  API directly will race and burn the budget on 429s. If a 429 does arrive, back
  off and retry — it is explicitly not a penalty (HB §13.3).
- **One submitter.** The 5-minute cooldown is per team, so exactly one agent runs
  `quota_ledger.py record` and the actual submission. Everyone else produces
  `claims.json` and `dossier.pdf` and hands them over.
- No two agents capture the same seed domain. No two agents build a cluster from the
  same seed without the orchestrator merging them first — a duplicated cluster is
  worth 0.1× at best (HB §6.1) and looks like padding at audit.
- Cluster slots #1–4 are a shared, finite resource. The orchestrator assigns them;
  an agent that discovers a better cluster does not silently take a slot.
- Split by task ID, never by file. When a contract or a handbook reading changes
  mid-flight, the orchestrator freezes the affected submissions and re-issues them.

## 6. Definition of Ready / Done

**Ready** — the task has: an ID; a cited handbook section; a `Done when` that a
command or a checklist item can check; dependencies that are `done`; a seed or
cluster assigned to it; no open ADR.

**Done** — every gate in §7 passes on the artefacts actually written; `claims.json`
validates against the catalogue; the dossier's claim→page map is consistent; the
report in §8 is written; the quota ledger has recorded the submission. A gate that
could not run is a **blocked task**, not a passed gate.

## 7. Gates

Exact commands are in `docs/agents/ENVIRONMENT.md`. Run from the repository root.
The mechanical subset lives in `scripts/validate_submission.py`; the rest is a
checklist a human signs off on, and the report must say which one it was.

| Gate | What it proves | Applies to | Threshold |
|---|---|---|---|
| **G0 Claims schema & normalization** | `claims.json` has every required key; `seed_domain` lowercase, no `www`, path, or port; `category_claim` in the four allowed values; `found_at` ISO 8601 with offset and ≤24 h old; every `item_code` exists in Lampiran A; every `evidence_page` is inside the PDF | every submission | `validate_submission.py` G0 lines all PASS |
| **G1 Evidence reproducibility & quote verification** | every artefact is hashed in `manifest.json` and re-derivable; every supporting quote exists in the **raw** response (`page.html`), not only in the PDF; screenshots unedited, with URL and timestamp | every claim | re-fetch reproduces the claim, or the claim is dropped |
| **G2 Cluster signal independence & dedup** | ≥2 independent signal classes; no weak-signal-only cluster; subdomains grouped to their registered domain; no host counted twice; `cluster_claim` normalizable | any `KLASTER_*` claim | 2 classes minimum; 3+ domains for `KLASTER_3`; 10+ for `KLASTER_10` |
| **G3 Netra AI usage proof** | `ai_used` names the exact model **and** the Netra channel; `tools_used` populated; `evidence/ai_calls.jsonl` shows real calls | every submission | model id + `netra` both present |
| **G4 Dossier PDF integrity** | text layer present on every page; ≤25 MB; 1 PDF; claim pages map to the right Lampiran D section; every screenshot carries URL + timestamp and is unedited | every submission | size ≤ 25 MB; no near-empty page; mapping consistent |
| **G5 Anti-DQ & privacy compliance** | nothing from HB §9.1 (edited DOM, search-result screenshots, reused screenshots, unbacked claims, fake ticket numbers, mass dead-domain reports, one PDF for several submissions) and nothing from §9.2 (AI as the decision-maker, threatening/harassing contact, hidden evidence) | every submission | zero findings; a single `[DQ]` finding stops the submission |
| **G6 Secrets & Netra key hygiene** | no key, token, or `.env` content in git, the PDF, screenshot metadata, or `claims.json`; only `.env.example` with empty values is tracked | repo + every dossier | scan clean |
| **G7 Post-submit archival & quota tracking** | evidence archived and read-only after submit; `quota_ledger.py` shows no cooldown breach, ≤5 updates this submission, full-point count and cluster slots recorded; re-submission of the same domain treated as idempotent | every submission | ledger consistent; cooldown respected |

A gate that cannot run is a **blocked task**, not a passed gate.

## 8. Report format

Every agent finishes a task with exactly this block:

```
TASK:      INV-02
STATUS:    done | blocked | in_progress
CLUSTER:   CL-00441 (or "none")
CHANGED:   <files and artefacts, one line each>
CLAIMS:    <item_code → evidence_page → points, or "none">
VERIFIED:  <command> → <result>
RISK:      <which [KOREKSI]/[DQ] this could trip, or "none">
NEXT:      <the next task ID, or the question blocking this one>
```

Prose around it is allowed; the block is mandatory. `CLAIMS` is not a wish list —
it is what the artefacts already support. `VERIFIED` quotes the command that ran,
not the command that would have run.

## 9. When to stop and ask

Escalate to the human owner — do not decide — if the task would:

- perform **any write or active probing** beyond passive public-page GET/HEAD on a target (all `DEEP_*` items are out of scope);
- file an **external report** (abuse desk, registrar, hosting, CDN, ad network, Play
  Store, Komdigi/TrustPositif) or answer audit correspondence on the team's behalf;
- handle an **ambiguous PII edge case** where it is unclear whether a phone number
  or identifier belongs to a public deposit rail vs. a victim/user (default: redact);
- set `category_claim` to **`tidak_yakin`** (or upgrade it to a confident category);
- **spend a full-point cluster slot (#1–4)** or commit the team past 60 full-point
  submissions;
- claim a 5-point item whose effect is not yet observable;
- respond to a **2×24 h audit request** or a disqualification notice / appeal;
- leave a gate failing for more than 30 minutes of work.

## 10. Workload at a glance

The full board is `docs/agents/WORKLOAD.md`. Summary:

| Phase | Theme | Tasks | Exit criterion |
|---|---|---|---|
| **P0** | Setup, environment, Netra AI wiring | PLT-01…05 | a throwaway submission validates G0–G4 end to end against the dummy dossier |
| **P1** | Target discovery & seed triage | REC-01…03 | a ranked seed list exists with categories and a Netra usage trace |
| **P2** | Deep investigation | INV-01…04 | one cluster has ≥2 independent signal classes, payment rails, and ad/legal evidence |
| **P3** | Verified actions & effect tracking | ACT-01…03 | an abuse ticket has a `ref_id` and a recorded before/after status |
| **P4** | Dossier, pre-submit gates, submission | DOS-01…03 | one submission passes G0–G7 and is recorded in the quota ledger |
| **P5** | Audit readiness & Top-20 obligations | AUD-01…02 | archive is immutable; tools list and write-up draft exist |

## 11. File map

```
AGENTS.md                     ← you are here (orchestrator)
CONTEXT.md                    ← live competition & project brief (imphnen.dev rules, 30 codes)
docs/
  handbook-hackathon-303.md   ← read-only: the rules (v1.0, 3 Dec 2026)
  contoh-submission.md        ← read-only: dummy dossier, format model
  contoh-claims.json          ← read-only: canonical claims.json
  agents/
    WORKLOAD.md               ← the task board: IDs, refs, owners, dependencies
    CONTRACTS.md              ← claims schema, Lampiran A catalogue, scoring, PDF and Netra contracts
    CRAWLER.md                ← SearXNG seed discovery, brand patterns & passive techstack pipeline
    ENVIRONMENT.md            ← toolchain, layout, secrets, G0–G7 commands
    adr/
      000-template.md         ← one-page decision record template
      008-searxng-brand-crawler-and-techstack.md
  superpowers/plans/
    2026-12-06-searxng-crawler-todo.md  ← crawler implementation TODO checklist for team
scripts/
  crawler/                    ← 4-stage passive OSINT crawler (`run_pipeline.py`)
  submission_helper.py        ← submission scaffolding, manifest, LaTeX compile, preflight
  capture_evidence.py         ← headers, DNS, WHOIS, raw HTML, timestamped screenshot
  netra_client.py             ← 30 RPM-ceiling Netra client, usage log
  quota_ledger.py             ← cooldown, update quota, 60/4/20 caps
  validate_submission.py      ← mechanical G0–G5 checks
submissions/
  <submission_id>/            ← claims.json, dossier.pdf, evidence/, reports/
```
