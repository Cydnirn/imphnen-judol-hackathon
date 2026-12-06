#!/usr/bin/env python3
"""Unit tests for `scanner.sources.urlscan` — parsing, paging and backoff.

No test touches the network: `search` takes its HTTP callable as a parameter, so
the 429 path, the success path and the hard-failure path are all exercised with a
fake. The live smoke test is a separate, deliberate command.
"""

from __future__ import annotations

import io
import json
import pathlib
import sys
import unittest
import urllib.error

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from scanner.sources.urlscan import (  # noqa: E402
    DEFAULT_KEYWORDS,
    SourceError,
    build_search_url,
    parse_results,
    search,
)

PAYLOAD = {
    "total": 1,
    "results": [{
        "page": {
            "domain": "zeus773jpe.online",
            "url": "https://zeus773jpe.online/",
            "title": "ZEUS SLOT | Situs Slot Gampang Menang",
            "ip": "104.21.48.171",
            "asnname": "CLOUDFLARENET - Cloudflare, Inc.",
            "server": "cloudflare",
            "tlsIssuer": "Let's Encrypt",
            "domainAgeDays": 12,
            "status": "200",
            "tlsValidDays": 90,
        },
        "task": {"time": "2026-12-06T02:00:00.000Z"},
        "screenshot": "https://urlscan.io/screenshots/abc.png",
        "result": "https://urlscan.io/api/v1/result/abc/",
    }],
    "has_more": False,
}


class _FakeResponse(io.BytesIO):
    """Minimal urlopen response: a context manager over a byte body."""

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        self.close()
        return False


class TestUrlscanParse(unittest.TestCase):
    def test_build_search_url_encodes_the_title_operator(self):
        url = build_search_url("slot gacor")
        self.assertIn("q=page.title%3A", url)
        self.assertIn("size=100", url)

    def test_parse_results_maps_every_evidence_field(self):
        rows = parse_results(PAYLOAD, "zeus", "2026-12-06T09:00:00+07:00")
        self.assertEqual(len(rows), 1)
        r = rows[0]
        self.assertEqual(r.domain, "zeus773jpe.online")
        self.assertEqual(r.ip, "104.21.48.171")
        self.assertEqual(r.domain_age_days, 12)
        self.assertEqual(r.tls_issuer, "Let's Encrypt")
        self.assertEqual(r.source, "urlscan")
        self.assertEqual(r.source_query, "page.title:zeus")
        self.assertTrue(r.screenshot_url.endswith(".png"))

    def test_parse_skips_results_without_a_domain(self):
        self.assertEqual(parse_results({"results": [{"page": {}}]}, "slot", "x"), [])

    def test_parse_tolerates_a_missing_results_key(self):
        self.assertEqual(parse_results({"total": 0}, "slot", "x"), [])

    def test_parse_collapses_duplicate_domains_in_one_payload(self):
        payload = {"results": [PAYLOAD["results"][0], PAYLOAD["results"][0]]}
        self.assertEqual(len(parse_results(payload, "zeus", "x")), 1)

    def test_default_keywords_are_the_measured_set(self):
        self.assertEqual(len(DEFAULT_KEYWORDS), 12)
        self.assertIn("slot", DEFAULT_KEYWORDS)
        self.assertIn("togel", DEFAULT_KEYWORDS)


class TestUrlscanSearch(unittest.TestCase):
    def test_search_retries_429_then_raises_after_limit(self):
        calls = []

        def fake_http(req, timeout=None):
            calls.append(1)
            raise urllib.error.HTTPError(req.full_url, 429, "slow down", {}, None)

        with self.assertRaises(SourceError):
            search("slot", http=fake_http, retries=3, backoff=0)
        self.assertEqual(len(calls), 3)

    def test_search_parses_a_successful_response(self):
        seen = []

        def fake_http(req, timeout=None):
            seen.append(req.full_url)
            return _FakeResponse(json.dumps(PAYLOAD).encode("utf-8"))

        rows = search("zeus", size=7, http=fake_http, seen_at="2026-12-06T09:00:00+07:00")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].first_seen, "2026-12-06T09:00:00+07:00")
        self.assertIn("&size=7", seen[0])

    def test_search_does_not_retry_a_404(self):
        calls = []

        def fake_http(req, timeout=None):
            calls.append(1)
            raise urllib.error.HTTPError(req.full_url, 404, "gone", {}, None)

        with self.assertRaises(SourceError):
            search("slot", http=fake_http, retries=3, backoff=0)
        self.assertEqual(len(calls), 1)

    def test_search_retries_a_5xx_then_succeeds(self):
        calls = []

        def fake_http(req, timeout=None):
            calls.append(1)
            if len(calls) < 3:
                raise urllib.error.HTTPError(req.full_url, 503, "busy", {}, None)
            return _FakeResponse(json.dumps(PAYLOAD).encode("utf-8"))

        rows = search("zeus", http=fake_http, retries=3, backoff=0)
        self.assertEqual(len(rows), 1)
        self.assertEqual(len(calls), 3)

    def test_search_raises_source_error_on_non_json(self):
        def fake_http(req, timeout=None):
            return _FakeResponse(b"<html>rate limited</html>")

        with self.assertRaises(SourceError):
            search("slot", http=fake_http, retries=1, backoff=0)


if __name__ == "__main__":
    unittest.main()
