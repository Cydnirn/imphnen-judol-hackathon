#!/usr/bin/env python3
"""Unit tests for scripts/crawler/signal_extractor.py (Stage 3).

Run from the repository root:

    python3 -m unittest scripts/tests/test_signal_extractor.py

The suite is fully offline: every HTML/WHOIS/DNS fixture is a literal below or
a file written into ``tempfile.TemporaryDirectory()``. Nothing here opens a
socket, which is the property Stage 3 itself must hold (AGENTS.md §2 no. 2).
"""

from __future__ import annotations

import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

CRAWLER_DIR = Path(__file__).resolve().parent.parent / "crawler"
if str(CRAWLER_DIR) not in sys.path:
    sys.path.insert(0, str(CRAWLER_DIR))

import signal_extractor as se  # noqa: E402


# --------------------------------------------------------------------------- #
# Fixtures
# --------------------------------------------------------------------------- #
# Fixtures are parsed as text by the extractor and never loaded by a browser,
# so the <script src> tags carry no SRI: there is nothing to execute.
PAGE_JUDOL = """<!DOCTYPE html>
<html lang="id">
<head>
  <meta charset="utf-8">
  <title>
     Situs   Slot Gacor   Terpercaya &amp; Maxwin 2026
  </title>
  <script async src="https://www.googletagmanager.com/gtag/js?id=G-ABCD1234X"></script>
  <script>
    window.dataLayer = window.dataLayer || [];
    var gtmId = "GTM-AB12CD3";
    var legacy = "UA-123456789-1";
    fbq('init', '987654321012345');
  </script>
  <script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=ca-pub-1234567890123456"></script>
</head>
<body>
  <h1>Daftar Slot Gacor Hari Ini</h1>
  <p>Judi <b>online</b> dengan RTP Live tinggi, deposit pulsa tanpa potongan,
     dan link alternatif resmi.</p>
  <p>Kami juga menyediakan scatter, maxwin, dan bocoran RTP.</p>
</body>
</html>
"""

PAGE_CLEAN = """<html><head><title>Toko Sembako Online</title></head>
<body><p>Belanja kebutuhan harian.</p></body></html>
"""

WHOIS_TYPICAL = """# captured_at: 2026-12-04T21:00:00+0700
# exit: 0

Domain Name: SLOT88.XYZ
Registrar WHOIS Server: whois.nic.xyz
Registrar URL: https://www.namecheap.com
Registrar: NameCheap, Inc.
Creation Date: 2021-04-05T10:22:31.0Z
Registry Expiry Date: 2027-04-05T10:22:31.0Z
Registrant Country: ID
Name Server: NS1.CLOUDFLARE.COM
Name Server: NS2.CLOUDFLARE.COM
"""

WHOIS_REDACTED = """Domain Name: hidden.my.id
Registrar: REDACTED FOR PRIVACY
Registrar WHOIS Server: whois.resellercamp.com
Creation Date: 05-apr-2019
"""

WHOIS_EU_DOTS = """Domain: toto4d.example
Registrar: Gandi SAS
Registrar URL: https://www.gandi.net
Created On: 2016.11.28
"""

DNS_TYPICAL = """# captured_at: 2026-12-04T21:00:00+0700
# domain: slot88.xyz

$ dig +short A slot88.xyz
104.21.12.34
172.67.45.67
$ dig +short AAAA slot88.xyz
(empty)
$ dig +short CNAME slot88.xyz
(empty)
$ dig +short NS slot88.xyz
ns1.cloudflare.com.
ns2.cloudflare.com.
$ dig +short MX slot88.xyz
(empty)
$ dig +short TXT slot88.xyz
"v=spf1 include:_spf.example.com ~all"
"""


def write_evidence(directory: str, *, page: str | None = PAGE_JUDOL,
                   whois: str | None = WHOIS_TYPICAL, dns: str | None = DNS_TYPICAL) -> str:
    """Materialise an evidence directory; omitted files stay absent on purpose."""
    if page is not None:
        Path(directory, "page.html").write_text(page, encoding="utf-8")
    if whois is not None:
        Path(directory, "whois.txt").write_text(whois, encoding="utf-8")
    if dns is not None:
        Path(directory, "dns.txt").write_text(dns, encoding="utf-8")
    return directory


class TempDirCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.mkdtemp(prefix="sigext-test-")
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def path(self, *parts: str) -> Path:
        return Path(self.tmp, *parts)


# --------------------------------------------------------------------------- #
# Title
# --------------------------------------------------------------------------- #
class TestExtractTitle(unittest.TestCase):
    def test_unescapes_and_collapses_whitespace(self) -> None:
        self.assertEqual(
            se.extract_title(PAGE_JUDOL),
            "Situs Slot Gacor Terpercaya & Maxwin 2026",
        )

    def test_handles_numeric_entities(self) -> None:
        self.assertEqual(se.extract_title("<title>A&#39;B &quot;C&quot;</title>"),
                         "A'B \"C\"")

    def test_tolerates_attributes_and_newlines(self) -> None:
        self.assertEqual(se.extract_title('<title lang="id">\n  Daftar\n  Slot\n</title>'),
                         "Daftar Slot")

    def test_missing_title_is_empty_string(self) -> None:
        self.assertEqual(se.extract_title("<html><body>no head</body></html>"), "")
        self.assertEqual(se.extract_title(""), "")

    def test_inner_tags_are_stripped_not_printed(self) -> None:
        self.assertEqual(se.extract_title("<title>Slot <b>Gacor</b></title>"),
                         "Slot Gacor")


# --------------------------------------------------------------------------- #
# Keywords and evidence quotes
# --------------------------------------------------------------------------- #
class TestKeywordExtraction(unittest.TestCase):
    def test_hits_are_unique_and_lowercase(self) -> None:
        hits, quotes = se.extract_keyword_hits(PAGE_JUDOL)
        self.assertEqual(hits, sorted(hits, key=hits.index))
        self.assertEqual(len(hits), len(set(hits)))
        for hit in hits:
            self.assertEqual(hit, hit.lower())

    def test_expected_terms_found(self) -> None:
        hits, _ = se.extract_keyword_hits(PAGE_JUDOL)
        for expected in ("slot gacor", "daftar slot", "judi online", "rtp live",
                         "maxwin", "deposit pulsa", "link alternatif", "scatter"):
            self.assertIn(expected, hits)

    def test_phrase_broken_by_inline_tag_still_matches(self) -> None:
        # "Judi <b>online</b>" renders as "Judi online"; a tag is a token break.
        hits, _ = se.extract_keyword_hits(PAGE_JUDOL)
        self.assertIn("judi online", hits)

    def test_no_false_positive_on_substring(self) -> None:
        # "toto" must not fire inside "totobet" boundaries are enforced...
        hits, _ = se.extract_keyword_hits(
            "<p>togel88 dan slot88 adalah merek dagang kasino88</p>"
        )
        self.assertIn("togel", hits)
        # ...and "scatter" must not fire inside "scattered".
        hits2, _ = se.extract_keyword_hits("<p>the papers were scattered</p>")
        self.assertNotIn("scatter", hits2)

    def test_no_hits_on_clean_page(self) -> None:
        hits, quotes = se.extract_keyword_hits(PAGE_CLEAN)
        self.assertEqual(hits, [])
        self.assertEqual(quotes, [])

    def test_each_hit_has_a_quote_from_the_raw_html(self) -> None:
        hits, quotes = se.extract_keyword_hits(PAGE_JUDOL)
        self.assertEqual(len(hits), len(quotes))
        for quote in quotes:
            self.assertTrue(quote.strip(), "quote must not be empty")
            probe = quote.replace("\u2026", "").strip()
            self.assertIn(probe, PAGE_JUDOL, f"quote not found in raw HTML: {probe!r}")

    def test_quotes_are_short_enough_for_a_dossier(self) -> None:
        filler = "<div>" + ("kata " * 400) + "maxwin" + (" lagi" * 400) + "</div>"
        hits, quotes = se.extract_keyword_hits(filler)
        self.assertIn("maxwin", hits)
        for quote in quotes:
            self.assertLessEqual(len(quote), 200 + 1)  # +1 for the ellipsis

    def test_tag_spanning_match_produces_balanced_quote(self) -> None:
        markup = "<p>Judi <b>online</b> terpercaya</p>"
        hits, quotes = se.extract_keyword_hits(markup)
        self.assertIn("judi online", hits)
        quote = quotes[hits.index("judi online")]
        self.assertIn("<b>online</b>", quote)

    def test_empty_html_yields_nothing(self) -> None:
        self.assertEqual(se.extract_keyword_hits(""), ([], []))


# --------------------------------------------------------------------------- #
# Trackers
# --------------------------------------------------------------------------- #
class TestTrackerIds(unittest.TestCase):
    def test_extracts_every_supported_provider(self) -> None:
        ids = se.extract_tracker_ids(PAGE_JUDOL)
        self.assertIn("G-ABCD1234X", ids)
        self.assertIn("GTM-AB12CD3", ids)
        self.assertIn("UA-123456789-1", ids)
        self.assertIn("ca-pub-1234567890123456", ids)
        self.assertIn("fbq:987654321012345", ids)

    def test_output_is_sorted_and_unique(self) -> None:
        ids = se.extract_tracker_ids(PAGE_JUDOL)
        self.assertEqual(ids, sorted(ids))
        self.assertEqual(len(ids), len(set(ids)))

    def test_repeated_tags_appear_once(self) -> None:
        markup = "G-AAAA1111 G-AAAA1111 G-AAAA1111"
        self.assertEqual(se.extract_tracker_ids(markup), ["G-AAAA1111"])

    def test_chat_widgets(self) -> None:
        markup = (
            '<script>var __lc = {"license": 12345678};</script>'
            '<script src="https://cdn.livechatinc.com/tracking.js?id=87654321"></script>'
            '<script src="https://embed.tawk.to/5f1a2b3c4d5e6f708192a3b4/default"></script>'
            '<script>CRISP_WEBSITE_ID = "8f2c1d4e-11aa-22bb-33cc-44dd55ee66ff";</script>'
        )
        ids = se.extract_tracker_ids(markup)
        self.assertTrue(any(i.startswith("livechat:") for i in ids), ids)
        self.assertTrue(any(i.startswith("tawk:") for i in ids), ids)
        self.assertTrue(any(i.startswith("crisp:") for i in ids), ids)

    def test_meta_pixel_with_double_quotes(self) -> None:
        markup = """fbq("init", "1234567890123456");"""
        self.assertIn("fbq:1234567890123456", se.extract_tracker_ids(markup))

    def test_clean_page_has_no_trackers(self) -> None:
        self.assertEqual(se.extract_tracker_ids(PAGE_CLEAN), [])

    def test_empty_input(self) -> None:
        self.assertEqual(se.extract_tracker_ids(""), [])


# --------------------------------------------------------------------------- #
# WHOIS
# --------------------------------------------------------------------------- #
class TestWhoisParsing(unittest.TestCase):
    def test_registrar_and_iso_creation_date(self) -> None:
        registrar, created = se.parse_whois(WHOIS_TYPICAL)
        self.assertEqual(registrar, "NameCheap, Inc.")
        # ISO datetime input is normalised to a plain date (registry glue: "05T10").
        self.assertEqual(created, "2021-04-05")

    def test_registrar_whois_server_is_not_the_registrar(self) -> None:
        registrar, _ = se.parse_whois(WHOIS_TYPICAL)
        self.assertNotIn("whois.nic.xyz", registrar or "")

    def test_redacted_fields_yield_none(self) -> None:
        registrar, created = se.parse_whois(WHOIS_REDACTED)
        self.assertIsNone(registrar)
        self.assertEqual(created, "2019-04-05")  # dd-Mon-yyyy is authoritative here

    def test_registrar_url_suffix_is_stripped(self) -> None:
        registrar, _ = se.parse_whois("Registrar: NameSilo, LLC (http://namesilo.com)\n")
        self.assertEqual(registrar, "NameSilo, LLC")

    def test_dotted_date_format(self) -> None:
        _, created = se.parse_whois(WHOIS_EU_DOTS)
        self.assertEqual(created, "2016-11-28")

    def test_sponsoring_registrar_fallback(self) -> None:
        registrar, _ = se.parse_whois("Sponsoring Registrar: PDR Ltd. d/b/a PublicDomainRegistry.com\n")
        self.assertEqual(registrar, "PDR Ltd. d/b/a PublicDomainRegistry.com")

    def test_lowercase_keys(self) -> None:
        registrar, created = se.parse_whois("registrar: Reserved Names\ncreated: 1985-01-01\n")
        self.assertEqual(registrar, "Reserved Names")
        self.assertEqual(created, "1985-01-01")

    def test_no_relevant_fields(self) -> None:
        self.assertEqual(se.parse_whois("Domain Status: clientTransferProhibited\n"),
                         (None, None))
        self.assertEqual(se.parse_whois(""), (None, None))


# --------------------------------------------------------------------------- #
# DNS
# --------------------------------------------------------------------------- #
class TestDnsParsing(unittest.TestCase):
    def test_capture_evidence_format(self) -> None:
        parsed = se.parse_dns(DNS_TYPICAL)
        self.assertEqual(parsed["a"], ["104.21.12.34", "172.67.45.67"])
        self.assertEqual(parsed["ns"], ["ns1.cloudflare.com", "ns2.cloudflare.com"])

    def test_bare_zone_style_lines(self) -> None:
        parsed = se.parse_dns(
            "slot88.xyz. 300 IN A 104.21.12.34\n"
            "slot88.xyz. 3600 IN NS ns1.cloudflare.com.\n"
        )
        self.assertEqual(parsed["a"], ["104.21.12.34"])
        self.assertEqual(parsed["ns"], ["ns1.cloudflare.com"])

    def test_empty_placeholders_are_ignored(self) -> None:
        parsed = se.parse_dns("$ dig +short A x.xyz\n(empty)\n")
        self.assertEqual(parsed, {"a": [], "ns": [], "cname": []})

    def test_junk_is_rejected(self) -> None:
        parsed = se.parse_dns("$ dig +short A x.xyz\nnot-an-ip\n")
        self.assertEqual(parsed["a"], [])


# --------------------------------------------------------------------------- #
# Domain helpers
# --------------------------------------------------------------------------- #
class TestDomainHelpers(unittest.TestCase):
    def test_etld1_plain_and_multilabel_suffix(self) -> None:
        self.assertEqual(se.etld1("slot88.xyz"), "slot88.xyz")
        self.assertEqual(se.etld1("www.slot88.xyz"), "slot88.xyz")
        self.assertEqual(se.etld1("slot88.co.id"), "slot88.co.id")
        self.assertEqual(se.etld1("a.b.slot88.co.id"), "slot88.co.id")
        self.assertEqual(se.etld1("a.b.slot88.xyz"), "slot88.xyz")

    def test_normalize_host(self) -> None:
        self.assertEqual(se.normalize_host("HTTPS://WWW.Slot88.XYZ:8443/x?y#z"), "slot88.xyz")
        self.assertEqual(se.normalize_host("*.slot88.xyz"), "slot88.xyz")
        self.assertEqual(se.normalize_host(None), "")

    def test_naming_series_patterns(self) -> None:
        for host in ("slot88.xyz", "gacor777.my.id", "toto4d.com", "toto4d88.com",
                     "88hoki.net", "slot-88.xyz"):
            self.assertTrue(se.looks_like_naming_series(host), host)

    def test_not_a_series(self) -> None:
        for host in ("example.com", "toko-sembako.id", "slotgacor.xyz"):
            self.assertFalse(se.looks_like_naming_series(host), host)


# --------------------------------------------------------------------------- #
# ADR-003 signal classes
# --------------------------------------------------------------------------- #
class TestSignalClasses(unittest.TestCase):
    def test_infrastructure_alone_is_weak_signal_only(self) -> None:
        record = {"domain": "random-name.xyz", "a_records": ["104.21.12.34"]}
        classes = se.compute_signal_classes(record)
        self.assertEqual(classes, ["infrastructure"])
        self.assertTrue(se.is_weak_signal_only(classes))

    def test_ns_records_alone_are_weak_signal_only(self) -> None:
        record = {"domain": "random-name.xyz", "ns_records": ["ns1.cloudflare.com"]}
        self.assertTrue(se.is_weak_signal_only(se.compute_signal_classes(record)))

    def test_no_signals_is_not_weak_signal_only(self) -> None:
        # Nothing matched is a different finding from "only the weak class".
        classes = se.compute_signal_classes({"domain": "example.com"})
        self.assertEqual(classes, [])
        self.assertFalse(se.is_weak_signal_only(classes))

    def test_tracker_lifts_out_of_weak(self) -> None:
        record = {"domain": "random.xyz", "a_records": ["1.1.1.1"],
                  "tracker_ids": ["G-ABCD1234X"]}
        classes = se.compute_signal_classes(record)
        self.assertEqual(classes, ["content_tracker", "infrastructure"])
        self.assertFalse(se.is_weak_signal_only(classes))

    def test_favicon_hash_counts_as_content_tracker(self) -> None:
        record = {"domain": "x.xyz", "favicon_mmh3": "1234567890"}
        self.assertIn("content_tracker", se.compute_signal_classes(record))

    def test_certificate_needs_two_distinct_registrable_domains(self) -> None:
        one = {"domain": "a.xyz", "tls_san_domains": ["a.xyz", "www.a.xyz"]}
        self.assertNotIn("certificate", se.compute_signal_classes(one))
        two = {"domain": "a.xyz", "tls_san_domains": ["a.xyz", "www.a.xyz", "b.xyz"]}
        self.assertIn("certificate", se.compute_signal_classes(two))

    def test_naming_series_alone_is_not_weak(self) -> None:
        classes = se.compute_signal_classes({"domain": "slot88.xyz"})
        self.assertEqual(classes, ["naming_series"])
        self.assertFalse(se.is_weak_signal_only(classes))

    def test_classes_are_sorted(self) -> None:
        record = {
            "domain": "slot88.xyz",
            "a_records": ["1.1.1.1"],
            "tracker_ids": ["G-AAAA1111"],
            "tls_san_domains": ["slot88.xyz", "gacor777.xyz"],
        }
        classes = se.compute_signal_classes(record)
        self.assertEqual(classes, sorted(classes))
        self.assertEqual(classes, ["certificate", "content_tracker",
                                   "infrastructure", "naming_series"])
        self.assertFalse(se.is_weak_signal_only(classes))


# --------------------------------------------------------------------------- #
# Source resolution: evidence_dir files vs inline JSONL fields
# --------------------------------------------------------------------------- #
class TestSourceResolution(TempDirCase):
    def test_reads_page_html_from_evidence_dir(self) -> None:
        evidence = write_evidence(self.tmp)
        record = {"domain": "slot88.xyz", "evidence_dir": evidence,
                  "raw_html": "<title>INLINE.IS.WRONG</title>"}
        enriched = se.enrich_record(record)
        self.assertIn("Slot Gacor", enriched["page_title"])
        self.assertNotIn("INLINE", enriched["page_title"])

    def test_falls_back_to_inline_raw_html(self) -> None:
        evidence = write_evidence(self.tmp, page=None)  # no page.html
        record = {"domain": "slot88.xyz", "evidence_dir": evidence,
                  "raw_html_snippet": "<title>Inline Fallback</title><p>maxwin</p>"}
        enriched = se.enrich_record(record)
        self.assertEqual(enriched["page_title"], "Inline Fallback")
        self.assertIn("maxwin", enriched["keyword_hits"])

    def test_reads_whois_from_evidence_dir_over_inline(self) -> None:
        evidence = write_evidence(self.tmp)
        record = {"domain": "slot88.xyz", "evidence_dir": evidence,
                  "whois_raw": "Registrar: WrongInline\nCreation Date: 1999-01-01\n"}
        enriched = se.enrich_record(record)
        self.assertEqual(enriched["registrar"], "NameCheap, Inc.")
        self.assertEqual(enriched["whois_created"], "2021-04-05")

    def test_falls_back_to_inline_whois(self) -> None:
        evidence = write_evidence(self.tmp, whois=None)
        record = {"domain": "x.xyz", "evidence_dir": evidence,
                  "whois_raw": "Registrar: Inline Registrar\nCreation Date: 2020-02-02\n"}
        enriched = se.enrich_record(record)
        self.assertEqual(enriched["registrar"], "Inline Registrar")
        self.assertEqual(enriched["whois_created"], "2020-02-02")

    def test_dns_file_supplies_infrastructure_class(self) -> None:
        evidence = write_evidence(self.tmp, page=None, whois=None)
        record = {"domain": "slot88.xyz", "evidence_dir": evidence,
                  "a_records": [], "ns_records": []}
        enriched = se.enrich_record(record)
        self.assertIn("infrastructure", enriched["signal_classes"])

    def test_inline_dns_used_when_no_dns_file(self) -> None:
        evidence = write_evidence(self.tmp, page=None, whois=None, dns=None)
        record = {"domain": "slot88.xyz", "evidence_dir": evidence,
                  "a_records": ["104.21.12.34"], "ns_records": ["ns1.cloudflare.com"]}
        enriched = se.enrich_record(record)
        self.assertIn("infrastructure", enriched["signal_classes"])

    def test_missing_evidence_dir_does_not_raise(self) -> None:
        record = {"domain": "slot88.xyz",
                  "evidence_dir": str(self.path("nowhere")),
                  "raw_html": "<title>Only Inline</title>"}
        enriched = se.enrich_record(record)
        self.assertEqual(enriched["page_title"], "Only Inline")

    def test_relative_evidence_dir_resolved_against_input(self) -> None:
        ev = self.path("evidence")
        ev.mkdir()
        write_evidence(str(ev), page="<title>Relative Page</title>")
        record = {"domain": "x.xyz", "evidence_dir": "evidence"}
        input_jsonl = self.path("raw.jsonl")
        input_jsonl.write_text(json.dumps({"domain": "x.xyz"}) + "\n", encoding="utf-8")
        enriched = se.enrich_record(record, input_jsonl)
        self.assertEqual(enriched["page_title"], "Relative Page")

    def test_evidence_dir_omitted_but_jsonl_lives_beside_evidence(self) -> None:
        # Stage 2 may drop a one-domain JSONL straight into the evidence dir.
        write_evidence(self.tmp, page="<title>Beside The JSONL</title>")
        input_jsonl = self.path("raw.jsonl")
        input_jsonl.write_text("{}\n", encoding="utf-8")
        enriched = se.enrich_record({"domain": "x.xyz"}, input_jsonl, single_record=True)
        self.assertEqual(enriched["page_title"], "Beside The JSONL")

    def test_sibling_fallback_off_for_batch_input(self) -> None:
        # In a batch, a shared sibling page.html would be reused evidence
        # (HB §9.1 no. 3), so the fallback must not engage.
        write_evidence(self.tmp, page="<title>Should Not Be Used</title>")
        input_jsonl = self.path("raw.jsonl")
        input_jsonl.write_text("{}\n{}\n", encoding="utf-8")
        enriched = se.enrich_record({"domain": "x.xyz"}, input_jsonl, single_record=False)
        self.assertEqual(enriched["page_title"], "")


# --------------------------------------------------------------------------- #
# Enrichment contract
# --------------------------------------------------------------------------- #
class TestEnrichRecord(TempDirCase):
    def test_preserves_upstream_fields(self) -> None:
        record = {
            "domain": "slot88.xyz",
            "url": "https://slot88.xyz/",
            "source": "recon",
            "http_status": 200,
            "custom_nested": {"a": [1, 2]},
        }
        enriched = se.enrich_record(record)
        for key, value in record.items():
            self.assertEqual(enriched[key], value, key)

    def test_adds_every_extracted_field(self) -> None:
        enriched = se.enrich_record({"domain": "slot88.xyz"})
        for field in se.EXTRACTED_FIELDS:
            self.assertIn(field, enriched, field)

    def test_keyword_count_matches_hits(self) -> None:
        evidence = write_evidence(self.tmp)
        enriched = se.enrich_record({"domain": "slot88.xyz", "evidence_dir": evidence})
        self.assertEqual(enriched["keyword_count"], len(enriched["keyword_hits"]))
        self.assertEqual(enriched["keyword_count"], len(enriched["evidence_quotes"]))

    def test_does_not_mutate_the_input_record(self) -> None:
        record = {"domain": "slot88.xyz"}
        before = dict(record)
        se.enrich_record(record)
        self.assertEqual(record, before)

    def test_dns_file_addresses_are_carried_forward(self) -> None:
        # An `infrastructure` class is only citable if the addresses are in the
        # row; the dossier table and dataset_compiler.py read them from here.
        evidence = str(self.path("ev"))
        Path(evidence).mkdir()
        write_evidence(evidence, page=None, whois=None)
        enriched = se.enrich_record({"domain": "slot88.xyz", "evidence_dir": evidence})
        self.assertEqual(enriched["a_records"], ["104.21.12.34", "172.67.45.67"])
        self.assertEqual(enriched["ns_records"], ["ns1.cloudflare.com", "ns2.cloudflare.com"])

    def test_upstream_addresses_win_over_dns_file(self) -> None:
        evidence = str(self.path("ev"))
        Path(evidence).mkdir()
        write_evidence(evidence, page=None, whois=None)
        enriched = se.enrich_record({"domain": "slot88.xyz", "evidence_dir": evidence,
                                     "a_records": ["9.9.9.9"]})
        self.assertEqual(enriched["a_records"], ["9.9.9.9"])

    def test_emits_etld1_for_the_compiler(self) -> None:
        # dataset_compiler.py reads etld1 as its first spelling for the
        # registrable-domain column, so Stage 3 emits it.
        self.assertEqual(se.enrich_record({"domain": "www.slot88.co.id"})["etld1"],
                         "slot88.co.id")

    def test_end_to_end_signal_classes(self) -> None:
        evidence = write_evidence(self.tmp)
        enriched = se.enrich_record({"domain": "slot88.xyz", "evidence_dir": evidence})
        # trackers + cert-less page + DNS + numbered brand -> 3 classes.
        self.assertEqual(
            enriched["signal_classes"],
            ["content_tracker", "infrastructure", "naming_series"],
        )
        self.assertFalse(enriched["weak_signal_only"])


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
class TestCli(TempDirCase):
    def run_cli(self, argv: list[str]) -> tuple[int, str, str]:
        out_buf, err_buf = io.StringIO(), io.StringIO()
        stdout, stderr = sys.stdout, sys.stderr
        sys.stdout, sys.stderr = out_buf, err_buf
        try:
            rc = se.main(argv)
        finally:
            sys.stdout, sys.stderr = stdout, stderr
        return rc, out_buf.getvalue(), err_buf.getvalue()

    def test_enriches_jsonl_file(self) -> None:
        evidence = self.path("evidence")
        evidence.mkdir()
        write_evidence(str(evidence))
        # Batch input lives away from the artefacts: the sibling-evidence
        # fallback is single-record only, so record 2 must not inherit page.html.
        raw = self.path("batch", "raw.jsonl")
        raw.parent.mkdir()
        out = self.path("batch", "signals.jsonl")
        raw.write_text(
            json.dumps({"domain": "slot88.xyz", "evidence_dir": str(evidence)}) + "\n"
            + json.dumps({"domain": "clean.id"}) + "\n",
            encoding="utf-8",
        )
        rc, _, err = self.run_cli(["--input", str(raw), "--output", str(out)])
        self.assertEqual(rc, 0)
        self.assertIn("2/2 records", err)

        rows = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["domain"], "slot88.xyz")
        self.assertIn("slot gacor", rows[0]["keyword_hits"])
        self.assertEqual(rows[1]["keyword_hits"], [])
        self.assertEqual(rows[1]["keyword_count"], 0)

    def test_blank_lines_are_skipped(self) -> None:
        raw = self.path("raw.jsonl")
        out = self.path("signals.jsonl")
        raw.write_text('\n{"domain":"a.xyz"}\n\n\n{"domain":"b.xyz"}\n', encoding="utf-8")
        rc, _, _ = self.run_cli(["--input", str(raw), "--output", str(out)])
        self.assertEqual(rc, 0)
        self.assertEqual(len(out.read_text(encoding="utf-8").splitlines()), 2)

    def test_bad_json_line_is_reported_and_skipped(self) -> None:
        raw = self.path("raw.jsonl")
        out = self.path("signals.jsonl")
        raw.write_text('{"domain":"a.xyz"}\nnot json\n', encoding="utf-8")
        rc, _, err = self.run_cli(["--input", str(raw), "--output", str(out)])
        self.assertEqual(rc, 0)
        self.assertIn("not JSON", err)
        self.assertEqual(len(out.read_text(encoding="utf-8").splitlines()), 1)

    def test_missing_input_returns_2(self) -> None:
        rc, _, err = self.run_cli(["--input", str(self.path("absent.jsonl")),
                                   "--output", str(self.path("out.jsonl"))])
        self.assertEqual(rc, 2)
        self.assertIn("input not found", err)

    def test_missing_required_flags_is_usage_error(self) -> None:
        stderr = sys.stderr
        sys.stderr = io.StringIO()  # argparse writes usage to stderr
        try:
            with self.assertRaises(SystemExit) as ctx:
                se.main([])
        finally:
            sys.stderr = stderr
        self.assertNotEqual(ctx.exception.code, 0)

    def test_creates_output_parent_directory(self) -> None:
        raw = self.path("raw.jsonl")
        raw.write_text('{"domain":"a.xyz"}\n', encoding="utf-8")
        out = self.path("nested", "deeper", "signals.jsonl")
        rc, _, _ = self.run_cli(["--input", str(raw), "--output", str(out)])
        self.assertEqual(rc, 0)
        self.assertTrue(out.is_file())


# --------------------------------------------------------------------------- #
# Offline guarantee
# --------------------------------------------------------------------------- #
class TestOfflineGuarantee(unittest.TestCase):
    def test_module_has_no_network_imports(self) -> None:
        source = (CRAWLER_DIR / "signal_extractor.py").read_text(encoding="utf-8")
        for forbidden in ("import socket", "import urllib.request", "http.client",
                          "requests.", "import ssl", "urlopen"):
            self.assertNotIn(forbidden, source, f"Stage 3 must stay offline: {forbidden}")

    def test_enrichment_never_touches_the_network(self) -> None:
        # Any socket use would surface here; there is no monkeypatch for it
        # because the module never imports the networking layer at all.
        try:
            import socket
        except ImportError:  # pragma: no cover - socket is stdlib
            self.skipTest("socket module unavailable")
        original = socket.socket

        def explode(*args, **kwargs):  # pragma: no cover - must never run
            raise AssertionError("Stage 3 opened a socket")

        socket.socket = explode  # type: ignore[assignment]
        try:
            enriched = se.enrich_record({"domain": "slot88.xyz",
                                         "raw_html": "<title>x</title>slot gacor"})
            self.assertIn("slot gacor", enriched["keyword_hits"])
        finally:
            socket.socket = original  # type: ignore[assignment]


if __name__ == "__main__":
    unittest.main(verbosity=2)
