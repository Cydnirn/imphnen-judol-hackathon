#!/usr/bin/env python3
"""ADR-006 must hold in BOTH places that decide what a registrable domain is.

`scripts/crawler/schema.py` groups seeds and rows; `scripts/validate_submission.py`
dedupes `cluster_claim` for gate G2. If the two disagree, a cluster of ten
`*.pages.dev` judol sites is counted as ten by the scanner and as one by the
validator — the claim is either inflated or silently collapsed, and the audit
sees whichever number the committee's own tooling computes.

This test is the guard: the two suffix sets must be identical, and neither may
silently drop a free-host registry.
"""

from __future__ import annotations

import importlib.util
import pathlib
import sys
import unittest

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
if str(SCRIPTS_DIR / "crawler") not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR / "crawler"))

from schema import MULTI_SUFFIX as SCANNER_SUFFIX  # noqa: E402

FREE_HOST_REGISTRIES = (
    "pages.dev", "blogspot.com", "vercel.app", "netlify.app", "github.io",
    "weebly.com", "web.app", "firebaseapp.com", "r2.dev", "workers.dev",
)


def _validator_suffix() -> frozenset[str]:
    spec = importlib.util.spec_from_file_location(
        "validate_submission_under_test", SCRIPTS_DIR / "validate_submission.py"
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return frozenset(getattr(module, "MULTI_SUFFIX"))


class TestSuffixListsAgree(unittest.TestCase):
    def test_the_two_sets_are_identical(self):
        validator = _validator_suffix()
        self.assertEqual(
            frozenset(SCANNER_SUFFIX), validator,
            "schema.MULTI_SUFFIX and validate_submission.MULTI_SUFFIX disagree; "
            "one file will count free-host sites differently from the other",
        )

    def test_every_free_host_registry_is_present_in_both(self):
        validator = _validator_suffix()
        for suffix in FREE_HOST_REGISTRIES:
            with self.subTest(suffix=suffix):
                self.assertIn(suffix, SCANNER_SUFFIX)
                self.assertIn(suffix, validator)

    def test_real_indonesian_suffixes_survive(self):
        validator = _validator_suffix()
        for suffix in ("co.id", "ac.id", "or.id", "my.id", "co.uk"):
            with self.subTest(suffix=suffix):
                self.assertIn(suffix, SCANNER_SUFFIX)
                self.assertIn(suffix, validator)


class TestValidatorDedupesFreeHostsCorrectly(unittest.TestCase):
    """The behaviour the set exists for, exercised through the validator's own code."""

    def setUp(self) -> None:
        spec = importlib.util.spec_from_file_location(
            "validate_submission_etld1", SCRIPTS_DIR / "validate_submission.py"
        )
        self.module = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        spec.loader.exec_module(self.module)

    def test_two_pages_dev_sites_are_two_registrable_domains(self):
        etld = self.module.etld1
        self.assertNotEqual(etld("kocakmacau.pages.dev"), etld("rupiahtotologin.pages.dev"))
        self.assertEqual(etld("kocakmacau.pages.dev"), "kocakmacau.pages.dev")

    def test_www_is_still_stripped_before_grouping(self):
        etld = self.module.etld1
        self.assertEqual(etld("www.judol88.com"), etld("judol88.com"))


if __name__ == "__main__":
    unittest.main()
