# Contracts — what may be claimed, and in which shape

> `docs/handbook-hackathon-303.md` is the official rulebook. This file turns it
> into the exact shapes and the exact numbers an agent implements against.
> **When this file and the handbook disagree, the handbook wins** — then this file
> is fixed in the same change. Every clause below cites its handbook section, so
> the citation can be checked rather than trusted.

---

## 1. Authoritative hierarchy

Read top to bottom; the first source that speaks wins.

| Rank | Source | Scope | Notes |
|---|---|---|---|
| 1 | **Live `imphnen.dev` portal rules (`CONTEXT.md`)** | accepted `item_code`s (no `DEEP_*`), Netra endpoint (`api.netraruntime.com/v1`), victim PII redaction | Overrides Handbook v1.0 wherever the live submission portal enforces stricter/different rules (`AGENTS.md` §2.1) |
| 2 | **`docs/handbook-hackathon-303.md`** (Peserta v1.0, 3 Dec 2026) | scoring, prohibitions, schedule, file limits | Authoritative for all scoring/audit rules not superseded by live portal acceptance rules |
| 3 | **Official email (team leader) + WhatsApp peserta group** | *amendments*, audit correspondence, deadline relief | Official committee announcements and 2×24 h audit communication. A private message to a juror is not a channel (§9.2 no. 15) |
| 4 | `docs/contoh-submission.md` / `.pdf` / `contoh-claims.json` | *format* only | "Pakai itu sebagai gambaran format, bukan sebagai pembatas gaya." The dossier is a dummy with real defects (`CONTRACTS.md` §9.1, §9.2); `contoh-claims.json` is the canonical **schema** (Lampiran B) |
| 5 | This file, `AGENTS.md`, `docs/agents/*` | internal working rules | Never overrides 1–3. A rank-4 format model never overrides a rank-2 rule |

Three consequences that shape everything downstream:

1. **The provisional score is not the score.** It is produced by an automated
   pipeline during the 24 hours, is indicative, and can fall after audit (§6.2).
   An agent optimising for the scoreboard is optimising for the wrong signal.
2. **Reproducibility beats eloquence.** "Klaim yang tidak bisa direproduksi tidak
   akan bertahan, sekalipun terlihat meyakinkan di PDF" (§6.3). A plain claim that
   the committee can re-derive scores; a beautiful claim it cannot re-derive is
   corrected or voided.
3. **The committee re-fetches everything itself** (§6.3, §5.4). Raw HTML, headers,
   IP/ASN, DNS, favicon, certificates and tracker IDs are re-obtained server-side.
   The PDF carries the *claim and its support*, not a dump.

## 2. The submission unit

One submission = **one seed domain** + `claims.json` + one dossier PDF (§5).

| Field | Rule | Source |
|---|---|---|
| `seed_domain` | one domain, lowercase, no `www`, no path, no port | §5.1 |
| `category_claim` | `judol` \| `penipuan` \| `ilegal_lain` \| `tidak_yakin` | §5.1 |
| `found_at` | ISO 8601 **with offset**; may not be more than 24 h before submit | §5.1 |
| `claims` | array of `item_code` + `evidence_page` | §5.1, Lampiran A |
| `dossier.pdf` | one PDF, text layer required, ≤ 25 MB | §5.2 |
| anything else | not accepted as a separate file — "Lampiran lain tidak ada. Semua bukti masuk PDF" | §5.2 |

## 3. `claims.json` — exact schema

### 3.1 Shape

Canonical example is `docs/contoh-claims.json` (Lampiran B). Keys, in that order:

```json
{
  "submission_id": "SUB-000123",
  "team": "Garuda Null",
  "seed_domain": "contoh-slot123.xyz",
  "category_claim": "judol",
  "found_at": "2026-12-05T14:20:00+07:00",
  "claims": [
    { "item_code": "EVID_BASIC", "evidence_page": 3 },
    { "item_code": "ACT_TICKET", "evidence_page": 9, "ref_id": "HS-2291-XYZ" }
  ],
  "cluster_claim": ["slot123-login.com", "slot123-rtp.net", "hoki123-slot.com"],
  "tools_used": ["curl", "crt.sh", "urlscan.io", "Google Ad Library"],
  "ai_used": ["deepseek/deepseek-v4.1-flash:uncensored via Netra (api.netraruntime.com)"],
  "contact": "ketua@example.com"
}
```

### 3.2 Field rules

| Key | Type | Required by | Rule | Failure mode |
|---|---|---|---|---|
| `submission_id` | string | Lampiran B shape; assigned by the dashboard | Copy verbatim from the dashboard. Never invent one. | mismatched id → the dossier and the JSON describe different submissions |
| `team` | string | Lampiran B | Team name as registered; the lead's email is the account identity (§2) | — |
| `seed_domain` | string | §5.1 | bare host: `^[a-z0-9-]+(\.[a-z0-9-]+)+$`, no `www.`, no `/`, no `:port` | [KOREKSI] at best, rejected at worst |
| `category_claim` | enum | §5.1 | one of four values; the committee decides the final category (§13.10) | forcing a category to chase points is explicitly discouraged |
| `found_at` | string | §5.1 | RFC 3339 with offset (`+07:00`), not more than 24 h old at submit | stale timestamp invalidates the point of `found_at` |
| `claims` | array | §5.1 | ≥1 object; `item_code` must exist in Lampiran A verbatim ("Kode yang tidak dikenali tidak dinilai") | unknown code scores 0 |
| `claims[].evidence_page` | integer ≥1 | §5.1 | 1-based page in the **physical** PDF | pointing at the wrong page = "mengklaim item tanpa halaman bukti yang benar-benar mendukung" → [KOREKSI], repeated → [DQ] (§9.1 no. 4) |
| `claims[].ref_id` | string | Lampiran B example | ticket / complaint / case number, **exactly** as printed by the receiving party | "Nomor tiket/aplikasi ditulis persis seperti di situs asalnya" (Lampiran C); a fabricated number is [DQ] (§9.1 no. 5) |
| `cluster_claim` | array of strings | Lampiran B; needed for every `KLASTER_*` claim | bare hosts, no duplicates after eTLD+1 grouping | double-counting a registered domain inflates cluster size → corrected at audit |
| `tools_used` | array of strings | §7.3 (Top 20) | every tool actually used, with the model and what it did | incomplete list blocks prize disbursement for the top 3 |
| `ai_used` | array of strings | **§4.2 — mandatory** | must name the model **and** the Netra channel | "Submission dinyatakan tidak lengkap jika tidak menunjukkan jejak penggunaan AI" |
| `contact` | string | Lampiran B | team lead's email; the only address the committee writes to (§7.2) | mismatched contact risks a missed 2×24 h audit window → [DQ] |

### 3.3 Normalisation

Applied to `seed_domain` and every member of `cluster_claim`, in this order:

1. lowercase;
2. strip a leading `http://` / `https://` and any `www.`;
3. cut at the first `/`, `?`, `#`, or `:`;
4. strip leading/trailing dots;
5. IDN labels → A-label (punycode). *Team convention, not a handbook rule:* the
   committee's re-fetch cannot be assumed to resolve U-labels, so the punycode
   form is what gets claimed and the U-label appears once in the dossier prose.

`https://WWW.Slot123.xyz/login?a=1` → `slot123.xyz`. Any residual difference after
step 4 is a defect, and `scripts/validate_submission.py` reports it as
`seed_domain: normalizes to '…'`.

### 3.4 eTLD+1 grouping (anti-subdomain-farming)

A cluster's size is counted in **registered domains**, not hosts. Subdomains of the
seed beyond the first are worth confirmation credit only (§13.6, §9.2 no. 12). The
validator groups by eTLD+1 using the two-label suffix list in
`scripts/validate_submission.py` (`co.id`, `my.id`, `web.id`, `ac.id`, …).

| Input | eTLD+1 | Counted as |
|---|---|---|
| `a.slot123.xyz`, `b.slot123.xyz` | `slot123.xyz` | one domain |
| `slot123.co.id`, `promo.slot123.co.id` | `slot123.co.id` | one domain |
| `slot123-login.com` | `slot123-login.com` | its own domain |

## 4. Lampiran A — the live `item_code` catalogue (30 codes)

Derived from `docs/handbook-hackathon-303.md` Lampiran A and filtered to the **30
codes accepted by `imphnen.dev`** (`CONTEXT.md`). All 10 `DEEP_*` codes from
Lampiran A.3 are **excluded** because the submission portal accepts public-page
evidence only. Points are on the 1–5 scale of §6.1. `AUTO` = machine-decidable,
`SEMI` = machine plus sampling, `JURI` = human assessment required (§6.4). A code
that is not in this table does not exist and scores nothing.

### 4.1 Bukti dasar

| item_code | Poin | Kelas | Dasar klaim |
|---|---|---|---|
| EVID_BASIC | 1 | AUTO | Domain aktif, screenshot ber-timestamp, ringkasan |
| EVID_ACTIVE | 1 | AUTO | Bukti aktif saat diperiksa: header, IP, ASN, permalink arsip |
| EVID_KEYWORD | 1 | AUTO | Elemen judol terverifikasi: kata kunci, RTP, deposit/WD, bonus, pasaran |
| EVID_FINGERPRINT | 1 | AUTO | Framework, tema/vendor, hosting, registrar, CDN |
| LINK_ALT | 2 | AUTO | Halaman link alternatif dengan ≥2 mirror |

### 4.2 Klaster

| item_code | Poin | Kelas | Dasar klaim |
|---|---|---|---|
| KLASTER_SIG1 | 1 | AUTO | Satu sinyal klaster (favicon/tracker/cert/APK/infra/pola seri) |
| KLASTER_SIG2 | 2 | AUTO | ≥2 sinyal dari ≥2 kelas independen |
| KLASTER_3 | 3 | AUTO | ≥3 domain dengan ≥2 kelas sinyal, dedup rapi |
| KLASTER_10 | 3 | AUTO | ≥10 domain terverifikasi |
| KLASTER_DOSSIER | 3 | SEMI | Timeline rotasi domain, peta jaringan, arsip lengkap |

### 4.3 Akses lebih dalam (`DEEP_*` — disabled on `imphnen.dev`)

All 10 `DEEP_*` codes (`DEEP_DIRLIST`, `DEEP_SOURCEMAP`, `DEEP_GIT`, `DEEP_LOG`,
`DEEP_ENV`, `DEEP_PMA`, `DEEP_SQL`, `DEEP_SOURCE`, `DEEP_DATA`, `DEEP_WRITE`)
are **not accepted** by `imphnen.dev` (`CONTEXT.md`) and are omitted from the
active catalogue so `scripts/validate_submission.py --catalogue` rejects them.

### 4.4 Uang dan legal

| item_code | Poin | Kelas | Dasar klaim |
|---|---|---|---|
| LEGAL_CLAIM | 2 | AUTO | Klaim lisensi, ToS, badge 18+, kontak resmi didokumentasikan |
| LEGAL_INCONSISTENT | 3 | SEMI | Inkonsistensi klaim terbukti (lisensi palsu, entitas/alamat fiktif) |
| ADS_NETWORK | 3 | AUTO | Ad network / AdSense / Meta ad teridentifikasi |
| ADS_REDIRECT | 3 | AUTO | Rantai redirect iklan ke mirror terdokumentasi (≤5 hop) |
| ADS_AUDIT | 3 | AUTO | Audit pelacak lengkap: GA/GTM/Pixel/affiliate/sponsored |
| ADS_STORE | 3 | AUTO | APK atau Play Store listing teridentifikasi |
| PAY_BANK | 4 | SEMI | Rekening bank deposit: bank, nomor, nama terpampang |
| PAY_EWALLET | 4 | SEMI | E-wallet deposit dan nama terpampang |
| PAY_QRIS | 4 | SEMI | QRIS merchant / NMID |
| PAY_VA | 4 | AUTO | Prefix VA menandakan payment gateway |
| PAY_MAP | 4 | SEMI | Peta pembayaran lengkap: instrumen, PG, minimum, jam |
| PAY_DOSSIER | 4 | JURI | Paket pembayaran siap kirim ke PG atau bank |

### 4.5 Tindakan terverifikasi — milestone, highest wins

| item_code | Poin | Kelas | Dasar klaim |
|---|---|---|---|
| ACT_TICKET | 3 | SEMI | Laporan abuse terkirim dan punya nomor tiket |
| ACT_ADUAN | 3 | SEMI | Aduan Komdigi/TrustPositif terkirim dan punya nomor aduan |
| ACT_ACK | 4 | SEMI | Abuse desk membalas secara resmi |
| ACT_AD | 5 | JURI | Iklan dicabut, app di-remove, atau PG suspend |
| ACT_NXDOMAIN | 5 | AUTO | Domain NXDOMAIN atau 5xx permanen setelah tindakan |
| ACT_BLOCK | 5 | AUTO | Blokir terverifikasi dari jejaring Indonesia |
| ACT_MULTIRAIL | 5 | SEMI | ≥2 jalur tindakan aktif sekaligus |
| ACT_FULL | 5 | JURI | Klaster ≥10 + payment rail + ≥2 takedown + dossier reproducible |

**Class distribution:** 16 AUTO, 11 SEMI, 3 JURI (`PAY_DOSSIER`, `ACT_AD`,
`ACT_FULL`). `scripts/validate_submission.py --catalogue docs/agents/CONTRACTS.md`
asserts that this table and the validator's embedded copy are identical, so a typo
in either is a gate failure rather than a silent scoring error.

### 4.6 Rules that bind specific codes

| Code | Additional condition |
|---|---|
| `KLASTER_SIG1` | one signal class only — *never* sufficient alone for a cluster claim as evidence. `KLASTER_SIG2` is the minimum defensible claim (§6.3 protocol step 4; §8 no. 4 "Wajib lintas kelas sinyal") |
| `KLASTER_3`, `KLASTER_10` | dedup by eTLD+1 first (§3.4); "domain terverifikasi" means each has its own evidence page |
| `PAY_*` | the account/owner name is claimable **because** it is publicly displayed on the deposit page (§12.1) — not because it was obtained from anywhere else |
| `ACT_*` | milestone: the highest one counts, never the sum (§6.1, §A.5 heading) |
| `ACT_BLOCK`, `ACT_NXDOMAIN`, `ACT_AD` | require a documented **baseline** before the action, or the delta cannot be proven (§7.1 no. 4) |

## 5. Scoring, exactly

### 5.1 The arithmetic

```
per submission:
  raw        = Σ points(item_code)                    # set, not list: one per code
  milestone  = max(points of ACT_* claimed, else 0)   # ACT_* never sum
  subtotal   = Σ points(non-ACT) + milestone
  capped     = min(20, subtotal)                      # 20-point cap per cluster

team level:
  cluster_multiplier = 1.0 for clusters 1–4, 0.5 for cluster 5+
  submission_multiplier = 1.0 for the first 60 full-point submissions, 0.5 after
  duplicate_credit = 0.1 × cluster points for a second reporter, capped at 5
```

| Rule | Value | Source |
|---|---|---|
| Points per cluster | capped at **20**, however many items are claimed | §6.1 |
| Clusters at full value | **4**; the 5th and later are ×0.5 | §6.1 |
| Point-5 legitimacy | only if the **same** submission has ≥1 valid 1–4 item | §6.1 |
| `JURI` gate | a `JURI` item is not scored unless the same submission has ≥1 valid `AUTO` item — "Bukti otomatis adalah tiket masuk review" | §6.1 |
| `ACT_*` | highest only, never summed | §6.1, A.5 |
| Duplicate cluster | second reporter and later get 0.1× cluster points, max 5 | §6.1 |
| Full-point submissions | **60** per team; after that scored ×0.5 | §5.3 |
| New submission cooldown | **5 minutes** per team | §5.3 |
| Same-domain resubmit | idempotent: no cooldown cut, no extra points | §5.3, §13.5 |
| Evidence top-up | max **5** updates per submission, no cooldown cut | §5.3 |
| Subdomain farming | subdomains of the same registrable domain → confirmation credit only | §13.6, §9.2 no. 12 |
| Audit population | top **50** provisional scores + wildcards + discretionary slots | §7.1 |

### 5.2 Attribution split

| Points | Go to |
|---|---|
| `KLASTER_*` | the **first** reporter of that cluster |
| `KLASTER_DOSSIER`, `KLASTER_10`, `PAY_*`, `ACT_*` | the **best evidence package** for that cluster, regardless of who reported it first |

§6.1: "Anda tidak bisa menyambar seluruh nilai hanya karena melihat papan skor."
A team that reports a cluster first but documents it thinly loses the dossier and
action points to whoever documents it properly.

### 5.3 Worked example (adapted from the sample dossier)

Claims (live 30-code set, excluding unaccepted `DEEP_ENV`): `EVID_BASIC` 1,
`LINK_ALT` 2, `KLASTER_SIG2` 2, `KLASTER_3` 3, `PAY_BANK` 4, `PAY_QRIS` 4,
`PAY_VA` 4, `ADS_NETWORK` 3, `ADS_REDIRECT` 3, `ACT_TICKET` 3.

```
raw sum          = 29  (32 in original handbook dummy before DEEP_ENV removal)
ACT_* highest    = 3   (one ACT_* claimed; it counts once)
subtotal         = 29
capped (20/cluster) = 20      <- "Total di atas batas cap. Sesuai Handbook
                                 Bagian 6, skor yang berlaku adalah 20."
```

Which is what the sample dossier prints (`Total klaim 32`, `Setelah cap 20`). It
also shows why padding a submission is pointless: once a cluster passes 20, extra
items change nothing but page count.

### 5.4 What an agent must not do with these numbers

- Do not claim points you cannot source a page for. Over-claiming is `[KOREKSI]`
  (§10.4: "klaim poin yang terlalu tinggi … semuanya [KOREKSI], bukan
  diskualifikasi"), so it costs points, not the team — but it also erodes the
  dossier's credibility on every other item.
- Do not compute a team total by adding submissions across a cluster: the 20-point
  cap is per cluster, not per submission.
- Do not treat the provisional scoreboard as an input to prioritisation. §6.2.

## 6. Dossier PDF contract

### 6.1 Hard limits

| Parameter | Limit | Source |
|---|---|---|
| Format | PDF **with a text layer** — not a pure image scan | §5.2 |
| Size | ≤ **25 MB** per submission | §5.2 |
| Count | exactly **1** PDF per submission | §5.2 |
| Other attachments | none — all evidence goes inside the PDF | §5.2 |
| Page count | **unbounded** — "Halaman boleh kurang atau lebih sesuai kebutuhan bukti" (Lampiran D) | Lampiran D |

### 6.2 Lampiran D — the ten sections, and our page numbering

`Lampiran D` recommends a ten-part order. The handbook says the page count is free
("Halaman boleh kurang atau lebih sesuai kebutuhan bukti"); only size is capped.

| Lampiran D § | Section | Must contain |
|---|---|---|
| 1 | Sampul | submission ID, team, seed domain, category, found time, summary, claim table, integrity statement |
| 2 | Blok `claims.json` | the JSON **copied verbatim** — the pipeline compares it against the evidence pages |
| 3 | Bukti aktif | HTTP headers, DNS, WHOIS, archive permalink, main screenshot |
| 4 | Elemen judol | keywords, RTP, deposit/WD, pasaran |
| 5 | Klaster | domain table, signal per class, SAN, APK, **methodological caveat** |
| 6 | Pembayaran | instrument table, deposit-page screenshot |
| 7 | Iklan | ad network, tracker, redirect chain |
| 8 | Metode | which parts of the workflow used Netra AI (Gate G3); `DEEP_*` is omitted |
| 9 | Tindakan | abuse ticket table, complaint numbers, effect status at submit |
| 10 | Penutup dan kontak | closing statement, contact |

**Two numberings exist and they are one apart.** `Lampiran D` counts the cover as
section 1. Our builder (`scripts/build_dossier.py`) leaves the cover unnumbered and
starts numbering at the `claims.json` block, which is what every fixture and the
validator's `SECTION_FOR` table assume:

| Scheme | Cover | claims block | active | judol | cluster | payment | ads | deeper | action | closing |
|---|---|---|---|---|---|---|---|---|---|---|
| **A — Lampiran D literal** | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 |
| **B — builder, fixtures, `SECTION_FOR`** | unnumbered | 1 | 2 | 3 | 4 | 5 | 6 | 7/8 | 9 | 10 |

**Use scheme B.** It is what `submissions/_SAMPLE`, `build_dossier.py` and the G4
map agree on, and it is what the regression fixture is verified against. If a
dossier is numbered scheme A instead, G4 does not pass clean: every claim whose
target page then carries the previous section's tail falls through to the
continuation rule and comes back as a **WARN** ("confirm the evidence is on the
upper part"), so six or seven human sign-offs appear where there should be none.
Measured on the fixture renumbered to scheme A: 17 pass / 2 warn / 0 fail, versus
19 pass / 1 warn / 0 fail for scheme B. Nothing is falsely rejected, but the
mapping stops being self-proving. Pin the scheme in `claims.json`'s page numbers,
not in prose.

### 6.3 Screenshot rules

| Rule | Source |
|---|---|
| The **URL and the time** must be visible in the image | §8 no. 1, Lampiran C |
| Unedited. No DevTools DOM modification presented as site content | §9.1 no. 1 → [KOREKSI], item voided |
| A Google **search-results** page is not a site screenshot | §9.1 no. 2 → [KOREKSI] |
| The same screenshot may not be reused for a different domain | §9.1 no. 3 → [KOREKSI], visual points dropped |
| One PDF may not be reused across submissions without adaptation | §9.1 no. 7 → [KOREKSI] |

`scripts/capture_evidence.py` burns `URL | ISO-8601 timestamp | body sha256` into a
caption strip **below** the rendered viewport — never into the page — and hashes
every artifact into `evidence/manifest.json`, so "unedited" is a checkable hash
rather than an assertion. `--check-reuse` fails if any artifact is byte-identical
to one in another submission directory.

### 6.4 Integrity statement (section 1 and 10)

Both must exist, and both must be true. The sample dossier's wording, adapted:

- every artefact was taken directly from the site, unedited;
- no DOM element was modified while capturing;
- personal data included is limited to what the site itself publishes (deposit-page
  account holder names);
- DeepSeek Uncensored via Netra (`api.netraruntime.com`) was used for *this* list
  of tasks, and every claim was verified manually against the raw HTTP response;
- all evidence was collected passively from public pages only (no writes, no `DEEP_*`).

Deleting or hiding part of the dossier after submission to look better is
`[KOREKSI]` (§9.2 no. 13).

### 6.5 Page mapping

`evidence_page` is a **physical** page number. Two mechanisms keep it honest:

1. `scripts/build_dossier.py` emits one section per page, prints `Halaman N / M`,
   writes `dossier.page-map.json`, and **fails** if the rendered page count differs
   from the block count — an overflowed section shifts every later reference.
2. `scripts/validate_submission.py` detects the section heading on each page and
   refuses a claim whose page carries a different section. A page that holds the
   tail of section N and the head of N+1 is reported as a WARN, because only a
   human can confirm where on the page the evidence sits.

## 7. Netra AI contract

| Item | Value | Source |
|---|---|---|
| Base URL | `https://api.netraruntime.com/v1` (OpenAI-compatible) | `CONTEXT.md` (live-tested) |
| Model id | `deepseek/deepseek-v4.1-flash:uncensored` | §4.1; confirmed in `GET /v1/models` |
| Rate limit | **30 RPM** per key; excess answers `429`, no penalty, retry after a pause | §4.1, §13.3 |
| Key | one per team, issued to the lead's email, visible in the imphnen dashboard | §4.1 |
| Key lifetime | 5 Dec 00:00 – 6 Dec 00:00 WIB (active from opening until submit close) | `CONTEXT.md` |
| Retention | **zero data retention** — prompts and responses are not stored by the provider | §4.1, §13.4 |
| Metering | usage is recorded by the committee for audit and survey | §4.1 |

### 7.1 Mandatory usage proof — pick one, preferably both

1. the key's usage log in the imphnen dashboard, **or**
2. `ai_used` in `claims.json` naming model and channel, **plus** a short
   "Metode" note in the dossier saying which parts were done with AI.

Both evidence paths are accepted; neither is optional in aggregate. A submission
with no AI trace is *incomplete*, not merely unpenalised (§4.2).

### 7.2 What AI is good for here

Valued uses named by the handbook (§4.2): generating search-keyword variants,
classifying page categories, extracting payment fields from dirty HTML,
summarising and translating, grouping domain patterns.

### 7.3 What AI may not do

| Prohibition | Consequence | Source |
|---|---|---|
| Sharing the key outside the team, including a public repo or an open WhatsApp group | [DQ] | §4.3 no. 1, §9.2 no. 9 |
| Letting AI decide the final score / conclusion without verification | [KOREKSI] | §4.3 no. 2, §9.2 no. 10 |
| "Menyalahkan AI saat bukti lemah" — "Model bilang judol" is not evidence | [KOREKSI] | §9.2 no. 14 |

"AI yang 'uncensored' tidak berarti AI yang akurat" (§4.3). The client in
`scripts/netra_client.py` enforces the 30 RPM ceiling locally, retries 429/5xx with
backoff, and appends one JSONL row per call (timestamp, tag, model, token counts,
8-hex SHA-256 prefix of the key) so `usage log` can produce the Top-20 tools
account without ever holding the key in a log file.

## 8. Lampiran C — the twelve pre-submit checks, mapped to gates

The handbook's checklist is the acceptance list. Each item is owned by exactly one
gate so that "gate green" and "checklist done" mean the same thing.

| # | Lampiran C item (verbatim) | Gate | Mechanical? |
|---|---|---|---|
| 1 | Domain sudah dinormalisasi (tanpa www, tanpa path, huruf kecil) | **G0** | yes — `validate_submission.py` |
| 2 | `found_at` benar dan berada dalam 24 jam terakhir | **G0** | yes |
| 3 | Situs masih aktif saat saya submit | **G1** | no — re-fetch and read |
| 4 | Saya sudah memakai DeepSeek Uncensored dan mencatatnya di `ai_used` | **G3** | yes (presence) / human (substance) |
| 5 | Setiap `item_code` punya halaman bukti yang benar-benar mendukung | **G1** | partly — `evidence_page` range and section (G0/G4) are mechanical; "supports it" is not |
| 6 | Klaster dibentuk dari ≥2 kelas sinyal, bukan hanya NS pair atau IP | **G2** | partly — size and dedup yes, independence by reading |
| 7 | Subdomain sudah dikelompokkan ke domain terdaftar, tidak dihitung berkali-kali | **G2** | yes — eTLD+1 grouping |
| 8 | Tidak ada NIK, nomor HP, atau kredensial mentah di dossier | **G5** | yes — redact victim/user PII & credentials (`CONTEXT.md`) |
| 9 | Screenshot menampilkan URL dan waktu, tidak diedit | **G4** | partly — hashes yes, "unedited" by inspection |
| 10 | Bukti hanya dari halaman publik (tanpa `DEEP_*` / tanpa write ke target) | **G5** | yes — `DEEP_*` excluded from live catalogue |
| 11 | PDF ≤25 MB dan punya text layer | **G4** | yes |
| 12 | Nomor tiket/aplikasi ditulis persis seperti di situs asalnya | **G0** | no — compare character by character |

Note item 8: resolved in favor of `CONTEXT.md` and Lampiran C #8 — victim/user
PII and raw credentials are **redacted** (see §9.1).

Two gates are ours, not Lampiran C's, and they still block a submission:

| Gate | What it adds beyond the checklist | Why it is not optional |
|---|---|---|
| **G6** secrets & Netra key hygiene | no key in git, the PDF text, screenshot metadata, or `claims.json`; only `.env.example` tracked, empty | a leaked key is a team-level `[DQ]` (HB §4.3 no. 1, §9.2 no. 9). Nothing in Lampiran C would catch it |
| **G7** archival & quota | evidence archived read-only and re-hashable after submit; ledger shows cooldown respected, ≤5 updates, full-point count and cluster slot | the auditor re-fetches and compares against a baseline (HB §6.3 no. 6, §7.1 no. 4); a deleted or drifted archive destroys that comparison, and deleting evidence after submit is `[KOREKSI]` (§9.2 no. 13) |

So the twelve checklist items discharge G0–G5; G6 and G7 are the two conditions the
handbook imposes elsewhere and this team enforces at the same moment.

## 9. Open conflicts between sources

Both are recorded here because an agent must not silently pick a side.

### 9.1 Privacy: Resolved in favor of redaction (`CONTEXT.md` + Lampiran C #8)

| Source | Says |
|---|---|
| `CONTEXT.md` (live rule) | Public deposit accounts (bank, e-wallet, QRIS/NMID) may be shown; victim/user PII (NIK, personal phone, address, email) and credentials **must be redacted**. |
| Lampiran C #8 | "Tidak ada NIK, nomor HP, atau kredensial mentah di dossier" |
| §9.2 no. 11 | sending sensitive personal data (NIK, victim phone numbers, leaked credentials) *to the dossier or the group* is [KOREKSI] |

**Team policy:** Public deposit-page accounts are kept visible as `PAY_*` evidence.
All victim/user PII (NIK, non-deposit personal phone numbers, home addresses, user
emails) and any raw credentials are **redacted** before dossier compilation.
`scripts/validate_submission.py` flags any NIK-shaped 16-digit run, mobile number
outside a deposit page, or credential-like `key=value` assignment as WARN so a
human verifies redaction before submission. **Never a silent pass.**

### 9.2 The sample dossier's page references are off by one

`docs/contoh-submission.pdf` has **8** physical pages, and its rendered section
headings sit one page earlier than the `claims.json` shipped beside it assumes. Note
the sibling numbering: the dummy's own PDF follows scheme A (cover = 1) yet its page
numbers after the cluster section are still short, so the offset is a defect in the
dummy, not merely a scheme difference. Re-deriving the mapping from the rendered text:

| Claim | `contoh-claims.json` says | Section is on page | Finding |
|---|---|---|---|
| `EVID_BASIC` | 3 | 3 (`2. Bukti situs aktif`) | passes — page holds an allowed section |
| `LINK_ALT` | 4 | 4 (`4. Klaster operator`) | passes — page holds an allowed section |
| `KLASTER_SIG2`, `KLASTER_3` | 5 | 4 | one page late |
| `PAY_BANK`, `PAY_QRIS`, `PAY_VA` | 6 | 5 | one page late |
| `ADS_NETWORK`, `ADS_REDIRECT` | 7 | 6 | one page late |
| `DEEP_ENV` | 8 | 7 | one page late |
| `ACT_TICKET` | 9 | 8 | **outside the PDF** |

The validator's verdict, replayed at `--now 2026-12-05T15:02:00+07:00`, is
**17 pass / 2 warn / 2 fail**: `G0 claims:evidence_page` fails on
`ACT_TICKET -> 9` (the PDF has 8 pages) and `G4 page mapping` fails on
`ADS_NETWORK`/`ADS_REDIRECT -> 7`, while six claims come back as boundary WARNs.
`make dummy` treats that as success — a validator that passed this file would be the
actual problem.

The dummy is a *format* reference (rank 4 in §1), so this does not license the same
error. It is exactly the class of defect that "mengklaim item tanpa halaman bukti
yang benar-benar mendukung" covers (§9.1 no. 4), and the reason `build_dossier.py`
fails the build instead of renumbering. Also note the sample's own admission that its
`cluster_claim` lists 5 of 12 domains "karena keterbatasan ruang dokumen" — a JSON
claim the PDF does not fully support. Do not copy that pattern: either every cluster
member has its own evidence page, or the cluster is smaller.

## 10. Anti-patterns that break this contract

| Anti-pattern | Why it fails |
|---|---|
| A cluster built on NS pair or shared IP alone | "sinyal lemah tidak diterima sebagai bukti tunggal" (§6.3 step 4) |
| Counting `a.example.xyz`, `b.example.xyz`, `c.example.xyz` as three domains | eTLD+1 dedup; confirmation credit at best (§13.6) |
| Claiming `ACT_AD` / `ACT_BLOCK` without a recorded baseline | the delta is unprovable (§7.1 no. 4) |
| Claiming `KLASTER_10` with 10 rows but only 3 evidence pages | "domain terverifikasi" per domain |
| Padding past the 20-point cap to look thorough | cap is fixed; padding only adds pages that must survive audit |
| One dossier PDF reused across submissions with a find-and-replace domain | [KOREKSI] (§9.1 no. 7) |
| A `ref_id` typed from memory instead of copied from the confirmation page | [DQ] if fabricated (§9.1 no. 5) |
| Reporting dead/parked/non-gambling domains in bulk to raise volume | −2 per finding, 3× → [DQ] (§9.1 no. 6) |
| Letting the model write the category conclusion | [KOREKSI] (§9.2 no. 10, 14) |

---

## 11. Compiled crawl dataset contract (`osint_crawl_dataset.csv`)

Stage 4 (`scripts/crawler/dataset_compiler.py`) emits one row per registrable domain (`etld1`) in `state/osint_crawl_dataset.csv` and a cluster-readiness summary in `state/osint_crawl_summary.json` (see `docs/agents/CRAWLER.md` and `ADR-008`). Currently on `main`, `dataset_compiler.COLUMNS` emits the base 23 columns (`domain` through `evidence_dir`); the SearXNG provenance and 5 `tech_*` columns below are **proposed under `ADR-008`** (`docs/superpowers/plans/2026-12-06-searxng-crawler-todo.md`):

- **Seed provenance:** `seed_source` distinguishes manual lists, `crt.sh`, Netra expansion, and *(planned, ADR-008)* `searxng` (brand-to-domain queries from `datasets/judol_sites_unique.txt`). SearXNG hits are Stage-1 hypotheses only and never satisfy Gate G1 on their own (§9.1 no. 2).
- **Passive techstack columns *(planned, ADR-008)*:** Alongside `server_header`, the compiled dataset will include `tech_webserver` (scalar), `tech_cdn_waf`, `tech_language`, `tech_framework`, and `tech_cms` (`;`-delimited lists). Values are extracted offline from already-captured passive `GET`/`HEAD` headers and raw HTML—never via active probing (`AGENTS.md §2 no. 7`)—and are left empty when absent.
- **Cluster validity:** Techstack columns aid triage (`REC-03`), but a cluster still requires **≥2 independent signal classes** (`ADR-003`).
