#!/usr/bin/env python3
"""Unit tests for `scanner.precision` — the gate every row passes before write.

The five verdict cases are the measured noise traps: a cosmetics ad that says
"gacor", a property ad with no judol word at all, and a brand page with one weak
match. Getting one of these to `judol` would put noise in the ledger; getting a
real judol title to `noise` would lose a seed.
"""

from __future__ import annotations

import pathlib
import sys
import unittest

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from scanner.model import Candidate  # noqa: E402
from scanner.precision import (  # noqa: E402
    MAX_SCORE,
    NOISE_HOSTS,
    STRONG,
    classify,
    score,
    verdict,
)


class TestVerdicts(unittest.TestCase):
    cases = [
        ("ZEUS SLOT | Situs Slot Gampang Menang", "zeus773jpe.online", "judol"),
        ("SLOT 88 : Link Gacor Slot 4D Terbaru", "slot88.online", "judol"),
        ("LIP CREAM GACOR cuma 20rb", "shopee.co.id", "noise"),
        ("Miliki hunian nyaman di Pondok Cikampek", "example.com", "noise"),
        ("Cobain ombre gacor ini", "hanasui.com", "needs_review"),
    ]

    def test_verdicts(self):
        for title, host, want in self.cases:
            c = Candidate.from_dict({"domain": host, "title": title})
            self.assertEqual(verdict(c), want, f"{host}: {title}")

    def test_score_counts_distinct_tokens(self):
        self.assertEqual(score("slot gacor maxwin slot"), 3)

    def test_classify_sets_both_fields(self):
        c = classify(Candidate.from_dict({"domain": "a.xyz", "title": "Slot Gacor"}))
        self.assertEqual(c.precision_verdict, "judol")
        self.assertGreaterEqual(c.judol_score, 1)


class TestVocabulary(unittest.TestCase):
    def test_strong_vocabulary_is_the_measured_set(self):
        for token in ("slot", "togel", "gacor", "maxwin", "rtp", "jackpot",
                      "scatter", "zeus", "olympus", "judi", "bandar", "hoki",
                      "pasaran", "pgsoft", "pragmatic", "toto", "4d",
                      "deposit pulsa", "bonus new member"):
            self.assertIn(token, STRONG)

    def test_noise_hosts_cover_the_measured_marketplaces(self):
        for host in ("shopee.co.id", "lazada.co.id", "tokopedia.com",
                     "play.google.com", "instagram.com", "facebook.com",
                     "wa.me", "maps.app.goo.gl"):
            self.assertIn(host, NOISE_HOSTS)

    def test_score_is_capped(self):
        stuffed = " ".join(sorted(STRONG))
        self.assertEqual(score(stuffed), MAX_SCORE)

    def test_score_does_not_match_inside_a_longer_word(self):
        self.assertEqual(score("slotted screws and togelish"), 0)


class TestGateEdges(unittest.TestCase):
    def test_marketplace_subdomain_is_still_noise(self):
        c = Candidate.from_dict({"domain": "m.shopee.co.id",
                                 "title": "Slot Gacor Maxwin"})
        self.assertEqual(verdict(c), "noise")

    def test_a_branded_host_alone_does_not_make_a_judol_verdict(self):
        # This used to assert "judol". The host shortcut let one word count twice
        # (once in the title, once in the host), which made
        # "TOTO Indonesia - Perusahaan Sanitari Jepang" on toto.co.id a reported
        # judol domain. A branded host is now corroboration a human sees in the
        # row, not a second signal.
        c = Candidate.from_dict({"domain": "hoki88.xyz", "title": "Hoki sekali"})
        self.assertEqual(verdict(c), "needs_review")
        # Two independent words in the title still carry the verdict.
        c2 = Candidate.from_dict({"domain": "hoki88.xyz", "title": "Hoki Slot 88"})
        self.assertEqual(verdict(c2), "judol")

    def test_host_token_does_not_match_inside_a_normal_word(self):
        c = Candidate.from_dict({"domain": "smartphone.com", "title": "Review ponsel"})
        self.assertEqual(verdict(c), "noise")

    def test_classify_returns_a_copy(self):
        original = Candidate.from_dict({"domain": "a.xyz", "title": "Slot Gacor"})
        tagged = classify(original)
        self.assertIsNot(original, tagged)
        self.assertEqual(original.precision_verdict, "")
        self.assertEqual(original.judol_score, 0)

    def test_classify_on_empty_candidate_is_noise(self):
        tagged = classify(Candidate())
        self.assertEqual(tagged.precision_verdict, "noise")
        self.assertEqual(tagged.judol_score, 0)


if __name__ == "__main__":
    unittest.main()
