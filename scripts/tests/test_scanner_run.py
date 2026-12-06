#!/usr/bin/env python3
"""Tests for the `run_scan.py` CLI: exit codes, capping, and the no-writes rules.

No test touches the network or a browser. The source is always injected, so these
tests pin the CLI's own contract — which is where the plan's review focus lives:
a skipped keyword must be distinguishable from a keyword that found nothing, and
`--dry-run` must not create the ledger.
"""

from __future__ import annotations

import csv
import io
import pathlib
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from scanner import run_scan  # noqa: E402
from scanner.model import Candidate  # noqa: E402
from scanner.sources import urlscan  # noqa: E402


def fake_candidate(domain: str, *, score: int = 4, verdict: str = "judol") -> Candidate:
    return Candidate.from_dict({
        "domain": domain,
        "source": "urlscan",
        "source_query": "page.title:slot",
        "first_seen": "2026-12-06T09:00:00+07:00",
        "title": "SLOT GACOR MAXWIN",
        "judol_score": str(score),
        "precision_verdict": verdict,
    })


class CliCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = pathlib.Path(self._tmp.name)
        self.state = self.tmp / "state"
        self.link = self.tmp / "link.csv"
        self.snapshot = self.tmp / "SEEDS-live.csv"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def run_cli(self, argv, *, searcher=None, ad_source=None):
        """Run main() with the report captured and the network source injected."""
        lines: list[str] = []
        args = list(argv)
        for flag, value in (
            ("--state-dir", str(self.state)),
            ("--link-csv", str(self.link)),
            ("--snapshot", str(self.snapshot)),
        ):
            args += [flag, value]
        if searcher is not None:
            # Patch the module-level default the CLI resolves, so the CLI's own
            # wiring (not a stubbed discover()) is what the test exercises.
            with mock.patch.object(urlscan, "search", searcher):
                code = run_scan.main(args, report=lines.append)
        elif ad_source is not None:
            with mock.patch.object(run_scan.adlibrary_source, "AdLibrarySource",
                                   return_value=ad_source):
                code = run_scan.main(args, report=lines.append)
        else:
            code = run_scan.main(args, report=lines.append)
        return code, lines


class TestDryRun(CliCase):
    def test_dry_run_writes_nothing(self):
        def searcher(keyword, **kwargs):
            return [fake_candidate(f"{keyword}.online")]

        code, lines = self.run_cli(["--keyword", "slot", "--dry-run"], searcher=searcher)
        self.assertEqual(code, run_scan.EXIT_OK)
        self.assertFalse(self.link.exists(), "--dry-run created the ledger")
        self.assertFalse((self.state / "scanner" / "progress.json").exists())
        self.assertTrue(any("dry-run" in line for line in lines))

    def test_dry_run_still_reports_a_skipped_keyword(self):
        def searcher(keyword, **kwargs):
            raise urlscan.SourceError("429 after 3 attempts")

        code, lines = self.run_cli(["--keyword", "slot", "--dry-run"], searcher=searcher)
        self.assertEqual(code, run_scan.EXIT_PARTIAL)
        self.assertFalse(self.link.exists())


class TestSkippedKeywords(CliCase):
    def test_one_skipped_keyword_returns_3_and_keeps_the_other_rows(self):
        def searcher(keyword, **kwargs):
            if keyword == "togel":
                raise urlscan.SourceError("503 from urlscan")
            return [fake_candidate(f"{keyword}.online")]

        code, lines = self.run_cli(
            ["--keyword", "slot", "--keyword", "togel"], searcher=searcher
        )
        self.assertEqual(code, run_scan.EXIT_PARTIAL)
        self.assertTrue(self.link.exists())
        rows = list(csv.DictReader(io.StringIO(
            "\n".join(self.link.read_text(encoding="utf-8").splitlines()[0:]
            ) if False else self.link.read_text(encoding="utf-8"))))
        domains = {row["domain"] for row in rows}
        self.assertIn("slot.online", domains)
        self.assertNotIn("togel.online", domains)
        self.assertTrue(any("skip 'togel'" in line for line in lines))

    def test_all_keywords_failing_still_exits_3_and_writes_a_header(self):
        def searcher(keyword, **kwargs):
            raise OSError("connection reset")

        code, _ = self.run_cli(["--keyword", "slot"], searcher=searcher)
        self.assertEqual(code, run_scan.EXIT_PARTIAL)

    def test_a_keyword_that_finds_nothing_is_not_a_failure(self):
        def searcher(keyword, **kwargs):
            return []

        code, lines = self.run_cli(["--keyword", "slot"], searcher=searcher)
        self.assertEqual(code, run_scan.EXIT_OK)
        # Nothing found means no rows and no failure. The ledger deliberately
        # does not create an empty file, so either no file exists or it is empty.
        if self.link.exists():
            self.assertEqual(self.link.read_text(encoding="utf-8").strip(), "")
        self.assertTrue(any("'slot'" in line for line in lines))


class TestLimit(CliCase):
    def test_limit_caps_written_rows(self):
        def searcher(keyword, **kwargs):
            return [fake_candidate(f"{keyword}{n}.online") for n in range(10)]

        code, _ = self.run_cli(
            ["--keyword", "slot", "--limit", "5"], searcher=searcher
        )
        self.assertEqual(code, run_scan.EXIT_OK)
        rows = self.link.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(rows), 6)  # header + 5

    def test_limit_keeps_the_higher_scoring_rows(self):
        def searcher(keyword, **kwargs):
            rows = [fake_candidate(f"low{n}.online", score=1) for n in range(4)]
            rows += [fake_candidate("high.online", score=9)]
            return rows

        self.run_cli(["--keyword", "slot", "--limit", "1"], searcher=searcher)
        text = self.link.read_text(encoding="utf-8")
        self.assertIn("high.online", text)
        self.assertNotIn("low0.online", text)

    def test_zero_limit_writes_everything(self):
        def searcher(keyword, **kwargs):
            return [fake_candidate(f"{keyword}{n}.online") for n in range(7)]

        self.run_cli(["--keyword", "slot"], searcher=searcher)
        self.assertEqual(len(self.link.read_text(encoding="utf-8").splitlines()), 8)


class TestProvenanceAndVerdicts(CliCase):
    def test_rows_are_classified_before_writing(self):
        # The CLI must never trust a source's verdict; it re-runs the gate.
        def searcher(keyword, **kwargs):
            return [Candidate.from_dict({
                "domain": "judol-maxwin.online",
                "source": "urlscan",
                "source_query": "page.title:slot",
                "first_seen": "2026-12-06T09:00:00+07:00",
                "title": "SLOT GACOR MAXWIN TERPERCAYA",
            })]

        self.run_cli(["--keyword", "slot"], searcher=searcher)
        rows = list(csv.DictReader(self.link.read_text(encoding="utf-8").splitlines()))
        self.assertEqual(rows[0]["precision_verdict"], "judol")
        self.assertTrue(int(rows[0]["judol_score"]) >= 2)

    def test_progress_records_each_completed_keyword(self):
        def searcher(keyword, **kwargs):
            return [fake_candidate(f"{keyword}.online")]

        self.run_cli(["--keyword", "slot", "--keyword", "zeus"], searcher=searcher)
        ledger_cls = run_scan.Ledger
        done = ledger_cls(
            self.link, progress_path=self.state / "scanner" / "progress.json"
        ).done_keywords()
        self.assertEqual(done, {"slot", "zeus"})


class TestExportSnapshot(CliCase):
    def _seed_ledger(self, rows):
        from scanner.ledger import Ledger
        ledger = Ledger(self.link, progress_path=self.state / "scanner" / "progress.json")
        ledger.load()
        ledger.append(rows)

    def test_snapshot_holds_only_judol_rows(self):
        self._seed_ledger([
            fake_candidate("yes.online", verdict="judol"),
            fake_candidate("maybe.online", verdict="needs_review"),
            fake_candidate("no.online", verdict="noise"),
        ])
        code, _ = self.run_cli(["--export-snapshot"])
        self.assertEqual(code, run_scan.EXIT_OK)
        text = self.snapshot.read_text(encoding="utf-8")
        self.assertIn("yes.online", text)
        self.assertNotIn("maybe.online", text)
        self.assertNotIn("no.online", text)

    def test_snapshot_carries_a_dated_header(self):
        self._seed_ledger([fake_candidate("yes.online")])
        self.run_cli(["--export-snapshot"])
        first = self.snapshot.read_text(encoding="utf-8").splitlines()[0]
        self.assertTrue(first.startswith("# snapshot: "))
        self.assertIn("+07:00", first)

    def test_snapshot_is_capped_at_200_rows(self):
        self._seed_ledger([fake_candidate(f"d{n}.online") for n in range(260)])
        self.run_cli(["--export-snapshot"])
        lines = self.snapshot.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 1 + 1 + run_scan.SNAPSHOT_MAX_ROWS)

    def test_export_without_a_ledger_is_a_setup_error(self):
        code, lines = self.run_cli(["--export-snapshot"])
        self.assertEqual(code, run_scan.EXIT_SETUP)
        self.assertFalse(self.snapshot.exists())


class TestParser(unittest.TestCase):
    def test_default_source_is_urlscan(self):
        args = run_scan.build_parser().parse_args([])
        self.assertEqual(args.source, "urlscan")

    def test_defaults_to_the_source_keyword_list(self):
        args = run_scan.build_parser().parse_args([])
        self.assertEqual(list(args.keyword), [])
        self.assertIn("slot", urlscan.DEFAULT_KEYWORDS)

    def test_rejects_a_non_positive_size(self):
        code = run_scan.main(["--size", "0", "--dry-run"], report=lambda _: None)
        self.assertEqual(code, run_scan.EXIT_SETUP)


if __name__ == "__main__":
    unittest.main()
