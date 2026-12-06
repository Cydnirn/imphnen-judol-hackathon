#!/usr/bin/env python3
"""Unit tests for `scanner.model` — the row shape the scanner writes.

These pin the CSV contract: a row's cells stay in `CSV_COLUMNS` order, a source
may omit fields, and a round-trip through the CSV does not change a candidate.
"""

from __future__ import annotations

import pathlib
import sys
import unittest

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from scanner.model import CSV_COLUMNS, Candidate, now_wib  # noqa: E402


class TestCandidateModel(unittest.TestCase):
    def test_to_row_matches_columns(self):
        c = Candidate(domain="zeus773jpe.online", etld1="zeus773jpe.online",
                      source="urlscan", source_query="page.title:zeus",
                      first_seen="2026-12-06T10:00:00+07:00", title="ZEUS SLOT",
                      ip="104.21.48.171", asn="CLOUDFLARENET", server="cloudflare",
                      tls_issuer="Let's Encrypt", domain_age_days=12, judol_score=5,
                      precision_verdict="judol", ad_library_id="", advertiser="",
                      screenshot_url="https://urlscan.io/screenshots/x.png",
                      result_url="https://urlscan.io/result/x/", notes="")
        row = c.to_row()
        self.assertEqual(len(row), len(CSV_COLUMNS))
        self.assertEqual(row[CSV_COLUMNS.index("domain")], "zeus773jpe.online")
        self.assertEqual(row[CSV_COLUMNS.index("domain_age_days")], "12")

    def test_from_dict_tolerates_missing_keys(self):
        c = Candidate.from_dict({"domain": "a.xyz"})
        self.assertEqual(c.domain, "a.xyz")
        self.assertEqual(c.title, "")
        self.assertIsNone(c.domain_age_days)

    def test_round_trip(self):
        c1 = Candidate.from_dict({"domain": "a.xyz", "judol_score": "3"})
        c2 = Candidate.from_dict(dict(zip(CSV_COLUMNS, c1.to_row())))
        self.assertEqual(c1.domain, c2.domain)
        self.assertEqual(c1.judol_score, c2.judol_score)

    def test_now_wib_has_offset(self):
        self.assertTrue(now_wib().endswith("+07:00"))


class TestCandidateNormalisation(unittest.TestCase):
    def test_domain_is_normalised_and_etld1_derived(self):
        c = Candidate.from_dict({"domain": "WWW.Slot88.Online"})
        self.assertEqual(c.domain, "slot88.online")
        self.assertEqual(c.etld1, "slot88.online")

    def test_free_host_keeps_its_label_as_etld1(self):
        c = Candidate.from_dict({"domain": "akun-login.pages.dev"})
        self.assertEqual(c.etld1, "akun-login.pages.dev")

    def test_nullable_age_round_trips_as_empty(self):
        c = Candidate.from_dict({"domain": "a.xyz", "domain_age_days": ""})
        self.assertIsNone(c.domain_age_days)
        row = dict(zip(CSV_COLUMNS, c.to_row()))
        self.assertEqual(row["domain_age_days"], "")

    def test_new_candidate_has_no_verdict_yet(self):
        original = Candidate.from_dict({"domain": "a.xyz", "title": "Slot Gacor"})
        self.assertEqual(original.judol_score, 0)
        self.assertEqual(original.precision_verdict, "")


if __name__ == "__main__":
    unittest.main()
