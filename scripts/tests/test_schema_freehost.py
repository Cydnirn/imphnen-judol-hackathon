#!/usr/bin/env python3
"""Regression tests for free-host registries in `crawler.schema` (ADR-006).

A page on `akun-login.pages.dev` and a page on `ac-loginhtml-amp.pages.dev` are
two different operators. Before ADR-006 both collapsed to `pages.dev`, which
made two judol sites look like one and silently dropped the second one from
every downstream cluster table. These five tests pin the fix.
"""

from __future__ import annotations

import pathlib
import sys
import unittest

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from crawler.schema import extract_etld1  # noqa: E402


class TestFreeHostGrouping(unittest.TestCase):
    def test_pages_dev_is_not_the_registrable_domain(self):
        self.assertEqual(extract_etld1("akun-login.pages.dev"), "akun-login.pages.dev")
        self.assertEqual(extract_etld1("ac-loginhtml-amp.pages.dev"), "ac-loginhtml-amp.pages.dev")

    def test_blogspot_keeps_the_subdomain(self):
        self.assertEqual(extract_etld1("slotgacor88.blogspot.com"), "slotgacor88.blogspot.com")

    def test_vercel_and_netlify_differ(self):
        self.assertNotEqual(extract_etld1("foo.vercel.app"), extract_etld1("bar.vercel.app"))
        self.assertNotEqual(extract_etld1("a.netlify.app"), extract_etld1("b.netlify.app"))

    def test_real_multi_suffix_still_maps(self):
        self.assertEqual(extract_etld1("www.judol.co.id"), "judol.co.id")

    def test_all_ten_registries_present(self):
        from crawler.schema import MULTI_SUFFIX
        for suffix in ("pages.dev", "blogspot.com", "vercel.app", "netlify.app",
                       "github.io", "weebly.com", "web.app", "firebaseapp.com",
                       "r2.dev", "workers.dev"):
            self.assertIn(suffix, MULTI_SUFFIX)


if __name__ == "__main__":
    unittest.main()
