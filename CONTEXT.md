# Hackathon 303: Berantas Web Ilegal di Indo — Project & Competition Context

> **Source of truth:** Handbook Peserta v1.0 (3 Dec 2026, `docs/handbook-hackathon-303.pdf`, downloadable from the Hackathon homepage under *Aturan*) and the live acceptance rules enforced on `imphnen.dev/hackaton-anti-judol`. **Where the handbook and this file differ, this file follows what the submission portal actually checks** (for example, `DEEP_*` items are not accepted; only public-page evidence is scored).
>
> **How this file fits into the repository:** Read this file for the competition rules, live 30-code `item_code` catalogue, scoring caps, and adapted example submission. For multi-agent orchestration, roles, non-negotiable rules, and Gates G0–G7, read `AGENTS.md`. For full schema validation, dossier numbering (Scheme B), and pre-submit checklists, see `docs/agents/CONTRACTS.md`.

---

## Project Quick-Start (Repository Context)

This repository is the team's working area for producing reproducible **submissions** under `submissions/<submission_id>/`.

- **Orchestration & gates:** `AGENTS.md`, `docs/agents/WORKLOAD.md`, `docs/agents/ENVIRONMENT.md`
- **Contracts & scoring:** `docs/agents/CONTRACTS.md` (cross-checked against `scripts/validate_submission.py`)
- **Tooling (`scripts/`):**
  - `scripts/capture_evidence.py` — captures HTTP headers, DNS, WHOIS, raw HTML, timestamped screenshots, and hashes them into `evidence/manifest.json`
  - `scripts/netra_client.py` — shared 30 RPM Netra Runtime client logging every call to `evidence/ai_calls.jsonl` (Gate G3)
  - `scripts/quota_ledger.py` — tracks the 5-minute cooldown, 5 updates/submission, 60 full-point cap, and 4 full-point cluster slots (Gate G7)
  - `scripts/submission_helper.py` & `scripts/build_dossier.py` — scaffolds submissions, previews capped scores, and compiles dossiers
  - `scripts/validate_submission.py` — mechanical checks for Gates G0–G5 (`make check`, `make gates`)

---

## About the Hackathon

- Free online competition organized by **IMPHNEN**, supported by **AMD** and **Netra Runtime**. Teams of 1–4 members.
- Goal: discover, verify, and document illegal websites targeting Indonesia (online gambling / *judol*, fraud / *penipuan*, and other illegal sites) with evidence strong enough for third parties to take action.
- Scoring rewards **evidence quality**, not raw URL volume.
- Portal: `imphnen.dev/hackaton-anti-judol`. Team AI API key, submission form, sample files, and submission status are in the team dashboard.

---

## Schedule (WIB)

| Time | Phase |
|---|---|
| 5 Dec 00:00 – 6 Dec 00:00 | Submission phase (24 hours); provisional scores shown on the scoreboard |
| 6 Dec 00:00 | Submissions close (no extension) |
| 6–14 Dec | Committee audit of the top 50 provisional submissions (plus wildcard/discretionary slots) |
| 14 Dec 00:00 | Final scores and winners announced |

---

## AI Access (Netra Runtime)

- Each team receives one Netra API key visible in the team dashboard. Store it only in an untracked `.env` file (`NETRA_API_KEY`) — never commit or leak it (Gate G6; sharing the key is `[DQ]`).
- **Endpoint:** `https://api.netraruntime.com/v1` (OpenAI-compatible)
- **Model:** `deepseek/deepseek-v4.1-flash:uncensored`
- **Rate limit:** 30 requests per minute per key. Excess requests return `429` (no penalty; back off and retry).
- **Key validity:** Active from opening until the submission deadline (5 Dec 00:00 – 6 Dec 00:00 WIB).
- **Mandatory usage proof (Gate G3):** AI usage must be visible in every submission through at least one of:
  - the key usage log recorded by the committee dashboard, **or**
  - the `ai_used` field in `claims.json` naming the model and channel, plus a brief "Metode" summary in the dossier.
- **Team rule:** Always route AI calls through `scripts/netra_client.py` so the 30 RPM budget is shared across agents and logged to `evidence/ai_calls.jsonl`.

Example direct call:

```bash
curl https://api.netraruntime.com/v1/chat/completions \
  -H "Authorization: Bearer $NETRA_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"model": "deepseek/deepseek-v4.1-flash:uncensored", "messages": [{"role": "user", "content": "Halo!"}]}'
```

---

## Submission Package

Submit via the Submit page at `imphnen.dev/hackaton-anti-judol`. Each submission targets **one seed domain** and consists of three parts:

1. **`seed_domain`**: one bare domain, lowercase, no `www`, path, or port.
2. **`claims.json`**: structured claim list (schema below; max 64 KB).
3. **Dossier PDF**: one PDF per submission, max **25 MB**, **text layer required** (not a pure image scan). All evidence goes inside this PDF; no other attachments are accepted.

### Quotas and Cooldown (tracked by `scripts/quota_ledger.py`)

- **1 new submission per team every 5 minutes.**
- Re-submitting the same domain is idempotent: no extra points and no cooldown penalty.
- Evidence on an existing submission can be updated **at most 5 times** (updates do not consume the cooldown).
- The first **60 submissions** score at full value; submission #61 onward scores at **×0.5**.

### `claims.json` Fields

| Field | Required | Contents |
|---|---|---|
| `seed_domain` | yes | Primary target domain (normalized bare host) |
| `category_claim` | yes | `judol`, `penipuan`, `ilegal_lain`, or `tidak_yakin` |
| `found_at` | yes | Discovery timestamp, ISO 8601 with offset, at most 24 hours before submit (e.g. `2026-12-05T14:20:00+07:00`) |
| `claims` | yes | Array of `{ "item_code", "evidence_page" }`, 1–40 entries, each code at most once. `evidence_page` = 1-based physical PDF page number |
| `ref_id` (inside claim item) | for `ACT_TICKET`, `ACT_ADUAN`, `ACT_ACK` | Exact ticket, complaint, or reply reference ID |
| `cluster_claim` | no (required for `KLASTER_*`) | Other domains believed to belong to the same operator (max 200; deduplicated by eTLD+1) |
| `tools_used` | no (recommended; required for Top-20) | Tools used during investigation |
| `ai_used` | see AI Access | AI model and Netra channel used |
| `submission_id`, `team`, `contact` | no (include per `docs/agents/CONTRACTS.md`) | Team identity & lead contact email |

Maximum JSON file size is **64 KB**. Unknown or unaccepted `item_code` values are ignored and score 0.

---

## Accepted `item_code` Catalogue (30 Codes)

Points scale from **1–5** per item. Verification classes:
- **AUTO**: machine-verified.
- **SEMI**: machine-counted, sampled by the committee.
- **JURI**: human-evaluated.

### Basic Evidence (*Bukti dasar*)

| Code | Points | Class | Claim Basis |
|---|---|---|---|
| `EVID_BASIC` | 1 | AUTO | Active domain, timestamped screenshot, summary |
| `EVID_ACTIVE` | 1 | AUTO | Live proof at check time: HTTP headers, IP, ASN, archive permalink |
| `EVID_KEYWORD` | 1 | AUTO | Verified gambling elements: keywords, RTP, deposit/WD, bonus, *pasaran* |
| `EVID_FINGERPRINT` | 1 | AUTO | Framework, theme/vendor, hosting, registrar, CDN |
| `LINK_ALT` | 2 | AUTO | Alternative-link page with at least 2 mirrors |

### Cluster (*Klaster*)

| Code | Points | Class | Claim Basis |
|---|---|---|---|
| `KLASTER_SIG1` | 1 | AUTO | One cluster signal (favicon, tracker, cert, APK, infra, naming series) |
| `KLASTER_SIG2` | 2 | AUTO | At least 2 signals from 2 independent signal classes |
| `KLASTER_3` | 3 | AUTO | At least 3 verified domains with ≥2 signal classes, cleanly deduplicated |
| `KLASTER_10` | 3 | AUTO | At least 10 verified domains |
| `KLASTER_DOSSIER` | 3 | SEMI | Domain rotation timeline, network map, complete archive |

### Payment, Ads, and Legal (*Uang, iklan, dan legal*)

| Code | Points | Class | Claim Basis |
|---|---|---|---|
| `LEGAL_CLAIM` | 2 | AUTO | License claims, ToS, 18+ badge, official contact documented |
| `LEGAL_INCONSISTENT` | 3 | SEMI | Proven claim inconsistency (fake license, fictitious entity/address) |
| `ADS_NETWORK` | 3 | AUTO | Ad network, AdSense, or Meta ad identified |
| `ADS_REDIRECT` | 3 | AUTO | Ad redirect chain to mirror documented (max 5 hops) |
| `ADS_AUDIT` | 3 | AUTO | Complete tracker audit: GA, GTM, Pixel, affiliate, sponsored |
| `ADS_STORE` | 3 | AUTO | APK or Play Store listing identified |
| `PAY_BANK` | 4 | SEMI | Deposit bank account: bank, number, and account holder name displayed |
| `PAY_EWALLET` | 4 | SEMI | Deposit e-wallet and holder name displayed |
| `PAY_QRIS` | 4 | SEMI | QRIS merchant or NMID |
| `PAY_VA` | 4 | AUTO | Virtual Account (VA) prefix identifying payment gateway |
| `PAY_MAP` | 4 | SEMI | Complete payment map: instruments, PG, minimums, operating hours |
| `PAY_DOSSIER` | 4 | JURI | Ready-to-send payment package for PG or bank |

### Verified Actions (*Tindakan* — milestone: only the highest counts)

| Code | Points | Class | Claim Basis |
|---|---|---|---|
| `ACT_TICKET` | 3 | SEMI | Abuse report submitted with ticket number (`ref_id`) |
| `ACT_ADUAN` | 3 | SEMI | Komdigi/TrustPositif complaint submitted with complaint number (`ref_id`) |
| `ACT_ACK` | 4 | SEMI | Official reply received from abuse desk (`ref_id`) |
| `ACT_AD` | 5 | JURI | Ad removed, app taken down, or PG suspended |
| `ACT_NXDOMAIN` | 5 | AUTO | Domain returns NXDOMAIN or permanent 5xx after action |
| `ACT_BLOCK` | 5 | AUTO | Block verified from Indonesian networks |
| `ACT_MULTIRAIL` | 5 | SEMI | At least 2 active action rails simultaneously |
| `ACT_FULL` | 5 | JURI | Cluster ≥10 + payment rail + ≥2 takedowns + reproducible dossier |

> **Important (`DEEP_*` excluded):** Handbook `DEEP_*` items (`.git`, `.env`, logs, database dumps, `DEEP_WRITE`) are **not accepted** on `imphnen.dev`. This hackathon scores **public-page evidence only**.

---

## How Scoring Works

- **Per-cluster cap:** Capped at **20 points per cluster** regardless of how many items are claimed.
- **Full-value cluster cap:** The first **4 clusters** per team count at full value; cluster #5 onward scores at **×0.5**.
- **Point-5 gate:** A 5-point item is valid only if the same submission also contains at least one valid 1–4 point item.
- **JURI gate:** `JURI` items are scored only if the same submission has at least one valid `AUTO` item.
- **Cluster attribution:** `KLASTER_*` points go to the **first** reporter of that cluster. Subsequent reporters receive confirmation credit of **0.1×** cluster points (max **5**).
- **No subdomain farming:** Additional subdomains of the same registered domain earn confirmation credit at most (eTLD+1 deduplication).
- **Provisional vs. final score:** Provisional scores display during the 24-hour window; final scores are determined by committee audit, which independently re-fetches domains and verifies each claim against its referenced PDF page.

---

## Dossier Contents & Privacy

Recommended section order (official template, flexible — note that `scripts/build_dossier.py` and `scripts/validate_submission.py` use Scheme B numbering where the cover is unnumbered; see `docs/agents/CONTRACTS.md` §6.2):

1. **Cover (*Sampul*):** submission ID, team, seed domain, category, discovery time, summary, claim table, integrity statement.
2. **`claims.json` block:** copied verbatim.
3. **Active evidence (*Bukti aktif*):** HTTP headers, DNS, WHOIS, archive permalink, main screenshot (with visible URL and timestamp).
4. **Gambling elements (*Elemen judol*):** keywords, RTP, deposit/WD, *pasaran*.
5. **Cluster (*Klaster*):** domain table, signals per independent class, SAN, APK, methodological caveat.
6. **Payment (*Pembayaran*):** instrument table, deposit-page screenshot.
7. **Ads (*Iklan*):** ad networks, trackers, redirect chain.
8. **Method (*Metode*):** which parts of the workflow used Netra AI (Gate G3).
9. **Actions (*Tindakan*):** abuse tickets, complaint numbers, effect status at submit time.
10. **Closing & contact (*Penutup dan kontak*).**

### Public Dossier Privacy Policy

Every dossier is treated as a **public document**:
- **Allowed:** Account holder names, bank account numbers, e-wallets, and QRIS/NMIDs publicly displayed on the target's deposit page.
- **Must be redacted:** Victim or user personal data (NIK, personal phone numbers, home addresses, user emails) and any raw credentials.
- **Never included:** The team's own secrets or `NETRA_API_KEY` (Gate G6).

---

## Adapted Example Submission

Committee reference files (`docs/contoh-claims.json` and `docs/contoh-submission.pdf`, 8 pages, Team "Garuda Null", seed `contoh-slot123.xyz`) claim:
- Basic: `EVID_BASIC`, `LINK_ALT`
- Cluster: `KLASTER_SIG2`, `KLASTER_3` (12 domains; favicon + tracker + SAN signals)
- Payment: `PAY_BANK`, `PAY_QRIS`, `PAY_VA`
- Ads: `ADS_NETWORK`, `ADS_REDIRECT`
- Action: `ACT_TICKET`

The original handbook dummy summed to 32 (capped at 20). The live-adapted JSON below removes `DEEP_ENV` (unaccepted on `imphnen.dev`, bringing the raw sum to 29, still capped at **20**) and aligns `evidence_page` with the 8-page PDF (the portal rejects any `evidence_page` exceeding the PDF page count; the original dummy referenced page 9 for `ACT_TICKET`):

```json
{
  "submission_id": "SUB-000123",
  "team": "Garuda Null",
  "seed_domain": "contoh-slot123.xyz",
  "category_claim": "judol",
  "found_at": "2026-12-05T14:20:00+07:00",
  "claims": [
    {"item_code": "EVID_BASIC", "evidence_page": 3},
    {"item_code": "LINK_ALT", "evidence_page": 4},
    {"item_code": "KLASTER_SIG2", "evidence_page": 4},
    {"item_code": "KLASTER_3", "evidence_page": 4},
    {"item_code": "PAY_BANK", "evidence_page": 5},
    {"item_code": "PAY_QRIS", "evidence_page": 5},
    {"item_code": "PAY_VA", "evidence_page": 5},
    {"item_code": "ADS_NETWORK", "evidence_page": 6},
    {"item_code": "ADS_REDIRECT", "evidence_page": 6},
    {"item_code": "ACT_TICKET", "evidence_page": 8, "ref_id": "HS-2291-XYZ"}
  ],
  "cluster_claim": [
    "slot123-login.com", "slot123-rtp.net", "hoki123-slot.com",
    "gacor88-slot.net", "slot123-apk.com"
  ],
  "tools_used": ["curl", "crt.sh", "urlscan.io", "Google Ad Library"],
  "ai_used": ["deepseek/deepseek-v4.1-flash:uncensored via Netra (api.netraruntime.com)"],
  "contact": "ketua@example.com"
}
```

### Example Dossier Page-by-Page Breakdown

| Page | Contents |
|---|---|
| 1 | Cover: ID, team, seed, category, found time 14:20 and submit time 15:02 WIB, summary, claims & points table, integrity statement (including how DeepSeek was used) |
| 2 | Verbatim `claims.json` block |
| 3 | `curl -sSI`, `dig A/NS`, WHOIS, IP/ASN/registrar/origin table, urlscan permalink, main-page screenshot with URL and timestamp; gambling elements (keywords, RTP, deposit/WD, *pasaran*) |
| 4 | 12-domain cluster table (favicon mmh3, tracker ID, signal class), certificate SANs, NS pair, origin IP, APK, methodological caveat, `/link-alternatif` screenshot |
| 5 | Payment table from `/deposit` (bank, e-wallet, QRIS NMID, VA), deposit screenshot, VA prefix analysis |
| 6 | GA/GTM/AdSense/Meta Pixel/affiliate, 3-hop ad redirect chain, Network screenshot, footer legal claims |
| 8 | Abuse report table (hosting, registrar, Cloudflare) with `ref_id`, ticket screenshots, effect status at submit time (index baseline, DNS, Play Store), closing |

*(In the original handbook dummy, page 7 documented `.env`/`.git`/log checks for `DEEP_*` items, which are not used on `imphnen.dev`.)*
