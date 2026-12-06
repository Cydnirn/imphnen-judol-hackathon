#!/usr/bin/env python3
"""Unit tests for `scanner.ledger` — dedupe, atomic write, resume.

The three failure modes these pin are the ones that would corrupt a 24-hour run:
one operator counted twice, a killed process leaving half a row, and a re-run
starting from scratch because progress was not persisted.
"""

from __future__ import annotations

import csv
import json
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from scanner.ledger import Ledger  # noqa: E402
from scanner.model import CSV_COLUMNS, Candidate  # noqa: E402


class TestLedgerAppend(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.tmp = pathlib.Path(self._dir.name)

    def tearDown(self):
        self._dir.cleanup()

    def test_append_dedupes_on_etld1(self):
        led = Ledger(self.tmp / "link.csv")
        led.load()
        a = Candidate.from_dict({"domain": "a.xyz"})
        b = Candidate.from_dict({"domain": "www.a.xyz"})
        self.assertEqual(led.append([a, b]), 1)

    def test_append_is_atomic_under_failure(self):
        # a partially written row must never be visible: simulate by patching os.replace to raise
        lead = Ledger(self.tmp / "link.csv")
        lead.load()
        with mock.patch("scripts.scanner.ledger.os.replace", side_effect=OSError("disk")):
            with self.assertRaises(OSError):
                lead.append([Candidate.from_dict({"domain": "a.xyz"})])
        self.assertFalse((self.tmp / "link.csv").exists())

    def test_keyword_progress_survives_reopen(self):
        l1 = Ledger(self.tmp / "link.csv")
        l1.mark_keyword_done("zeus")
        l2 = Ledger(self.tmp / "link.csv")
        self.assertIn("zeus", l2.done_keywords())

    def test_two_free_hosts_both_persist(self):
        lead = Ledger(self.tmp / "link.csv")
        lead.load()
        rows = [Candidate.from_dict({"domain": "akun-login.pages.dev"}),
                Candidate.from_dict({"domain": "ac-loginhtml-amp.pages.dev"})]
        self.assertEqual(lead.append(rows), 2)


class TestLedgerFileShape(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.tmp = pathlib.Path(self._dir.name)

    def tearDown(self):
        self._dir.cleanup()

    def test_csv_has_the_exact_header(self):
        led = Ledger(self.tmp / "link.csv")
        led.append([Candidate.from_dict({"domain": "a.xyz"})])
        with open(self.tmp / "link.csv", encoding="utf-8", newline="") as handle:
            header = next(csv.reader(handle))
        self.assertEqual(header, CSV_COLUMNS)

    def test_reload_sees_the_rows_and_does_not_duplicate(self):
        led = Ledger(self.tmp / "link.csv")
        led.append([Candidate.from_dict({"domain": "a.xyz", "title": "Slot Gacor"})])
        reopened = Ledger(self.tmp / "link.csv")
        loaded = reopened.load()
        self.assertEqual(len(loaded), 1)
        self.assertEqual(reopened.append([Candidate.from_dict({"domain": "a.xyz"})]), 0)
        self.assertEqual(len(reopened.rows), 1)

    def test_no_tmp_file_is_left_behind(self):
        led = Ledger(self.tmp / "link.csv")
        led.append([Candidate.from_dict({"domain": "a.xyz"})])
        self.assertEqual(sorted(p.name for p in self.tmp.iterdir()), ["link.csv"])

    def test_row_without_a_domain_is_dropped(self):
        led = Ledger(self.tmp / "link.csv")
        self.assertEqual(led.append([Candidate.from_dict({"title": "Slot Gacor"})]), 0)
        self.assertFalse((self.tmp / "link.csv").exists())

    def test_provenance_is_enforced_when_asked(self):
        led = Ledger(self.tmp / "link.csv", require_provenance=True)
        bare = Candidate.from_dict({"domain": "a.xyz", "title": "Slot Gacor"})
        sourced = Candidate.from_dict({
            "domain": "b.xyz", "title": "Slot Gacor", "source": "urlscan",
            "source_query": "page.title:slot", "first_seen": "2026-12-06T09:00:00+07:00",
        })
        self.assertEqual(led.append([bare, sourced]), 1)
        self.assertEqual(set(led.rows), {"b.xyz"})


class TestLedgerProgress(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.tmp = pathlib.Path(self._dir.name)

    def tearDown(self):
        self._dir.cleanup()

    def test_progress_file_lists_completed_keywords(self):
        led = Ledger(self.tmp / "link.csv")
        led.mark_keyword_done("slot")
        led.mark_keyword_done("togel")
        led.mark_keyword_done("slot")
        progress = json.loads((self.tmp / "scanner" / "progress.json").read_text())
        self.assertEqual(progress["completed_keywords"], ["slot", "togel"])

    def test_corrupt_progress_is_treated_as_empty(self):
        (self.tmp / "scanner").mkdir()
        (self.tmp / "scanner" / "progress.json").write_text("{not json")
        led = Ledger(self.tmp / "link.csv")
        self.assertEqual(led.done_keywords(), set())


if __name__ == "__main__":
    unittest.main()
