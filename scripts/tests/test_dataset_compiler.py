#!/usr/bin/env python3
"""Unit tests for scripts/crawler/dataset_compiler.py (Stage 4).

The compiler is the last place a mistake can be caught before the numbers reach
the dossier, so these tests pin the three things the handbook actually scores on:

  * identity  — one row per eTLD+1 (ADR-003, HB §6.3 no. 4), picked by a stated
                priority order rather than by file order;
  * CSV shape — exact header order and `;`-delimited list cells, because the
                dossier builder indexes by column name;
  * summary   — `multi_signal_candidates` must exclude weak-signal piles
                (HB §8 no. 4) and `shared_html_hashes` must find copied pages.
"""

from __future__ import annotations

import contextlib
import csv
import io
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

CRAWLER_DIR = Path(__file__).resolve().parent.parent / "crawler"
if str(CRAWLER_DIR) not in sys.path:
    sys.path.insert(0, str(CRAWLER_DIR))

import dataset_compiler as dc  # noqa: E402

WIB = timezone(timedelta(hours=7))


def write_jsonl(path: Path, rows: list[dict]) -> Path:
    """Write rows as JSONL; a non-dict is written verbatim for the bad-input test."""
    with open(path, "w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    return path


def read_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with open(path, encoding="utf-8", newline="") as handle:
        reader = csv.reader(handle)
        header = next(reader)
        rows = [dict(zip(header, cells)) for cells in reader]
    return header, rows


def base_row(**overrides) -> dict:
    """A complete, valid enriched row; overrides test one field at a time.

    ``etld1`` and ``keyword_count`` are dropped when their source field is
    overridden, so a test that changes ``domain`` or ``keyword_hits`` exercises
    the compiler's own derivation instead of silently keeping a stale constant.
    """
    row = {
        "domain": "slot1.judi.xyz",
        "etld1": "judi.xyz",
        "seed_source": "keyword:slot-gacor",
        "discovered_at": "2026-12-05T10:00:00+07:00",
        "triage_status": "live_candidate",
        "http_status": 200,
        "final_url": "https://slot1.judi.xyz/",
        "redirect_hops": 0,
        "server_header": "nginx",
        "page_title": "Slot Gacor Hari Ini",
        "keyword_hits": ["slot gacor", "rtp tinggi"],
        "keyword_count": 2,
        "html_sha256": "a" * 64,
        "a_records": ["104.21.1.1"],
        "ns_records": ["ns1.cloudflare.com", "ns2.cloudflare.com"],
        "registrar": "NameCheap",
        "whois_created": "2026-11-01T00:00:00+00:00",
        "tls_san_domains": ["judi.xyz", "judi2.xyz"],
        "favicon_mmh3": "1234567890",
        "tracker_ids": ["G-ABC123"],
        "signal_classes": ["content_tracker", "certificate"],
        "weak_signal_only": False,
        "evidence_dir": "state/crawler_run/evidence/judi.xyz",
    }
    if "domain" in overrides and "etld1" not in overrides:
        row.pop("etld1")
    if "keyword_hits" in overrides and "keyword_count" not in overrides:
        row.pop("keyword_count")
    row.update(overrides)
    return row


class TestColumnContract(unittest.TestCase):
    def test_column_order_is_exact(self) -> None:
        expected = [
            "domain", "etld1", "seed_source", "discovered_at", "triage_status",
            "http_status", "final_url", "redirect_hops", "server_header",
            "page_title", "keyword_hits", "keyword_count", "html_sha256",
            "a_records", "ns_records", "registrar", "whois_created",
            "tls_san_domains", "favicon_mmh3", "tracker_ids", "signal_classes",
            "weak_signal_only", "evidence_dir",
        ]
        self.assertEqual(dc.COLUMNS, expected)

    def test_list_fields_are_semicolon_delimited(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            src = write_jsonl(tmp_path / "in.jsonl", [base_row()])
            out = tmp_path / "out.csv"

            dc.compile_dataset([str(src)], out, tmp_path / "summary.json")

            header, rows = read_csv(out)
            self.assertEqual(header, dc.COLUMNS)
            self.assertEqual(len(rows), 1)
            row = rows[0]
            self.assertEqual(row["keyword_hits"], "slot gacor;rtp tinggi")
            self.assertEqual(row["a_records"], "104.21.1.1")
            self.assertEqual(row["ns_records"], "ns1.cloudflare.com;ns2.cloudflare.com")
            self.assertEqual(row["tls_san_domains"], "judi.xyz;judi2.xyz")
            self.assertEqual(row["tracker_ids"], "G-ABC123")
            self.assertEqual(row["signal_classes"], "content_tracker;certificate")
            self.assertEqual(row["keyword_count"], "2")
            self.assertEqual(row["weak_signal_only"], "false")

    def test_no_cell_contains_a_newline(self) -> None:
        """A list that arrives newline-separated must not break the CSV row count."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            src = write_jsonl(
                tmp_path / "in.jsonl",
                [base_row(keyword_hits="slot gacor\nrtp tinggi\njudi online")],
            )
            out = tmp_path / "out.csv"
            dc.compile_dataset([str(src)], out, tmp_path / "summary.json")
            _, rows = read_csv(out)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["keyword_hits"], "slot gacor;rtp tinggi;judi online")
            self.assertEqual(rows[0]["keyword_count"], "3")

    def test_list_duplicates_are_collapsed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            src = write_jsonl(
                tmp_path / "in.jsonl",
                [base_row(tracker_ids=["G-ABC123", "G-ABC123", "GTM-XYZ"])],
            )
            out = tmp_path / "out.csv"
            dc.compile_dataset([str(src)], out, tmp_path / "summary.json")
            _, rows = read_csv(out)
            self.assertEqual(rows[0]["tracker_ids"], "G-ABC123;GTM-XYZ")


class TestEtld1(unittest.TestCase):
    def test_two_label_suffixes_group_correctly(self) -> None:
        cases = {
            "slot1.judi.co.id": "judi.co.id",
            "a.b.judi.co.id": "judi.co.id",
            "JUDI.XYZ": "judi.xyz",
            "www.judi.my.id": "judi.my.id",
            "deep.sub.judi.xyz": "judi.xyz",
        }
        for host, expected in cases.items():
            with self.subTest(host=host):
                self.assertEqual(dc.etld1(host), expected)

    def test_normalize_host_strips_scheme_port_path(self) -> None:
        self.assertEqual(
            dc.normalize_host("HTTPS://WWW.Slot1.Judi.XYZ:8443/login?x=1#top"),
            "slot1.judi.xyz",
        )

    def test_etld1_falls_back_to_domain(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            src = write_jsonl(tmp_path / "in.jsonl", [base_row(etld1=None, domain="judi.xyz")])
            out = tmp_path / "out.csv"
            dc.compile_dataset([str(src)], out, tmp_path / "summary.json")
            _, rows = read_csv(out)
            self.assertEqual(rows[0]["etld1"], "judi.xyz")


class TestDeduplication(unittest.TestCase):
    def _winner(self, rows: list[dict]) -> dict[str, str]:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            src = write_jsonl(tmp_path / "in.jsonl", rows)
            out = tmp_path / "out.csv"
            dc.compile_dataset([str(src)], out, tmp_path / "summary.json")
            _, written = read_csv(out)
            self.assertEqual(len(written), 1, f"expected one row per eTLD+1, got {written}")
            return written[0]

    def test_live_beats_parked_dead_error(self) -> None:
        for loser in ("parked", "dead", "error"):
            with self.subTest(loser=loser):
                row = self._winner(
                    [
                        base_row(domain="dead.judi.xyz", triage_status=loser,
                                 signal_classes=["content", "tracker", "tls"],
                                 keyword_count=9, html_sha256="b" * 64),
                        base_row(domain="live.judi.xyz", triage_status="live_candidate",
                                 signal_classes=["content"], keyword_count=1,
                                 html_sha256="c" * 64),
                    ]
                )
                # status wins over richer-but-dead signal counts
                self.assertEqual(row["domain"], "live.judi.xyz")
                self.assertEqual(row["triage_status"], "live_candidate")

    def test_more_signal_classes_wins_within_same_status(self) -> None:
        row = self._winner(
            [
                base_row(domain="one.judi.xyz", signal_classes=["content"],
                         keyword_count=5, html_sha256="b" * 64),
                base_row(domain="three.judi.xyz", signal_classes=["content", "tracker", "tls"],
                         keyword_count=1, html_sha256="c" * 64),
            ]
        )
        self.assertEqual(row["domain"], "three.judi.xyz")

    def test_more_keywords_wins_when_signals_tie(self) -> None:
        row = self._winner(
            [
                base_row(domain="few.judi.xyz", keyword_hits=["slot"], keyword_count=1,
                         html_sha256="b" * 64),
                base_row(domain="many.judi.xyz",
                         keyword_hits=["slot", "gacor", "rtp"], keyword_count=3,
                         html_sha256="c" * 64),
            ]
        )
        self.assertEqual(row["domain"], "many.judi.xyz")

    def test_newer_discovered_at_wins_on_full_tie(self) -> None:
        row = self._winner(
            [
                base_row(domain="old.judi.xyz", discovered_at="2026-12-05T08:00:00+07:00",
                         html_sha256="b" * 64),
                base_row(domain="new.judi.xyz", discovered_at="2026-12-05T09:30:00+07:00",
                         html_sha256="c" * 64),
            ]
        )
        self.assertEqual(row["domain"], "new.judi.xyz")

    def test_dedupe_is_across_input_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            first = write_jsonl(tmp_path / "a.jsonl", [base_row(domain="x.judi.xyz", signal_classes=["content"])])
            second = write_jsonl(
                tmp_path / "b.jsonl",
                [base_row(domain="y.judi.xyz", signal_classes=["content", "tracker", "tls"])],
            )
            out = tmp_path / "out.csv"
            _, summary = dc.compile_dataset(
                [str(first), str(second)], out, tmp_path / "summary.json"
            )
            _, rows = read_csv(out)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["domain"], "y.judi.xyz")
            self.assertEqual(summary["total_input_rows"], 2)
            self.assertEqual(summary["unique_etld1_rows"], 1)
            self.assertEqual(summary["duplicates_removed"], 1)

    def test_glob_input_expands(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            write_jsonl(tmp_path / "enriched.00.jsonl", [base_row(domain="a.xyz")])
            write_jsonl(
                tmp_path / "enriched.01.jsonl",
                [base_row(domain="b.xyz", html_sha256="d" * 64)],
            )
            out = tmp_path / "out.csv"
            _, summary = dc.compile_dataset(
                [str(tmp_path / "enriched.*.jsonl")], out, tmp_path / "summary.json"
            )
            self.assertEqual(summary["unique_etld1_rows"], 2)


class TestSorting(unittest.TestCase):
    def test_sort_order_is_status_then_signal_then_keywords_then_etld1(self) -> None:
        rows = [
            base_row(etld1="dead10.xyz", domain="dead10.xyz", triage_status="dead",
                     signal_classes=[], keyword_count=0, html_sha256="1" * 64),
            base_row(etld1="parked1.xyz", domain="parked1.xyz", triage_status="parked",
                     signal_classes=["content"], keyword_count=2, html_sha256="2" * 64),
            base_row(etld1="zeta.xyz", domain="zeta.xyz", triage_status="live_candidate",
                     signal_classes=["content"], keyword_count=1, html_sha256="3" * 64),
            base_row(etld1="alpha.xyz", domain="alpha.xyz", triage_status="live_candidate",
                     signal_classes=["content"], keyword_count=1, html_sha256="4" * 64),
            base_row(etld1="rich.xyz", domain="rich.xyz", triage_status="live_candidate",
                     signal_classes=["content", "tracker", "tls"], keyword_count=1,
                     html_sha256="5" * 64),
            base_row(etld1="chatty.xyz", domain="chatty.xyz", triage_status="live_candidate",
                     signal_classes=["content"], keyword_count=9, html_sha256="6" * 64),
            base_row(etld1="err1.xyz", domain="err1.xyz", triage_status="error",
                     signal_classes=[], keyword_count=0, html_sha256="7" * 64),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            src = write_jsonl(tmp_path / "in.jsonl", rows)
            out = tmp_path / "out.csv"
            dc.compile_dataset([str(src)], out, tmp_path / "summary.json")
            _, written = read_csv(out)

        order = [row["etld1"] for row in written]
        self.assertEqual(
            order,
            [
                "rich.xyz",      # live, 3 signal classes
                "chatty.xyz",    # live, 1 class, 9 keywords
                "alpha.xyz",     # live, 1 class, 1 keyword, etld1 ascending
                "zeta.xyz",
                "parked1.xyz",   # parked after all live
                "dead10.xyz",    # dead
                "err1.xyz",      # error last
            ],
        )

    def test_output_is_deterministic_across_input_order(self) -> None:
        forward = [
            base_row(domain="a.xyz", html_sha256="1" * 64),
            base_row(domain="b.xyz", html_sha256="2" * 64),
            base_row(domain="c.xyz", html_sha256="3" * 64),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            outs = []
            for name, rows in (("fwd", forward), ("rev", list(reversed(forward)))):
                src = write_jsonl(tmp_path / f"{name}.jsonl", rows)
                out = tmp_path / f"{name}.csv"
                dc.compile_dataset([str(src)], out, tmp_path / f"{name}.json")
                outs.append(out.read_text(encoding="utf-8"))
            self.assertEqual(outs[0], outs[1])


class TestSummary(unittest.TestCase):
    def _compile(self, rows: list[dict]) -> tuple[list[dict], dict]:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            src = write_jsonl(tmp_path / "in.jsonl", rows)
            out = tmp_path / "out.csv"
            summary_path = tmp_path / "summary.json"
            dc.compile_dataset([str(src)], out, summary_path)
            with open(summary_path, encoding="utf-8") as handle:
                summary = json.load(handle)
            _, written = read_csv(out)
            return written, summary

    def test_counts_and_timestamps(self) -> None:
        rows = [
            base_row(etld1="a.xyz", domain="a.xyz", triage_status="live_candidate",
                     html_sha256="a" * 64),
            base_row(etld1="b.xyz", domain="b.xyz", triage_status="live_candidate",
                     html_sha256="b" * 64),
            base_row(etld1="c.xyz", domain="c.xyz", triage_status="parked",
                     html_sha256="c" * 64),
            base_row(etld1="d.xyz", domain="d.xyz", triage_status="dead",
                     html_sha256="d" * 64),
            # duplicate of a.xyz through a subdomain, richer — removed
            base_row(domain="www2.a.xyz", triage_status="live_candidate",
                     signal_classes=["content", "tracker", "tls"], html_sha256="e" * 64),
        ]
        _, summary = self._compile(rows)

        self.assertEqual(summary["total_input_rows"], 5)
        self.assertEqual(summary["unique_etld1_rows"], 4)
        self.assertEqual(summary["duplicates_removed"], 1)
        self.assertEqual(summary["by_triage_status"]["live_candidate"], 2)
        self.assertEqual(summary["by_triage_status"]["parked"], 1)
        self.assertEqual(summary["by_triage_status"]["dead"], 1)
        self.assertEqual(summary["by_triage_status"]["error"], 0)

        generated = datetime.fromisoformat(summary["generated_at"])
        self.assertIsNotNone(generated.tzinfo)
        self.assertTrue(summary["generated_at"].endswith("+07:00"), summary["generated_at"])

    def test_multi_signal_requires_two_independent_classes(self) -> None:
        rows = [
            # two independent classes: counts
            base_row(etld1="two.xyz", domain="two.xyz",
                     signal_classes=["content", "tracker"], html_sha256="1" * 64),
            # three weak classes only: must NOT count even though len()==3
            base_row(etld1="weak.xyz", domain="weak.xyz",
                     signal_classes=["ns_pair", "shared_ip", "asn"],
                     weak_signal_only=True, html_sha256="2" * 64),
            # one independent + one weak: not two independent classes
            base_row(etld1="mixed.xyz", domain="mixed.xyz",
                     signal_classes=["tracker", "ns_pair"], html_sha256="3" * 64),
            # rich but parked: not a live candidate
            base_row(etld1="parked.xyz", domain="parked.xyz", triage_status="parked",
                     signal_classes=["content", "tracker"], html_sha256="4" * 64),
        ]
        _, summary = self._compile(rows)
        self.assertEqual(summary["multi_signal_candidates"], 1)

    def test_weak_signal_only_derived_when_absent(self) -> None:
        normalize = dc.normalize_row(
            {"domain": "w.xyz", "triage_status": "live_candidate",
             "signal_classes": ["NS Pair", "shared-ip"]}
        )
        self.assertTrue(normalize["weak_signal_only"])

    def test_shared_html_hashes_groups_copied_pages(self) -> None:
        duplicate_hash = "f" * 64
        rows = [
            base_row(etld1="copy1.xyz", domain="copy1.xyz", html_sha256=duplicate_hash),
            base_row(etld1="copy2.xyz", domain="copy2.xyz", html_sha256=duplicate_hash),
            base_row(etld1="copy3.xyz", domain="copy3.xyz", html_sha256=duplicate_hash),
            base_row(etld1="unique.xyz", domain="unique.xyz", html_sha256="e" * 64),
            base_row(etld1="nohash.xyz", domain="nohash.xyz", html_sha256=None),
        ]
        _, summary = self._compile(rows)

        shared = summary["shared_html_hashes"]
        self.assertIn(duplicate_hash, shared)
        self.assertEqual(shared[duplicate_hash], ["copy1.xyz", "copy2.xyz", "copy3.xyz"])
        self.assertNotIn("e" * 64, shared)          # a single page is not shared
        self.assertEqual(len(shared), 1)
        self.assertNotIn("", shared)                # missing hashes never group

    def test_shared_hash_uses_surviving_row_after_dedupe(self) -> None:
        """A removed duplicate must not contribute its eTLD+1 to the hash map."""
        rows = [
            base_row(etld1="keep.xyz", domain="live.keep.xyz", triage_status="live_candidate",
                     html_sha256="a" * 64),
            base_row(etld1="keep.xyz", domain="dead.keep.xyz", triage_status="dead",
                     html_sha256="b" * 64),
            base_row(etld1="other.xyz", domain="other.xyz", html_sha256="b" * 64),
        ]
        _, summary = self._compile(rows)
        self.assertEqual(summary["shared_html_hashes"], {})


class TestOptionalFields(unittest.TestCase):
    def test_sparse_row_compiles_with_empty_cells(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            src = write_jsonl(
                tmp_path / "in.jsonl",
                [{"domain": "sparse.xyz", "triage_status": "error"}],
            )
            out = tmp_path / "out.csv"
            _, summary = dc.compile_dataset([str(src)], out, tmp_path / "summary.json")
            _, rows = read_csv(out)
            row = rows[0]
            self.assertEqual(row["domain"], "sparse.xyz")
            self.assertEqual(row["etld1"], "sparse.xyz")
            self.assertEqual(row["http_status"], "")
            self.assertEqual(row["redirect_hops"], "")
            self.assertEqual(row["registrar"], "")
            self.assertEqual(row["whois_created"], "")
            self.assertEqual(row["keyword_hits"], "")
            self.assertEqual(row["keyword_count"], "0")
            self.assertEqual(row["signal_classes"], "")
            self.assertEqual(row["weak_signal_only"], "false")
            self.assertEqual(summary["multi_signal_candidates"], 0)

    def test_null_values_are_treated_as_absent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            src = write_jsonl(
                tmp_path / "in.jsonl",
                [base_row(page_title=None, server_header=None, favicon_mmh3=None,
                          whois_created=None, evidence_dir=None)],
            )
            out = tmp_path / "out.csv"
            dc.compile_dataset([str(src)], out, tmp_path / "summary.json")
            _, rows = read_csv(out)
            for column in ("page_title", "server_header", "favicon_mmh3",
                           "whois_created", "evidence_dir"):
                self.assertEqual(rows[0][column], "", column)

    def test_scalar_list_fields_are_accepted(self) -> None:
        """A stage that writes ``"keyword_hits": "slot gacor"`` must not crash."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            src = write_jsonl(
                tmp_path / "in.jsonl",
                [base_row(keyword_hits="slot gacor", signal_classes="tracker",
                          a_records="1.2.3.4")],
            )
            out = tmp_path / "out.csv"
            dc.compile_dataset([str(src)], out, tmp_path / "summary.json")
            _, rows = read_csv(out)
            self.assertEqual(rows[0]["keyword_hits"], "slot gacor")
            self.assertEqual(rows[0]["keyword_count"], "1")
            self.assertEqual(rows[0]["signal_classes"], "tracker")
            self.assertEqual(rows[0]["a_records"], "1.2.3.4")

    def test_comma_separated_string_is_split(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            src = write_jsonl(
                tmp_path / "in.jsonl",
                [base_row(ns_records="ns1.example.com, ns2.example.com")],
            )
            out = tmp_path / "out.csv"
            dc.compile_dataset([str(src)], out, tmp_path / "summary.json")
            _, rows = read_csv(out)
            self.assertEqual(rows[0]["ns_records"], "ns1.example.com;ns2.example.com")

    def test_row_without_domain_is_dropped(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            src = write_jsonl(
                tmp_path / "in.jsonl",
                [base_row(domain="", etld1="", html_sha256="a" * 64),
                 base_row(domain="ok.xyz", etld1="ok.xyz")],
            )
            out = tmp_path / "out.csv"
            _, summary = dc.compile_dataset([str(src)], out, tmp_path / "summary.json")
            _, rows = read_csv(out)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["domain"], "ok.xyz")
            self.assertEqual(summary["total_input_rows"], 2)
            self.assertEqual(summary["unique_etld1_rows"], 1)

    def test_malformed_json_line_is_skipped_not_fatal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            src = tmp_path / "in.jsonl"
            src.write_text(
                json.dumps(base_row(domain="one.xyz", etld1="one.xyz")) + "\n"
                + '{"domain": "two.xyz", "signal_cla\n'          # truncated line
                + json.dumps(base_row(domain="three.xyz", etld1="three.xyz")) + "\n",
                encoding="utf-8",
            )
            out = tmp_path / "out.csv"
            _, summary = dc.compile_dataset([str(src)], out, tmp_path / "summary.json")
            _, rows = read_csv(out)
            self.assertEqual([r["domain"] for r in rows], ["one.xyz", "three.xyz"])
            self.assertEqual(summary["total_input_rows"], 2)

    def test_empty_input_file_yields_header_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            src = tmp_path / "in.jsonl"
            src.write_text("", encoding="utf-8")
            out = tmp_path / "out.csv"
            _, summary = dc.compile_dataset([str(src)], out, tmp_path / "summary.json")
            header, rows = read_csv(out)
            self.assertEqual(header, dc.COLUMNS)
            self.assertEqual(rows, [])
            self.assertEqual(summary["total_input_rows"], 0)
            self.assertEqual(summary["unique_etld1_rows"], 0)
            self.assertEqual(summary["duplicates_removed"], 0)
            self.assertEqual(summary["shared_html_hashes"], {})


class TestCli(unittest.TestCase):
    def test_main_writes_defaults_to_given_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            src = write_jsonl(tmp_path / "in.jsonl", [base_row()])
            out = tmp_path / "nested" / "dataset.csv"
            summary = tmp_path / "nested" / "summary.json"
            buffer = io.StringIO()
            with contextlib.redirect_stdout(buffer):
                rc = dc.main(["--inputs", str(src), "--output", str(out),
                              "--summary", str(summary)])
            self.assertEqual(rc, 0)
            self.assertIn("wrote 1 rows", buffer.getvalue())
            self.assertTrue(out.is_file())
            self.assertTrue(summary.is_file())
            header, _ = read_csv(out)
            self.assertEqual(header, dc.COLUMNS)

    def test_missing_input_returns_exit_2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            with contextlib.redirect_stderr(io.StringIO()) as err:
                rc = dc.main([
                    "--inputs", str(tmp_path / "absent.jsonl"),
                    "--output", str(tmp_path / "o.csv"),
                    "--summary", str(tmp_path / "s.json"),
                ])
            self.assertEqual(rc, 2)
            self.assertIn("input not found", err.getvalue())

    def test_glob_with_no_match_returns_exit_2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            with contextlib.redirect_stderr(io.StringIO()):
                rc = dc.main([
                    "--inputs", str(tmp_path / "enriched.*.jsonl"),
                    "--output", str(tmp_path / "o.csv"),
                    "--summary", str(tmp_path / "s.json"),
                ])
            self.assertEqual(rc, 2)


class TestRunPipelineCommands(unittest.TestCase):
    """The wrapper's argv building is pure, so it can be asserted without spawning."""

    def test_stage_order_and_flags(self) -> None:
        sys.path.insert(0, str(CRAWLER_DIR))
        import run_pipeline as rp

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            commands = rp.build_commands(
                scripts_dir=tmp_path,
                inputs=["state/seeds.txt"],
                output_csv=str(tmp_path / "out" / "dataset.csv"),
                work_dir=tmp_path / "work",
                concurrency=8,
                timeout=20,
                capture_evidence=True,
                seed_source="netra-expand",
            )
            self.assertEqual(len(commands), 4)
            names = [Path(cmd[1]).name for cmd in commands]
            self.assertEqual(
                names,
                ["seed_harvester.py", "passive_fetcher.py",
                 "signal_extractor.py", "dataset_compiler.py"],
            )
            fetch = " ".join(commands[1])
            self.assertIn("--concurrency 8", fetch)
            self.assertIn("--timeout 20", fetch)
            self.assertIn("--capture-evidence", fetch)
            harvest = " ".join(commands[0])
            self.assertIn("--seed-source netra-expand", harvest)
            compile_cmd = " ".join(commands[3])
            self.assertIn("--summary", compile_cmd)
            self.assertIn("osint_crawl_summary.json", compile_cmd)

    def test_optional_flags_are_omitted_when_unset(self) -> None:
        sys.path.insert(0, str(CRAWLER_DIR))
        import run_pipeline as rp

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            commands = rp.build_commands(
                scripts_dir=tmp_path,
                inputs=["a.txt"],
                output_csv=str(tmp_path / "d.csv"),
                work_dir=tmp_path / "work",
                concurrency=None,
                timeout=None,
                capture_evidence=False,
                seed_source=None,
            )
            joined = " ".join(" ".join(cmd) for cmd in commands)
            self.assertNotIn("--concurrency", joined)
            self.assertNotIn("--timeout", joined)
            self.assertNotIn("--capture-evidence", joined)
            self.assertNotIn("--seed-source", joined)

    def test_evidence_flag_matches_the_real_fetcher_cli(self) -> None:
        """passive_fetcher.py spells it --evidence-root; a typo exits 2 at runtime."""
        sys.path.insert(0, str(CRAWLER_DIR))
        import run_pipeline as rp

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            commands = rp.build_commands(
                scripts_dir=tmp_path,
                inputs=["a.txt"],
                output_csv=str(tmp_path / "d.csv"),
                work_dir=tmp_path / "work",
                concurrency=None,
                timeout=None,
                capture_evidence=True,
                seed_source=None,
            )
            fetch = " ".join(commands[1])
            self.assertIn("--evidence-root", fetch)
            self.assertNotIn("--evidence-dir", fetch)

    def test_compiler_stage_is_last_and_reads_enriched(self) -> None:
        sys.path.insert(0, str(CRAWLER_DIR))
        import run_pipeline as rp

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            commands = rp.build_commands(
                scripts_dir=tmp_path,
                inputs=["a.txt"],
                output_csv=str(tmp_path / "o" / "d.csv"),
                work_dir=tmp_path / "work",
                concurrency=None,
                timeout=None,
                capture_evidence=False,
                seed_source=None,
            )
            self.assertEqual(Path(commands[-1][1]).name, "dataset_compiler.py")
            self.assertIn(str(tmp_path / "work" / "enriched.jsonl"), " ".join(commands[-1]))

    def test_plan_stages_groups_without_shards(self) -> None:
        sys.path.insert(0, str(CRAWLER_DIR))
        import run_pipeline as rp

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            commands = rp.build_commands(
                scripts_dir=tmp_path,
                inputs=["a.txt"],
                output_csv=str(tmp_path / "d.csv"),
                work_dir=tmp_path / "work",
                concurrency=None,
                timeout=None,
                capture_evidence=False,
                seed_source=None,
            )
            stages = rp.plan_stages(commands, tmp_path / "work")
            self.assertEqual([name for name, _ in stages],
                             ["harvest", "fetch", "extract", "compile"])
            self.assertEqual([len(jobs) for _, jobs in stages], [1, 1, 1, 1])

    def test_plan_stages_splits_fetch_per_shard(self) -> None:
        """Shard naming must match what seed_harvester.py writes: shard_001.jsonl."""
        sys.path.insert(0, str(CRAWLER_DIR))
        import run_pipeline as rp

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            work = tmp_path / "work"
            (work / "shards").mkdir(parents=True, exist_ok=True)
            for number in (1, 2, 3):
                (work / "shards" / f"shard_{number:03d}.jsonl").write_text("", encoding="utf-8")

            commands = rp.build_commands(
                scripts_dir=tmp_path,
                inputs=["a.txt"],
                output_csv=str(tmp_path / "d.csv"),
                work_dir=work,
                concurrency=4,
                timeout=10,
                capture_evidence=False,
                seed_source=None,
            )
            stages = dict(rp.plan_stages(commands, work))
            self.assertEqual(len(stages["fetch"]), 3)
            self.assertEqual(len(stages["harvest"]), 1)
            self.assertEqual(len(stages["extract"]), 1)
            # each fetch job gets its own output file, so none overwrites another
            outputs = {job[job.index("--output") + 1] for job in stages["fetch"]}
            self.assertEqual(len(outputs), 3)
            inputs = {job[job.index("--input") + 1] for job in stages["fetch"]}
            self.assertEqual(len(inputs), 3)

    def test_plan_stages_rejects_a_wrong_stage_count(self) -> None:
        sys.path.insert(0, str(CRAWLER_DIR))
        import run_pipeline as rp

        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                rp.plan_stages([["python", "a.py"], ["python", "b.py"]], Path(tmp))

    def test_merge_fetched_concatenates_shard_outputs(self) -> None:
        sys.path.insert(0, str(CRAWLER_DIR))
        import run_pipeline as rp

        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            (work / "fetched.00.jsonl").write_text('{"domain": "a.xyz"}\n', encoding="utf-8")
            (work / "fetched.01.jsonl").write_text('{"domain": "b.xyz"}\n', encoding="utf-8")
            rp.merge_fetched(work)
            merged = (work / "fetched.jsonl").read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(merged), 2)
            self.assertIn('{"domain": "a.xyz"}', merged[0])
            self.assertIn('{"domain": "b.xyz"}', merged[1])

    def test_merge_fetched_is_a_noop_without_shards(self) -> None:
        sys.path.insert(0, str(CRAWLER_DIR))
        import run_pipeline as rp

        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            (work / "fetched.jsonl").write_text('{"domain": "a.xyz"}\n', encoding="utf-8")
            rp.merge_fetched(work)
            self.assertEqual(
                (work / "fetched.jsonl").read_text(encoding="utf-8"),
                '{"domain": "a.xyz"}\n',
            )

    def test_missing_stage_scripts_reports_setup_failure(self) -> None:
        sys.path.insert(0, str(CRAWLER_DIR))
        import run_pipeline as rp

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            seed = tmp_path / "seeds.txt"
            seed.write_text("judi.xyz\n", encoding="utf-8")
            with contextlib.redirect_stderr(io.StringIO()) as err:
                rc = rp.run_pipeline(
                    inputs=[str(seed)],
                    output_csv=str(tmp_path / "d.csv"),
                    work_dir=str(tmp_path / "work"),
                    scripts_dir=tmp_path,
                )
            self.assertEqual(rc, 2)
            self.assertIn("missing stage script", err.getvalue())


class TestUnitHelpers(unittest.TestCase):
    def test_triage_rank_orders_known_statuses(self) -> None:
        self.assertLess(dc.triage_rank("live_candidate"), dc.triage_rank("parked"))
        self.assertLess(dc.triage_rank("parked"), dc.triage_rank("dead"))
        self.assertLess(dc.triage_rank("dead"), dc.triage_rank("error"))
        self.assertEqual(dc.triage_rank("nonsense"), dc.UNKNOWN_TRIAGE_RANK)
        self.assertEqual(dc.triage_rank(""), dc.UNKNOWN_TRIAGE_RANK)

    def test_independent_signal_classes_drops_weak_aliases(self) -> None:
        got = dc.independent_signal_classes(
            ["content", "NS-Pair", "tracker", "shared ip", "asn", "content"]
        )
        self.assertEqual(got, ["content", "tracker"])

    def test_as_int_handles_strings_and_bools(self) -> None:
        self.assertEqual(dc._as_int("200"), 200)
        self.assertEqual(dc._as_int("3.0"), 3)
        self.assertEqual(dc._as_int(None, 0), 0)
        self.assertEqual(dc._as_int("", 7), 7)
        self.assertEqual(dc._as_int("not-a-number", 5), 5)
        self.assertEqual(dc._as_int(True, 9), 9)

    def test_parse_instant_handles_z_and_naive(self) -> None:
        self.assertIsNotNone(dc._parse_instant("2026-12-05T10:00:00Z"))
        naive = dc._parse_instant("2026-12-05T10:00:00")
        self.assertEqual(naive.tzinfo, WIB)
        self.assertIsNone(dc._parse_instant("whenever"))
        self.assertIsNone(dc._parse_instant(None))


if __name__ == "__main__":
    unittest.main(verbosity=2)
