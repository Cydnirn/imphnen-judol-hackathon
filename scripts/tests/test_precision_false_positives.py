#!/usr/bin/env python3
"""False-positive guards for the precision gate.

These tests exist because a wrong `judol` verdict is not a harmless extra row: it
becomes a reported non-judol domain, penalised -2 each with a disqualification on
the third (HB §9.1 no. 6). Every case below is a real Indonesian word, brand or
place name that collides with judol vocabulary, and the gate must not call it
gambling on that evidence alone.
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
    AMBIGUOUS,
    classify,
    tokens_in,
    verdict,
)


def v(domain: str, title: str) -> str:
    return verdict(Candidate.from_dict({"domain": domain, "title": title}))


class TestBenignIndonesianIsNotJudol(unittest.TestCase):
    """Ordinary Indonesian pages whose words collide with judol vocabulary."""

    def test_toto_the_sanitary_ware_brand(self):
        # The exact case that failed before this fix: one ambiguous word, in the
        # title and in the host, is still one word.
        self.assertEqual(v("toto.co.id", "TOTO Indonesia - Perusahaan Sanitari Jepang"),
                         "needs_review")

    def test_toto_as_a_snack_and_a_name(self):
        self.assertEqual(v("totokue.com", "Toto Kue: Resep Bolu Kukus Lembut"),
                         "needs_review")
        self.assertEqual(v("bustomi.dev", "Toto Bustomi - Portofolio Desainer"),
                         "needs_review")

    def test_hoki_means_lucky(self):
        self.assertEqual(v("hokibesar.com", "Hoki Besar: Toko Oleh-oleh Khas Malang"),
                         "needs_review")

    def test_bandar_means_harbour_or_place_name(self):
        self.assertEqual(v("bandarpelabuhan.id", "Bandar Pelabuhan: Jasa Bongkar Muat"),
                         "needs_review")
        self.assertEqual(v("wisatabandar.sch.id", "Bandar Seri Begawan tour"),
                         "needs_review")

    def test_rtp_is_spatial_planning(self):
        self.assertEqual(v("rtpmedia.id", "RTP Media: Rencana Tata Ruang Provinsi"),
                         "needs_review")
        self.assertEqual(v("smartphone.id", "Smartphone terbaru 2026"), "noise")

    def test_4d_is_cinema(self):
        self.assertEqual(v("bioskop21.com", "4D Film Terbaik 2026"), "needs_review")
        self.assertEqual(v("cineplex.id", "4DX cinema experience"), "noise")

    def test_slot_is_a_garage_or_time_booking(self):
        self.assertEqual(v("slotgarasi.com", "Slot Garasi: Tips Merapikan Garasi Rumah"),
                         "needs_review")

    def test_jackpot_can_be_a_coffee_promo(self):
        self.assertEqual(v("jackpotkopi.id", "Jackpot Kopi: Promo Akhir Pekan"),
                         "needs_review")


class TestRealJudolStillPasses(unittest.TestCase):
    """The fix must not cost true positives — these are the measured patterns."""

    def test_two_strong_tokens_in_a_title_is_judol(self):
        self.assertEqual(v("insightinstitutellc.com",
                           "MARIOTOTO: insightinstitutellc Toto Togel 2026 List Pasaran Toto 4D"),
                         "judol")

    def test_a_single_token_is_never_enough(self):
        # Deliberate: measured 0 of 185 real judol rows rely on one token, and
        # single tokens are where every false positive lived.
        self.assertEqual(v("example.xyz", "Situs Gacor Hari Ini"), "needs_review")
        self.assertEqual(v("example.xyz", "Zeus Mahjong Terbaru"), "needs_review")

    def test_the_pages_dev_pattern_from_the_real_run(self):
        self.assertEqual(v("akses-bentuk.pages.dev",
                           "BENTUK4D | Akses Resmi Login dan Daftar Situs Slot Gacor 777"),
                         "judol")

    def test_the_live_corpus_has_no_single_token_judol_verdict(self):
        # The invariant that matters: nothing in the live ledger may be graded
        # `judol` on one word alone. The corpus legitimately contains
        # `needs_review` rows (Pajak88-style brand doors alongside a real air-vent
        # supplier), so asserting "every row is judol" would be wrong.
        import csv
        ledger = SCRIPTS_DIR.parent / "state" / "link.csv"
        if not ledger.exists():
            self.skipTest("no live ledger on disk")
        rows = list(csv.DictReader(ledger.open(encoding="utf-8")))
        if not rows:
            self.skipTest("empty ledger")
        single_token_judol = [
            r["domain"] for r in rows
            if verdict(Candidate.from_dict(r)) == "judol"
            and len(tokens_in(r["title"])) < 2
        ]
        self.assertEqual(single_token_judol, [],
                         "a judol verdict rests on fewer than two tokens")

    def test_no_judol_verdict_comes_from_an_ambiguous_single_word(self):
        import csv
        ledger = SCRIPTS_DIR.parent / "state" / "link.csv"
        if not ledger.exists():
            self.skipTest("no live ledger on disk")
        rows = list(csv.DictReader(ledger.open(encoding="utf-8")))
        sus = [
            r["domain"] for r in rows
            if verdict(Candidate.from_dict(r)) == "judol"
            and tokens_in(r["title"]) <= AMBIGUOUS
        ]
        self.assertEqual(sus, [])


class TestMarketplaceIsAlwaysNoise(unittest.TestCase):
    def test_keyword_stuffed_marketplace_title_is_still_noise(self):
        self.assertEqual(v("shopee.co.id", "Situs Toto Slot Gacor Maxwin 4D Togel"),
                         "noise")
        self.assertEqual(v("www.instagram.com", "Zeus Olympus Scatter Maxwin Slot"),
                         "noise")

    def test_a_marketplace_subdomain_is_noise_too(self):
        self.assertEqual(v("seller.tokopedia.com", "Slot Gacor Maxwin"), "noise")


class TestTokenExtraction(unittest.TestCase):
    def test_tokens_are_distinct_and_lowercased(self):
        self.assertEqual(tokens_in("SLOT gacor slot SLOT"), {"slot", "gacor"})

    def test_substrings_are_not_tokens(self):
        # `slotted`, `smartphone`, `zeus77`-as-a-word must not score.
        self.assertEqual(tokens_in("slotted screwdriver"), set())
        self.assertEqual(tokens_in("smartphone review"), set())
        self.assertEqual(tokens_in("bandara soekarno hatta"), set())

    def test_ambiguous_set_is_a_subset_of_strong(self):
        from scanner.precision import STRONG
        self.assertTrue(AMBIGUOUS <= STRONG)

    def test_classify_records_score_and_verdict_together(self):
        c = classify(Candidate.from_dict({
            "domain": "judol-maxwin.online",
            "title": "Slot Gacor Maxwin Terpercaya",
        }))
        self.assertEqual(c.precision_verdict, "judol")
        self.assertEqual(c.judol_score, 3)


if __name__ == "__main__":
    unittest.main()
