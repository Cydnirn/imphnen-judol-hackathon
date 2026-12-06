#!/usr/bin/env python3
"""Unit tests for the Stage 1 passive OSINT seed harvester.

Run from the repository root:

    python3 -m unittest scripts/tests/test_seed_harvester.py

No test touches the network: the crt.sh path is exercised with a mocked
`urllib.request.urlopen`, both on success and on each way it is known to fail.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
import urllib.error
from datetime import datetime
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from crawler import schema, seed_harvester as sh  # noqa: E402


class _FakeResponse:
    """Minimal stand-in for the http.client response urlopen returns."""

    def __init__(self, payload: bytes) -> None:
        self._payload = payload

    def read(self) -> bytes:
        return self._payload

    def __enter__(self) -> "_FakeResponse":
        return self

    def __exit__(self, *exc_info: object) -> None:
        return None


def run_cli(argv: list[str]) -> tuple[int, str, str]:
    out_buf = io.StringIO()
    err_buf = io.StringIO()
    with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
        rc = sh.main(argv)
    return rc, out_buf.getvalue(), err_buf.getvalue()


def read_jsonl(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


# --------------------------------------------------------------------------- #
# schema
# --------------------------------------------------------------------------- #
class TestTimeBase(unittest.TestCase):
    def test_wib_offset_is_seven_hours(self) -> None:
        offset = schema.WIB.utcoffset(None)
        self.assertIsNotNone(offset)
        self.assertEqual(offset.total_seconds(), 7 * 3600)

    def test_now_iso_is_wib_iso8601_with_offset(self) -> None:
        stamp = schema.now_iso()
        self.assertTrue(stamp.endswith("+07:00"), stamp)
        parsed = datetime.fromisoformat(stamp)
        self.assertIsNotNone(parsed.tzinfo)
        self.assertEqual(parsed.utcoffset().total_seconds(), 7 * 3600)
        self.assertEqual(len(stamp), len("2026-12-05T10:00:00+07:00"))


class TestCsvColumns(unittest.TestCase):
    def test_exact_order(self) -> None:
        expected = [
            "domain", "etld1", "seed_source", "discovered_at", "triage_status",
            "http_status", "final_url", "redirect_hops", "server_header",
            "page_title", "keyword_hits", "keyword_count", "html_sha256",
            "a_records", "ns_records", "registrar", "whois_created",
            "tls_san_domains", "favicon_mmh3", "tracker_ids", "signal_classes",
            "weak_signal_only", "evidence_dir",
        ]
        self.assertEqual(schema.CSV_COLUMNS, expected)
        self.assertEqual(len(schema.CSV_COLUMNS), len(set(schema.CSV_COLUMNS)))

    def test_stage_one_fields_are_all_columns(self) -> None:
        for field in sh.SEED_FIELDS:
            with self.subTest(field=field):
                self.assertIn(field, schema.CSV_COLUMNS)


class TestNormalizeDomain(unittest.TestCase):
    def test_scheme_www_port_path_query_fragment(self) -> None:
        cases = {
            "https://WWW.Slot123.XYZ:8443/login?ref=1#top": "slot123.xyz",
            "http://example.co.id/path/to/page?x=1": "example.co.id",
            "www.sub.domain.net.": "sub.domain.net",
            "  UPPER.CASE.COM:443  ": "upper.case.com",
            "bare-domain.org": "bare-domain.org",
            "https://user:pass@secret.example.com/x": "secret.example.com",
            "example.com:8080": "example.com",
            "example.com.": "example.com",
            "HTTPS://EXAMPLE.COM//": "example.com",
            "http://example.com#fragment": "example.com",
            "https://www.www.double.com/": "double.com",
            "https://example.web.id/a/b?c=d#e": "example.web.id",
            "slot-123.xyz.": "slot-123.xyz",
            "a1.b2.co.id": "a1.b2.co.id",
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(schema.normalize_domain(raw), expected)

    def test_invalid_inputs_return_empty_string(self) -> None:
        for bad in (
            "", "   ", "\t\n", "localhost", "https://", "http://www.", "bad_host.com",
            "-dash.com", "dash-.com", "a..b.com", ".com", "example.c", "example",
            "[::1]", "https://[2001:db8::1]/", "exa mple.com", "sub.123",
            "example.com:notaport", " ", "example..com",
        ):
            with self.subTest(bad=bad):
                self.assertEqual(schema.normalize_domain(bad), "")

    def test_non_string_returns_empty_string(self) -> None:
        for bad in (None, 42, 3.5, b"example.com", ["example.com"]):
            with self.subTest(bad=bad):
                self.assertEqual(schema.normalize_domain(bad), "")  # type: ignore[arg-type]

    def test_idn_is_punycoded(self) -> None:
        self.assertEqual(schema.normalize_domain("https://münchen.de/"), "xn--mnchen-3ya.de")

    def test_idempotent(self) -> None:
        for raw in ("https://WWW.X.Example.CO.ID:443/p?a=1", "slot123.xyz", "a.b.net."):
            once = schema.normalize_domain(raw)
            with self.subTest(raw=raw):
                self.assertEqual(schema.normalize_domain(once), once)


class TestExtractEtld1(unittest.TestCase):
    def test_plain_and_indonesian_suffixes(self) -> None:
        cases = {
            "slug-slot.xyz": "slug-slot.xyz",
            "www.example.com": "example.com",
            "a.b.example.com": "example.com",
            "example.co.id": "example.co.id",
            "m.example.co.id": "example.co.id",
            "https://deep.sub.example.my.id/path": "example.my.id",
            "example.web.id": "example.web.id",
            "example.biz.id": "example.biz.id",
            "example.or.id": "example.or.id",
            "example.ac.id": "example.ac.id",
            "example.go.id": "example.go.id",
            "example.sch.id": "example.sch.id",
            "example.co.uk": "example.co.uk",
            "shop.example.com.au": "example.com.au",
            "example.com.sg": "example.com.sg",
            "example.com.my": "example.com.my",
            "example.ponpes.id": "example.ponpes.id",
            "example.desa.id": "example.desa.id",
            "sub.slot123.xyz:8443/x": "slot123.xyz",
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(schema.extract_etld1(raw), expected)

    def test_subdomains_collapse_to_one_registrable_domain(self) -> None:
        hosts = ["login.slot-a.xyz", "www.slot-a.xyz", "api.slot-a.xyz", "slot-a.xyz"]
        self.assertEqual({schema.extract_etld1(h) for h in hosts}, {"slot-a.xyz"})

    def test_bare_suffix_or_invalid_has_no_etld1(self) -> None:
        # A two-label suffix alone is a public suffix, not a registrable domain.
        for bad in ("co.id", "my.id", "com", "", "not a domain", "https://"):
            with self.subTest(bad=bad):
                self.assertEqual(schema.extract_etld1(bad), "")

    def test_idempotent_on_its_own_output(self) -> None:
        etld = schema.extract_etld1("deep.a.b.example.co.id")
        self.assertEqual(schema.extract_etld1(etld), etld)


# --------------------------------------------------------------------------- #
# input readers
# --------------------------------------------------------------------------- #
class TestInputReaders(unittest.TestCase):
    def test_txt_skips_comments_and_blank_lines(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "seeds.txt"
            path.write_text(
                "# header comment\n"
                "\n"
                "https://WWW.Alpha-Slot.xyz/login\n"
                "   beta.org   # inline note\n"
                "\tgamma.co.id\t\n"
                "delta.net/#/route\n",
                encoding="utf-8",
            )
            self.assertEqual(
                sh.read_input(path),
                ["https://WWW.Alpha-Slot.xyz/login", "beta.org", "gamma.co.id",
                 "delta.net/#/route"],
            )

    def test_csv_prefers_domain_or_url_column(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "seeds.csv"
            path.write_text(
                "id,url,note\n"
                '1,https://www.one-slot.xyz/a,"first"\n'
                "2,two-slot.net,\n"
                "3,,\n"
                "4,three.co.id/x,last\n",
                encoding="utf-8",
            )
            self.assertEqual(
                sh.read_input(path),
                ["https://www.one-slot.xyz/a", "two-slot.net", "three.co.id/x"],
            )

    def test_csv_without_header_uses_first_column(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bare.csv"
            path.write_text("alpha.xyz,note one\nbeta.xyz,note two\n", encoding="utf-8")
            self.assertEqual(sh.read_input(path), ["alpha.xyz", "beta.xyz"])

    def test_tsv_is_read_as_tab_delimited(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "seeds.tsv"
            path.write_text("domain\tnote\ntab-slot.xyz\tx\n", encoding="utf-8")
            self.assertEqual(sh.read_input(path), ["tab-slot.xyz"])

    def test_json_array_document_is_read(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "export.json"
            path.write_text(
                json.dumps([
                    {"domain": "arr-one.xyz"},
                    {"url": "https://www.arr-two.co.id/x"},
                    "arr-three.net",
                    {"note": "no host"},
                    7,
                ]),
                encoding="utf-8",
            )
            rc, _, err = run_cli([
                "--input", str(path), "--output", str(Path(tmp) / "out.jsonl"),
            ])
            self.assertEqual(rc, 0, err)
            self.assertEqual(
                [r["domain"] for r in read_jsonl(Path(tmp) / "out.jsonl")],
                ["arr-one.xyz", "arr-two.co.id", "arr-three.net"],
            )
            self.assertIn("skipped", err)

    def test_jsonl_reads_domain_url_or_host(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "seeds.jsonl"
            path.write_text(
                '{"domain": "j1.xyz"}\n'
                '{"url": "https://www.j2.xyz/login"}\n'
                '{"host": "j3.co.id"}\n'
                '{"note": "no host key"}\n'
                "\n"
                '{"domain": ""}\n'
                "not json at all\n",
                encoding="utf-8",
            )
            rc, out, err = run_cli([
                "--input", str(path), "--output", str(Path(tmp) / "out.jsonl"),
            ])
            self.assertEqual(rc, 0, err)
            self.assertEqual(
                [r["domain"] for r in read_jsonl(Path(tmp) / "out.jsonl")],
                ["j1.xyz", "j2.xyz", "j3.co.id"],
            )
            self.assertIn("no domain/url/host", err)
            self.assertIn("not JSON", err)


# --------------------------------------------------------------------------- #
# harvest + dedup
# --------------------------------------------------------------------------- #
class TestHarvestAndDedup(unittest.TestCase):
    def test_cross_format_dedup_keeps_first_sighting(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.txt").write_text(
                "https://WWW.Slot-One.xyz/login\nslot-one.xyz\n", encoding="utf-8")
            (root / "b.csv").write_text(
                "domain\nsub.slot-one.xyz\nslot-two.co.id\n", encoding="utf-8")
            (root / "c.jsonl").write_text(
                '{"domain": "www.slot-two.co.id"}\n'
                '{"url": "https://slot-three.net/x"}\n',
                encoding="utf-8",
            )
            out = root / "seeds.jsonl"
            rc, stdout, err = run_cli([
                "--input", str(root / "a.txt"),
                "--input", str(root / "b.csv"),
                "--input", str(root / "c.jsonl"),
                "--output", str(out),
                "--seed-source", "unit-test",
            ])
            self.assertEqual(rc, 0, err)
            records = read_jsonl(out)
            self.assertEqual([r["domain"] for r in records],
                             ["slot-one.xyz", "slot-two.co.id", "slot-three.net"])
            self.assertEqual([r["etld1"] for r in records],
                             ["slot-one.xyz", "slot-two.co.id", "slot-three.net"])
            for record in records:
                self.assertEqual(set(record),
                                 {"domain", "etld1", "seed_source", "discovered_at"})
                self.assertEqual(record["seed_source"], "unit-test")
                self.assertRegex(record["discovered_at"],
                                 r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+07:00$")
            self.assertIn("duplicate in input", stdout)

    def test_subdomains_collapse_and_report(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "subs.txt").write_text(
                "a.slot.xyz\nb.slot.xyz\nslot.xyz\nc.other.co.id\nd.other.co.id\n",
                encoding="utf-8",
            )
            out = root / "out.jsonl"
            rc, stdout, err = run_cli([
                "--input", str(root / "subs.txt"), "--output", str(out),
            ])
            self.assertEqual(rc, 0, err)
            records = read_jsonl(out)
            self.assertEqual([r["domain"] for r in records], ["a.slot.xyz", "c.other.co.id"])
            self.assertEqual([r["etld1"] for r in records], ["slot.xyz", "other.co.id"])
            # b.slot.xyz and d.other.co.id are extra subdomains; slot.xyz itself is
            # a plain duplicate, not a collapsed subdomain sighting.
            self.assertIn("collapsed 2 subdomain", stdout)

    def test_dedup_against_existing_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            existing = root / "existing.jsonl"
            existing.write_text(
                '{"domain": "old.xyz", "etld1": "old.xyz", "seed_source": "manual"}\n'
                '{"domain": "keep.xyz"}\n',
                encoding="utf-8",
            )
            before = existing.read_bytes()
            (root / "in.txt").write_text(
                "https://www.old.xyz/again\nnew.net\nkeep.xyz\n", encoding="utf-8")
            out = root / "fresh.jsonl"
            rc, stdout, err = run_cli([
                "--input", str(root / "in.txt"),
                "--output", str(out),
                "--existing", str(existing),
            ])
            self.assertEqual(rc, 0, err)
            self.assertEqual([r["domain"] for r in read_jsonl(out)], ["new.net"])
            self.assertIn("2 already in --existing", stdout)
            # --existing is read-only
            self.assertEqual(existing.read_bytes(), before)

    def test_incremental_run_merges_when_existing_equals_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = root / "seeds.jsonl"
            (root / "day1.txt").write_text("one.xyz\n", encoding="utf-8")
            rc, _, err = run_cli(["--input", str(root / "day1.txt"), "--output", str(out)])
            self.assertEqual(rc, 0, err)

            (root / "day2.txt").write_text("one.xyz\ntwo.xyz\n", encoding="utf-8")
            rc, _, err = run_cli([
                "--input", str(root / "day2.txt"), "--output", str(out),
                "--existing", str(out),
            ])
            self.assertEqual(rc, 0, err)
            self.assertEqual([r["domain"] for r in read_jsonl(out)], ["one.xyz", "two.xyz"])

            # A run with nothing new must not truncate the file it read.
            rc, _, err = run_cli([
                "--input", str(root / "day1.txt"), "--output", str(out),
                "--existing", str(out),
            ])
            self.assertEqual(rc, 0, err)
            self.assertEqual([r["domain"] for r in read_jsonl(out)], ["one.xyz", "two.xyz"])

    def test_unparseable_seeds_are_skipped_not_fatal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "mixed.txt").write_text(
                "good.xyz\nbad_host.com\nlocalhost\nhttps://\nalso-good.net\n",
                encoding="utf-8",
            )
            out = root / "out.jsonl"
            rc, _, err = run_cli(["--input", str(root / "mixed.txt"), "--output", str(out)])
            self.assertEqual(rc, 0, err)
            self.assertEqual([r["domain"] for r in read_jsonl(out)],
                             ["good.xyz", "also-good.net"])
            self.assertIn("unparseable seed", err)

    def test_no_input_is_an_error(self) -> None:
        rc, _, err = run_cli([])
        self.assertEqual(rc, 2)
        self.assertIn("nothing to harvest", err)

    def test_missing_input_path_is_an_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rc, _, err = run_cli(["--input", str(Path(tmp) / "absent.txt")])
            self.assertEqual(rc, 2)
            self.assertIn("input not found", err)

    def test_empty_result_removes_stale_output_but_not_existing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stale = root / "stale.jsonl"
            stale.write_text('{"domain": "old.xyz"}\n', encoding="utf-8")
            (root / "empty.txt").write_text("# only comments\n", encoding="utf-8")
            rc, _, _ = run_cli(["--input", str(root / "empty.txt"), "--output", str(stale)])
            self.assertEqual(rc, 0)
            self.assertFalse(stale.exists())

    def test_default_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cwd = Path.cwd()
            try:
                os.chdir(tmp)
                Path("in.txt").write_text("default-path.xyz\n", encoding="utf-8")
                rc, _, err = run_cli(["--input", "in.txt"])
                self.assertEqual(rc, 0, err)
                self.assertTrue(Path("state/crawl_seeds.jsonl").is_file())
            finally:
                os.chdir(cwd)


# --------------------------------------------------------------------------- #
# sharding
# --------------------------------------------------------------------------- #
class TestSharding(unittest.TestCase):
    def _harvest(self, root: Path, count: int, shard_size: int) -> list[Path]:
        seeds = "\n".join(f"site-{i:03d}.xyz" for i in range(count)) + "\n"
        (root / "many.txt").write_text(seeds, encoding="utf-8")
        rc, stdout, err = run_cli([
            "--input", str(root / "many.txt"),
            "--output", str(root / "all.jsonl"),
            "--shard-size", str(shard_size),
            "--shards-dir", str(root / "shards"),
        ])
        self.assertEqual(rc, 0, err)
        shards = sorted((root / "shards").glob("shard_*.jsonl"))
        # Every domain appears in exactly one shard.
        union = [r["domain"] for p in shards for r in read_jsonl(p)]
        self.assertEqual(sorted(union), sorted(r["domain"] for r in read_jsonl(root / "all.jsonl")))
        self.assertEqual(len(union), len(set(union)))
        return shards

    def test_exact_multiple(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            shards = self._harvest(Path(tmp), 10, 5)
            self.assertEqual([p.name for p in shards], ["shard_001.jsonl", "shard_002.jsonl"])
            self.assertEqual([len(read_jsonl(p)) for p in shards], [5, 5])

    def test_remainder_is_balanced(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            shards = self._harvest(Path(tmp), 10, 3)
            self.assertEqual(len(shards), 4)
            sizes = [len(read_jsonl(p)) for p in shards]
            self.assertEqual(sorted(sizes), [2, 2, 3, 3])
            self.assertLessEqual(max(sizes) - min(sizes), 1)
            self.assertEqual(sum(sizes), 10)
            for path in shards:
                self.assertLessEqual(len(read_jsonl(path)), 3)

    def test_single_shard_when_under_size(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            shards = self._harvest(Path(tmp), 3, 100)
            self.assertEqual([p.name for p in shards], ["shard_001.jsonl"])

    def test_no_shards_when_size_is_zero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "two.txt").write_text("a.xyz\nb.xyz\n", encoding="utf-8")
            rc, _, err = run_cli([
                "--input", str(root / "two.txt"),
                "--output", str(root / "out.jsonl"),
                "--shards-dir", str(root / "shards"),
            ])
            self.assertEqual(rc, 0, err)
            self.assertFalse((root / "shards").exists())

    def test_stale_shards_from_a_bigger_run_are_removed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shards_dir = root / "shards"
            shards_dir.mkdir()
            for leftover in ("shard_001.jsonl", "shard_002.jsonl", "shard_003.jsonl"):
                (shards_dir / leftover).write_text('{"domain": "x.xyz"}\n', encoding="utf-8")
            (root / "one.txt").write_text("only.xyz\n", encoding="utf-8")
            rc, _, err = run_cli([
                "--input", str(root / "one.txt"),
                "--output", str(root / "out.jsonl"),
                "--shard-size", "5", "--shards-dir", str(shards_dir),
            ])
            self.assertEqual(rc, 0, err)
            self.assertEqual([p.name for p in sorted(shards_dir.glob("shard_*.jsonl"))],
                             ["shard_001.jsonl"])

    def test_negative_shard_size_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "s.txt").write_text("a.xyz\n", encoding="utf-8")
            rc, _, err = run_cli([
                "--input", str(root / "s.txt"), "--output", str(root / "o.jsonl"),
                "--shard-size", "-1",
            ])
            self.assertEqual(rc, 2)
            self.assertIn("--shard-size", err)


# --------------------------------------------------------------------------- #
# crt.sh (mocked: no live network)
# --------------------------------------------------------------------------- #
CRTSH_PAYLOAD = json.dumps([
    {
        "issuer_ca_id": 1,
        "name_value": "slot-a.xyz\n*.slot-a.xyz\nwww.slot-a.xyz",
        "common_name": "slot-a.xyz",
    },
    {
        "issuer_ca_id": 2,
        "name_value": "*.slot-b.co.id",
        "common_name": "slot-b.co.id",
    },
    {"issuer_ca_id": 3, "common_name": "slot-c.web.id"},
]).encode("utf-8")


class TestCrtSh(unittest.TestCase):
    def test_parses_names_wildcards_and_newlines(self) -> None:
        with mock.patch.object(sh.urllib.request, "urlopen",
                               return_value=_FakeResponse(CRTSH_PAYLOAD)) as opener:
            names = sh.crtsh_candidates("%.slot%.xyz")
        self.assertEqual(opener.call_count, 1)
        for expected in ("slot-a.xyz", "www.slot-a.xyz", "slot-b.co.id",
                         "slot-c.web.id"):
            self.assertIn(expected, names)
        self.assertFalse(any(n.startswith("*") for n in names))
        # common_name is used when name_value is absent
        self.assertIn("slot-c.web.id", names)

    def test_request_url_and_timeout_are_as_specified(self) -> None:
        with mock.patch.object(sh.urllib.request, "urlopen",
                               return_value=_FakeResponse(b"[]")) as opener:
            sh.crtsh_candidates("slot *.xyz")
        request = opener.call_args.args[0]
        self.assertTrue(request.full_url.startswith("https://crt.sh/?q="))
        self.assertIn("&output=json", request.full_url)
        self.assertIn("slot%20%2A.xyz", request.full_url)
        self.assertEqual(opener.call_args.kwargs["timeout"], 15)

    def test_http_error_is_graceful(self) -> None:
        def raise_429(*_args: object, **_kwargs: object) -> None:
            raise urllib.error.HTTPError(
                "https://crt.sh/", 429, "Too Many Requests",
                hdrs=None,  # type: ignore[arg-type]
                fp=None,
            )

        with mock.patch.object(sh.urllib.request, "urlopen", side_effect=raise_429):
            with contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(sh.crtsh_candidates("q"), [])
        self.assertIn("429", err.getvalue())

    def test_network_error_is_graceful(self) -> None:
        with mock.patch.object(sh.urllib.request, "urlopen",
                               side_effect=urllib.error.URLError("dns failure")):
            with contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(sh.crtsh_candidates("q"), [])
        self.assertIn("unreachable", err.getvalue())

    def test_timeout_is_graceful(self) -> None:
        with mock.patch.object(sh.urllib.request, "urlopen", side_effect=TimeoutError):
            with contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(sh.crtsh_candidates("q"), [])
        self.assertIn("unreachable", err.getvalue())

    def test_non_json_html_page_is_graceful(self) -> None:
        with mock.patch.object(sh.urllib.request, "urlopen",
                               return_value=_FakeResponse(b"<html>rate limited</html>")):
            with contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(sh.crtsh_candidates("q"), [])
        self.assertIn("no JSON", err.getvalue())

    def test_non_list_json_is_graceful(self) -> None:
        with mock.patch.object(sh.urllib.request, "urlopen",
                               return_value=_FakeResponse(b'{"error": "nope"}')):
            with contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(sh.crtsh_candidates("q"), [])
        self.assertIn("not a list", err.getvalue())

    def test_cli_merges_crtsh_without_duplicating_file_seeds(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "manual.txt").write_text("slot-a.xyz\n", encoding="utf-8")
            out = root / "out.jsonl"
            with mock.patch.object(sh.urllib.request, "urlopen",
                                   return_value=_FakeResponse(CRTSH_PAYLOAD)):
                rc, _, err = run_cli([
                    "--input", str(root / "manual.txt"),
                    "--crtsh-query", "%.slot%.xyz",
                    "--seed-source", "crt.sh",
                    "--output", str(out),
                ])
            self.assertEqual(rc, 0, err)
            records = read_jsonl(out)
            self.assertEqual([r["etld1"] for r in records],
                             ["slot-a.xyz", "slot-b.co.id", "slot-c.web.id"])
            self.assertEqual({r["seed_source"] for r in records}, {"crt.sh"})

    def test_cli_survives_crtsh_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = root / "out.jsonl"
            with mock.patch.object(sh.urllib.request, "urlopen",
                                   side_effect=urllib.error.URLError("down")):
                rc, _, err = run_cli(["--crtsh-query", "%.slot%.xyz", "--output", str(out)])
            self.assertEqual(rc, 0, err)
            self.assertIn("crt.sh", err)


if __name__ == "__main__":
    unittest.main()
