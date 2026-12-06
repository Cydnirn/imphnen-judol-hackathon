# Gate verification — 2026-12-04

Run before the submit window, against fixtures only. No real target exists yet, so
nothing here says a real submission passes; it says the tooling detects what it claims
to detect and the regression fixture is clean.

## What was run

| Command | Result | Meaning |
|---|---|---|
| `make verify` | exit 0 | secrets clean, validator still strict, fixture passes |
| `gitleaks detect --no-git --redact` | exit 0, "no leaks found" (330 KB scanned) | G6 on the working tree |
| `git ls-files` | empty — the repository has no commits | no tracked `.env` is possible yet, and nothing is proven about history |
| validator on `docs/contoh-*` | **17 pass, 2 warn, 2 fail** | the committee's dummy is caught, as designed |
| validator on `submissions/_SAMPLE` | **19 pass, 1 warn, 0 fail** | the regression fixture is clean; the warn is the 32→20 score line |
| `build_dossier.py --submission submissions/_SAMPLE` | 13 sections → 13 pages, verdict OK | page N holds section N |
| `build_dossier.py` with one oversized section | 22 pages for 12 blocks, **exit 1** | page drift is a build failure, not a silent shift |
| `build_dossier.py` with `<!--pagebreak-->` | page count back in step | the documented fix works |
| `run_gates.py --submission submissions/_SAMPLE --prepare` | OVERALL WARN, exit 0 | G6/G0/G2/G3/G4/G5/G7 pass; G1 and the missing usage log are honest WARNs |
| `capture_evidence.py --submission TEST-01 --domain example.com` | 5 artefacts + manifest | headers, DNS, WHOIS, body, screenshot with caption strip |
| caption strip, read back from the PNG | `https://example.com/ | 2026-12-04T20:49:47+0700 | body sha256 25ddf2c8…` | URL and instant survive outside the page |
| `netra_client.py` throttle, mocked clock | 30 in-window → 60.0 s sleep; 29 → none; expired → none | the ceiling holds before the request leaves |
| `netra_client.py` with a mocked 429 | retried once, returned text | backoff works |
| `netra_client.py` log inspection | key absent; 8-hex SHA-256 prefix present | no key material on disk |
| `GET https://api.netra.sh/v1/models` | `deepseek/deepseek-v4.1-flash:uncensored`, 1 048 576 ctx, 131 072 max output | the model id in the handbook exists |
| `quota_ledger.py` cooldown/update/cluster/60-cap paths | see below | each limit refuses with the handbook clause named |

## The dummy pair's two failures, re-derived

`docs/contoh-submission.pdf` has 8 physical pages. Re-extracting each page's section
heading from the rendered text gives:

| Page | Section heading found | Claims the dummy points here |
|---|---|---|
| 1 | cover | — |
| 2 | 1. Blok klaim terstruktur | — |
| 3 | 2. Bukti situs aktif · 3. Elemen judi daring | `EVID_BASIC` (3) ✔ |
| 4 | 4. Klaster operator | `LINK_ALT` 4 ✔ · `KLASTER_SIG2`/`KLASTER_3` say 5 ✘ |
| 5 | 5. Instrumen pembayaran | `PAY_BANK`/`PAY_QRIS`/`PAY_VA` say 6 ✘ |
| 6 | 6. Jaringan iklan · 7. Rantai pengalihan · 8. Klaim legal | `ADS_NETWORK`/`ADS_REDIRECT` say 7 ✘ |
| 7 | 9. Pemeriksaan lebih dalam | `DEEP_ENV` says 8 ✘ |
| 8 | 10. Laporan · 11. Status efek · 12. Catatan penutup | `ACT_TICKET` says **9** ✘ |

Two distinct defects: every reference from `KLASTER_SIG2` onward is one page too high
(the dummy's page numbering includes a section that its own PDF does not have as a
separate page), and `ACT_TICKET` points past the end of the file. A claim pointing
outside the PDF is `HB §9.1 no. 4` territory — "mengklaim item tanpa halaman bukti yang
benar-benar mendukung".

## Injected defects — does the validator catch them?

Ten mutations of the clean fixture, each run through the full gate set:

| Mutation | Caught by | Level |
|---|---|---|
| `ai_used` emptied | G3 `ai_used` | FAIL |
| model id replaced with a generic name | G3 `ai_used:model` | FAIL |
| `seed_domain` = `WWW.Slot123.xyz/login` | G0 `seed_domain` (uppercase, www, path) | FAIL |
| `category_claim` = `judi` | G0 `category_claim` | FAIL |
| `found_at` four days old | G0 `found_at` (24 h limit) | FAIL |
| `found_at` without a UTC offset | G0 `found_at` (ISO 8601) | FAIL |
| unknown `item_code` `PAY_BONUS` | G0 `claims:item_code` ("not in Lampiran A") | FAIL |
| point-5 item with no valid 1–4 item | G2 `point 5 gate` | FAIL |
| `JURI` items with no `AUTO` item | G2 `JURI gate` | FAIL |
| three subdomains of one domain as a cluster | G2 `cluster size` (2 distinct, `KLASTER_3` needs 3) | FAIL |
| `KLASTER_10` with five domains | G2 `cluster size` (5 distinct, needs 10) | FAIL |

Every one produced a non-zero exit with a readable reason. The `eTLD+1` case is caught
twice — a WARN naming the repeated registered domain, then a FAIL because the claim
sizes no longer hold after dedup — which is the intended pairing: the warn explains,
the fail refuses.

## What is *not* proven

- **No live seed has been captured.** `capture_evidence.py` has met `example.com` only.
  A Cloudflare JS interstitial is the case most likely to yield a screenshot without a
  usable page, which is why the caption strip carries URL and instant independently.
- **No live Netra completion.** A fake key returns `HTTP 403 error code: 1010`, so the
  first real `ask` is the first real proof. The model id and context window were read
  from the live `/v1/models`.
- **`usage rpm` against the real endpoint** has not run; the throttle was proven with a
  mocked clock, which tests the logic, not the provider's counter.
- **No real submission has passed G0–G7.** P0 is closed against fixtures. The first
  `DOS-02` run on a real cluster is the real test.
