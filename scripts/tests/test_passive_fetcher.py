#!/usr/bin/env python3
"""Unit tests for scripts/crawler/passive_fetcher.py.

Zero live network calls: every socket, HTTP connection and subprocess is
patched. The certificate fixture is a real DER certificate (generated with
openssl, SANs below), so the DER walker is exercised against bytes it did not
write itself.

Run: python3 -m unittest scripts/tests/test_passive_fetcher.py
"""

from __future__ import annotations

import base64
import contextlib
import io
import json
import os
import socket
import ssl
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[2]
CRAWLER_DIR = REPO_ROOT / "scripts" / "crawler"
if str(CRAWLER_DIR) not in sys.path:
    sys.path.insert(0, str(CRAWLER_DIR))

import passive_fetcher as pf  # noqa: E402


# A real leaf certificate: CN=slot-gacor.xyz, SANs
#   DNS:slot-gacor.xyz, DNS:www.slot-gacor.xyz, DNS:*.slotgacor88.com, IP:1.2.3.4
# Generated once with openssl and inlined so the test needs no openssl at run
# time. The IP entry proves we ignore non-DNS GeneralNames.
CERT_B64 = """
MIIDXTCCAkWgAwIBAgIURIOPPEsp9Fa4EK+RjT2YkVCYJ7swDQYJKoZIhvcNAQELBQAwGTEXMBUG
A1UEAwwOc2xvdC1nYWNvci54eXowHhcNMjYxMjA0MTcxMTQ3WhcNMjYxMjA1MTcxMTQ3WjAZMRcw
FQYDVQQDDA5zbG90LWdhY29yLnh5ejCCASIwDQYJKoZIhvcNAQEBBQADggEPADCCAQoCggEBAK4I
NnvTy6Im9vX2rFfS8QaAj8dGTERlK+6j15ClEIVN0Fx3HGYoshZVzJAL/oz+sa5dwehawV5PvblE
LdFrrMRFd/4EU1IUKQJPHZ5ZXtUOFIC9S3L/C2U6uzlwgxKhNYq6SH/94JGY8/qLaEff412ixou2
jsvffeQ69FCenF9sT2bbhNtP6HHQGyWWiQVy73lne+gzpyqrmJY3xXpWlPPE13uUanzIsmWvC5Wx
k6Hwrm+6q1R3gu+/T3pnp6FcofpdlUTSR+R5l4BMi6lafO+AjVDPEnryW++srpar55BpjfHC+GoA
iH9ybGvbHu+cDASXE7amYiCfqVM+aD0eKXECAwEAAaOBnDCBmTAdBgNVHQ4EFgQUZIMzg4b94VLd
5+Nmt8N4iNoS6/MwHwYDVR0jBBgwFoAUZIMzg4b94VLd5+Nmt8N4iNoS6/MwDwYDVR0TAQH/BAUw
AwEB/zBGBgNVHREEPzA9gg5zbG90LWdhY29yLnh5eoISd3d3LnNsb3QtZ2Fjb3IueHl6ghEqLnNs
b3RnYWNvcjg4LmNvbYcEAQIDBDANBgkqhkiG9w0BAQsFAAOCAQEAcfSDQ5XtnH+5POsJ1uTFEp75
xd0xsLA7wvTp9lUur5QdkcPIfHH6bEmT1g812t/GUYXJfy0rwszItwzofaumW1hVJRT7vlzq3MZK
RWri0/f99y1PDz91MEyio8kiAzTPkVEVFa7VZO/2G3P71SvmWrklIT1vcf0mfJOxolic3rC/KYvD
EMcphLS2E3LTejouq8+7Eck8imxAlct5xu6pRyh26fPDkIfFPGTR1m12V/kiIcHtXggdQX61p4wM
iSRzBX5J+HDW6U1HinIF6BkbZ0bDQ6zPOyCWhr78k959fUd/wr44eiIIUlDsQjtI9NTGYWAdCdVI
LATmH1IdRIpvHg==
"""


def cert_der() -> bytes:
    return base64.b64decode("".join(CERT_B64.split()))


# --------------------------------------------------------------------------
# Fake HTTP layer, keyed on (host, path) so a redirect can cross hosts
# --------------------------------------------------------------------------
class FakeResponse:
    def __init__(self, status: int, headers: dict, body: bytes) -> None:
        self.status = status
        self._headers = list(headers.items())
        self._body = body

    def getheaders(self) -> list[tuple[str, str]]:
        return self._headers

    def read(self, amt: int | None = None) -> bytes:
        return self._body if amt is None else self._body[:amt]


class FakeConn:
    """Answers from a (host, path) -> response map and records every request."""

    calls: list[tuple[str, str]] = []

    def __init__(self, host: str, responses: dict, default: tuple) -> None:
        self.host = host
        self.responses = responses
        self.default = default
        self._path = ""

    def request(self, method, path, headers=None):
        FakeConn.calls.append((method, path))
        self._path = path

    def getresponse(self):
        status, headers, body = self.responses.get(
            (self.host, self._path), self.default
        )
        return FakeResponse(status, headers, body)

    def close(self):
        pass


def make_open_conn(responses: dict, default=(404, {}, b"")):
    def _open(url, timeout):
        host = pf.urlsplit(url).hostname or ""
        return FakeConn(host, responses, default)

    return _open


def redirect_response(location: str, status: int = 301):
    return (status, {"Location": location}, b"moved")


# --------------------------------------------------------------------------
# MurmurHash3
# --------------------------------------------------------------------------
class TestMurmurHash3(unittest.TestCase):
    """Published MurmurHash3_x86_32 seed-0 vectors, plus the Shodan convention.

    A wrong hash would make every favicon pivot silently useless, so these
    numbers are the load-bearing part of the module.
    """

    def test_published_vectors(self) -> None:
        """Cross-checked against the C reference driver and PyPI mmh3 5.3.2."""
        cases = [
            (b"", 0),
            (b"a", 1009084850),
            (b"ab", -1681926305),
            (b"abc", -1277324294),
            (b"abcd", 1139631978),
            (b"hello", 613153351),
            (b"foo", -156908512),
            (b"Hello, world!", -1070186941),
            (b"The quick brown fox jumps over the lazy dog", 776992547),
            (b"a" * 100, -1896897432),
        ]
        for data, want in cases:
            with self.subTest(data=data[:12]):
                self.assertEqual(pf.murmurhash3_x86_32(data), want)

    def test_signed_range(self) -> None:
        for i in range(200):
            digest = pf.murmurhash3_x86_32(str(i).encode())
            self.assertGreaterEqual(digest, -(2**31))
            self.assertLess(digest, 2**31)
            self.assertIsInstance(digest, int)

    def test_seed_changes_digest(self) -> None:
        self.assertNotEqual(
            pf.murmurhash3_x86_32(b"payload", 0),
            pf.murmurhash3_x86_32(b"payload", 1),
        )

    def test_tail_lengths_all_handled(self) -> None:
        """1..3 trailing bytes take a different path than the block loop."""
        seen = {
            pf.murmurhash3_x86_32(b"\x00" * (4 + n)) for n in range(4)
        }
        self.assertEqual(len(seen), 4)

    def test_favicon_uses_newline_wrapped_base64(self) -> None:
        """Shodan hashes base64.encodebytes output, newlines included."""
        icon = b"\x00\x00\x01\x00" + b"icon-payload" * 8
        expected = str(pf.murmurhash3_x86_32(base64.encodebytes(icon)))
        self.assertEqual(pf.favicon_mmh3(icon), expected)
        wrong = str(pf.murmurhash3_x86_32(base64.b64encode(icon)))
        self.assertNotEqual(pf.favicon_mmh3(icon), wrong)

    def test_empty_favicon_is_empty_string(self) -> None:
        self.assertEqual(pf.favicon_mmh3(b""), "")

    def test_favicon_from_response_rejects_html(self) -> None:
        self.assertEqual(
            pf.favicon_from_response(200, "text/html; charset=utf-8", b"<html>x"),
            "",
        )
        self.assertEqual(pf.favicon_from_response(404, "text/html", b"nope"), "")
        self.assertEqual(pf.favicon_from_response(200, "", b""), "")

    def test_favicon_from_response_accepts_real_icon(self) -> None:
        ico = b"\x00\x00\x01\x00" + b"\x10" * 32
        self.assertTrue(pf.favicon_from_response(200, "image/x-icon", ico))
        png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
        self.assertTrue(pf.favicon_from_response(200, "", png))
        svg = b'<svg xmlns="http://www.w3.org/2000/svg"></svg>'
        self.assertTrue(pf.favicon_from_response(200, "", svg))


# --------------------------------------------------------------------------
# TLS / DER SAN parsing
# --------------------------------------------------------------------------
class TestSanParsing(unittest.TestCase):
    def test_parses_real_certificate(self) -> None:
        self.assertEqual(
            pf.parse_sans_from_der(cert_der()),
            ["slot-gacor.xyz", "www.slot-gacor.xyz", "*.slotgacor88.com"],
        )

    def test_ignores_ip_san(self) -> None:
        names = pf.parse_sans_from_der(cert_der())
        self.assertNotIn("1.2.3.4", names)
        self.assertTrue(all(not n[0].isdigit() for n in names))

    def test_garbage_never_raises(self) -> None:
        for blob in (b"", b"\x30\x82", os.urandom(64), cert_der()[:100]):
            with self.subTest(length=len(blob)):
                self.assertIsInstance(pf.parse_sans_from_der(blob), list)

    def test_dict_form_parsing(self) -> None:
        cert = {
            "subjectAltName": (
                ("DNS", "A.Example.COM"),
                ("DNS", "b.example.com."),
                ("IP Address", "1.2.3.4"),
                ("DNS", "a.example.com"),
            )
        }
        self.assertEqual(
            pf.parse_sans_from_cert_dict(cert), ["a.example.com", "b.example.com"]
        )
        self.assertEqual(pf.parse_sans_from_cert_dict(None), [])
        self.assertEqual(pf.parse_sans_from_cert_dict({}), [])

    def test_tls_san_domains_uses_der_path(self) -> None:
        class FakeTls:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def getpeercert(self, binary_form=False):
                return cert_der() if binary_form else {}

        class FakeCtx:
            check_hostname = True
            verify_mode = None

            def wrap_socket(self, raw, server_hostname=None):
                return FakeTls()

        class FakeRaw:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        with mock.patch.object(pf.ssl, "SSLContext", return_value=FakeCtx()), \
             mock.patch.object(pf.socket, "create_connection", return_value=FakeRaw()):
            names = pf.tls_san_domains("slot-gacor.xyz", timeout=1)
        self.assertEqual(
            names, ["slot-gacor.xyz", "www.slot-gacor.xyz", "*.slotgacor88.com"]
        )

    def test_tls_failure_returns_empty(self) -> None:
        with mock.patch.object(
            pf.socket, "create_connection", side_effect=OSError("refused")
        ):
            self.assertEqual(pf.tls_san_domains("dead.example", timeout=1), [])


# --------------------------------------------------------------------------
# Redirect tracking
# --------------------------------------------------------------------------
class TestRedirects(unittest.TestCase):
    def setUp(self) -> None:
        FakeConn.calls = []

    def test_follows_chain_and_records_hops(self) -> None:
        responses = {
            ("start.test", "/"): redirect_response("https://hop1.test/"),
            ("hop1.test", "/"): redirect_response("/hop2", 302),
            ("hop1.test", "/hop2"): (200, {"Server": "nginx"}, b"<html>ok</html>"),
        }
        with mock.patch.object(pf, "_open_connection", make_open_conn(responses)):
            res = pf.fetch_url("start.test", timeout=1, max_redirects=5)
        self.assertEqual(res.status, 200)
        self.assertEqual(res.hops, 2)
        self.assertEqual(len(res.chain), 3)
        self.assertEqual(res.final_url, "https://hop1.test/hop2")
        self.assertEqual(res.server_header, "nginx")
        self.assertFalse(res.redirect_capped)
        self.assertIn(b"ok", res.body)

    def test_caps_at_max_redirects(self) -> None:
        """Only the cap can stop this walk, so it proves the cap works."""
        responses = {("loop.test", "/"): (301, {"Location": "/r1"}, b"")}
        for i in range(1, 20):
            responses[("loop.test", f"/r{i}")] = (
                301, {"Location": f"/r{i + 1}"}, b""
            )
        with mock.patch.object(pf, "_open_connection", make_open_conn(responses)):
            res = pf.fetch_url("loop.test", timeout=1, max_redirects=5)
        self.assertTrue(res.redirect_capped)
        self.assertEqual(res.hops, 5)
        self.assertEqual(len(res.chain), 6)  # entry + 5 followed hops
        self.assertEqual(len(FakeConn.calls), 6)

    def test_cap_of_two_is_exactly_two(self) -> None:
        responses = {("loop.test", "/"): (301, {"Location": "/r1"}, b"")}
        for i in range(1, 20):
            responses[("loop.test", f"/r{i}")] = (
                301, {"Location": f"/r{i + 1}"}, b""
            )
        with mock.patch.object(pf, "_open_connection", make_open_conn(responses)):
            res = pf.fetch_url("loop.test", timeout=1, max_redirects=2)
        self.assertEqual(res.hops, 2)
        self.assertEqual(len(FakeConn.calls), 3)

    def test_cap_of_zero_follows_nothing(self) -> None:
        responses = {("nohop.test", "/"): (302, {"Location": "/next"}, b"")}
        with mock.patch.object(pf, "_open_connection", make_open_conn(responses)):
            res = pf.fetch_url("nohop.test", timeout=1, max_redirects=0)
        self.assertEqual(res.hops, 0)
        self.assertTrue(res.redirect_capped)
        self.assertEqual(len(FakeConn.calls), 1)

    def test_relative_and_absolute_locations(self) -> None:
        responses = {
            ("rel.test", "/"): (302, {"Location": "https://other.test/landing"}, b""),
            ("other.test", "/landing"): (302, {"Location": "./sub"}, b""),
            ("other.test", "/sub"): (302, {"Location": "/final?x=1"}, b""),
            ("other.test", "/final?x=1"): (200, {}, b"done"),
        }
        with mock.patch.object(pf, "_open_connection", make_open_conn(responses)):
            res = pf.fetch_url("rel.test", timeout=1, max_redirects=5)
        self.assertEqual(res.final_url, "https://other.test/final?x=1")
        self.assertEqual(
            [c["url"] for c in res.chain],
            [
                "https://rel.test/",
                "https://other.test/landing",
                "https://other.test/sub",
                "https://other.test/final?x=1",
            ],
        )

    def test_redirect_without_location_stops(self) -> None:
        responses = {("nolocation.test", "/"): (302, {}, b"")}
        with mock.patch.object(pf, "_open_connection", make_open_conn(responses)):
            res = pf.fetch_url("nolocation.test", timeout=1, max_redirects=5)
        self.assertEqual(res.status, 302)
        self.assertEqual(res.hops, 0)

    def test_https_then_http_fallback(self) -> None:
        """Hosts that serve only :80 must not be scored dead."""
        attempts: list[str] = []

        def _open(url, timeout):
            attempts.append(url)
            if url.startswith("https://"):
                raise ssl.SSLError("handshake failure")
            return FakeConn(pf.urlsplit(url).hostname, {("http-only.test", "/"):
                             (200, {}, b"plain ok")}, (404, {}, b""))

        with mock.patch.object(pf, "_open_connection", _open):
            res = pf.fetch_url("http-only.test", timeout=1, max_redirects=5)
        self.assertEqual(res.status, 200)
        self.assertEqual(res.error, "")
        self.assertTrue(attempts[0].startswith("https://"))
        self.assertTrue(attempts[1].startswith("http://"))

    def test_only_get_is_ever_issued(self) -> None:
        responses = {("getonly.test", "/"): (200, {}, b"ok")}
        with mock.patch.object(pf, "_open_connection", make_open_conn(responses)):
            pf.fetch_url("getonly.test", timeout=1)
        self.assertTrue(FakeConn.calls)
        self.assertTrue(all(method == "GET" for method, _ in FakeConn.calls))

    def test_connection_refused_is_dead_kind(self) -> None:
        with mock.patch.object(
            pf, "_open_connection",
            side_effect=ConnectionRefusedError("nope"),
        ):
            res = pf.fetch_url("refused.test", timeout=1)
        self.assertEqual(res.error_kind, "refused")

    def test_dns_failure_is_dead_kind(self) -> None:
        with mock.patch.object(
            pf, "_open_connection", side_effect=socket.gaierror("nxdomain")
        ):
            res = pf.fetch_url("nx.test", timeout=1)
        self.assertEqual(res.error_kind, "dns")


# --------------------------------------------------------------------------
# Triage classification
# --------------------------------------------------------------------------
def result_for(status=None, body=b"", kind="", error=""):
    return pf.FetchResult(status=status, body=body, error_kind=kind, error=error)


class TestTriage(unittest.TestCase):
    def test_live_pages(self) -> None:
        for status in (200, 201, 301, 403, 401, 451):
            with self.subTest(status=status):
                body = b"<html>slot gacor"
                got, reason = pf.classify_triage(
                    result_for(status, body), body.decode()
                )
                self.assertEqual(got, "live_candidate", reason)

    def test_dead_status_codes(self) -> None:
        for status in (404, 410, 500, 502, 503, 504):
            with self.subTest(status=status):
                got, reason = pf.classify_triage(
                    result_for(status, b"<html>oops"), "<html>oops"
                )
                self.assertEqual(got, "dead", reason)
                self.assertIn(f"http:{status}", reason)

    def test_dead_network_failures(self) -> None:
        for kind in ("dns", "refused", "timeout", "network"):
            with self.subTest(kind=kind):
                got, reason = pf.classify_triage(
                    result_for(kind=kind, error="boom"), ""
                )
                self.assertEqual(got, "dead", reason)

    def test_local_failures_are_error_not_dead(self) -> None:
        """A local failure must not be reported as a dead target."""
        for kind in ("tls", "other", "http"):
            with self.subTest(kind=kind):
                got, _ = pf.classify_triage(result_for(kind=kind, error="x"), "")
                self.assertEqual(got, "error")

    def test_parked_indicators(self) -> None:
        pages = [
            "<html><title>Sedo Parked</title>sedoparking.com</html>",
            "<h1>dan.com</h1>this domain is for sale, make an offer",
            "This domain has expired. Renew it now at GoDaddy",
            "Welcome to afternic - the domain name is for sale",
            "buy this domain today, hugedomains.com listing",
        ]
        for page in pages:
            with self.subTest(page=page[:30]):
                got, reason = pf.classify_triage(
                    result_for(200, page.encode()), page
                )
                self.assertEqual(got, "parked", reason)

    def test_block_pages(self) -> None:
        pages = [
            "<h1>Internet Positif</h1>situs ini diblokir oleh Kominfo",
            "Laman ini diblokir. Kunjungi internetpositif.komdigi.go.id",
            "TrustPositif: konten negatif tidak dapat diakses",
            "Akses ke laman ini telah diblokir",
        ]
        for page in pages:
            with self.subTest(page=page[:30]):
                got, reason = pf.classify_triage(
                    result_for(200, page.encode()), page
                )
                self.assertEqual(got, "parked", reason)
                self.assertTrue(reason.startswith("block-page:"), reason)

    def test_judol_page_is_live_not_parked(self) -> None:
        page = (
            "<html><title>SLOT GACOR 88</title>"
            "<a href='/login'>Daftar</a> Situs Slot Online Terpercaya"
        )
        got, _ = pf.classify_triage(result_for(200, page.encode()), page)
        self.assertEqual(got, "live_candidate")

    def test_dead_outranks_parked_body(self) -> None:
        page = "this domain is for sale"
        got, reason = pf.classify_triage(result_for(503, page.encode()), page)
        self.assertEqual(got, "dead", reason)

    def test_deep_keyword_stuffing_does_not_mark_parked(self) -> None:
        page = "<html>" + "x" * (pf.PARKED_SCAN_CHARS + 10) + "dan.com for sale</html>"
        got, _ = pf.classify_triage(result_for(200, page.encode()), page)
        self.assertEqual(got, "live_candidate")

    def test_empty_4xx_is_dead(self) -> None:
        got, reason = pf.classify_triage(result_for(403, b""), "")
        self.assertEqual(got, "dead", reason)

    def test_403_with_content_is_live(self) -> None:
        body = b"<html>judol</html>"
        got, _ = pf.classify_triage(result_for(403, body), body.decode())
        self.assertEqual(got, "live_candidate")


# --------------------------------------------------------------------------
# DNS / whois helpers
# --------------------------------------------------------------------------
class TestDnsAndWhois(unittest.TestCase):
    def test_dig_output_parsed(self) -> None:
        def fake_dig(domain, rrtype, timeout=5):
            return {
                "A": ["104.21.3.4", "172.67.1.2"],
                "NS": ["ns1.cloudflare.com.", "ns2.cloudflare.com."],
            }.get(rrtype, [])

        with mock.patch.object(pf, "_dig", fake_dig):
            a, ns = pf.dns_records("slot.test")
        self.assertEqual(a, ["104.21.3.4", "172.67.1.2"])
        self.assertEqual(ns, ["ns1.cloudflare.com", "ns2.cloudflare.com"])

    def test_dig_garbage_is_dropped(self) -> None:
        with mock.patch.object(pf, "_dig", lambda *a, **k: ["not-an-ip", ";; junk"]), \
             mock.patch.object(
                 pf.socket, "getaddrinfo", side_effect=socket.gaierror("nxdomain")
             ):
            a, ns = pf.dns_records("bad.test")
        self.assertEqual(a, [])
        self.assertEqual(ns, [])

    def test_getaddrinfo_fallback_dedupes(self) -> None:
        infos = [
            (socket.AF_INET, 0, 0, "", ("1.1.1.1", 0)),
            (socket.AF_INET, 0, 0, "", ("1.1.1.1", 0)),
            (socket.AF_INET, 0, 0, "", ("2.2.2.2", 0)),
        ]
        with mock.patch.object(pf, "_dig", lambda *a, **k: []), \
             mock.patch.object(pf.socket, "getaddrinfo", return_value=infos):
            a, _ = pf.dns_records("fallback.test")
        self.assertEqual(a, ["1.1.1.1", "2.2.2.2"])

    def test_whois_truncation_and_absence(self) -> None:
        big = mock.Mock(returncode=0, stdout=b"x" * (pf.MAX_WHOIS + 500))
        with mock.patch.object(pf.subprocess, "run", return_value=big):
            text = pf.whois_raw("slot.test")
        self.assertLessEqual(len(text), pf.MAX_WHOIS + 60)
        self.assertIn("truncated", text)

        with mock.patch.object(pf.subprocess, "run", side_effect=FileNotFoundError):
            self.assertEqual(pf.whois_raw("slot.test"), "")


# --------------------------------------------------------------------------
# Evidence capture
# --------------------------------------------------------------------------
class TestEvidence(unittest.TestCase):
    def test_fallback_writes_hashed_artifacts(self) -> None:
        res = pf.FetchResult(
            status=200,
            final_url="https://slot.test/",
            hops=1,
            headers={"server": "nginx", "content-type": "text/html"},
            body=b"<html>judol</html>",
        )
        with tempfile.TemporaryDirectory() as tmp:
            workdir = os.path.join(tmp, "slot.test")
            pf._fallback_capture(
                workdir, "slot.test", "slot.test", res,
                ["1.1.1.1"], ["ns1.test"], "# whois body",
            )
            ev = os.path.join(workdir, "evidence")
            for name in ("headers.txt", "dns.txt", "page.html", "manifest.json"):
                self.assertTrue(os.path.isfile(os.path.join(ev, name)), name)
            with open(os.path.join(ev, "manifest.json"), encoding="utf-8") as fh:
                manifest = json.load(fh)
            self.assertIn("page.html", manifest["evidence"])
            expected = pf.hashlib.sha256(b"<html>judol</html>").hexdigest()
            self.assertEqual(manifest["evidence"]["page.html"]["sha256"], expected)
            with open(os.path.join(ev, "page.html"), "rb") as fh:
                self.assertEqual(fh.read(), b"<html>judol</html>")

    def test_capture_evidence_uses_supported_flags(self) -> None:
        """capture_evidence.py has no --dir capture mode; assert our exact CLI."""
        res = pf.FetchResult(status=200, final_url="https://slot.test/", body=b"x")
        recorded: list[list[str]] = []

        def fake_run(cmd, **kwargs):
            recorded.append(list(cmd))
            return mock.Mock(returncode=1, stdout=b"", stderr=b"boom")

        with tempfile.TemporaryDirectory() as tmp:
            fake_script = os.path.join(tmp, "capture_evidence.py")
            with open(fake_script, "w", encoding="utf-8") as fh:
                fh.write("import sys\nsys.exit(1)\n")
            root = os.path.join(tmp, "evroot")
            with mock.patch.object(pf.subprocess, "run", fake_run), \
                 mock.patch.object(pf, "CAPTURE_SCRIPT", fake_script):
                workdir = pf.capture_evidence(
                    "slot.test", "slot.test", root, res, [], [], "whois", timeout=1
                )
            self.assertEqual(workdir, os.path.join(root, "slot.test"))
            # the failing script is followed by a direct-write fallback
            for name in ("manifest.json", "page.html", "headers.txt", "dns.txt"):
                self.assertTrue(
                    os.path.isfile(os.path.join(workdir, "evidence", name)), name
                )

        cmd = recorded[0]
        self.assertIn("--submission", cmd)
        self.assertIn("--domain", cmd)
        self.assertIn("--out-root", cmd)
        self.assertNotIn("--dir", cmd)
        self.assertEqual(cmd[cmd.index("--domain") + 1], "slot.test")
        self.assertEqual(cmd[cmd.index("--submission") + 1], "slot.test")


# --------------------------------------------------------------------------
# Record pipeline + CLI
# --------------------------------------------------------------------------
def patch_passive(pages: dict | None = None):
    """Patch every outward call for process_record.

    *pages* maps host -> {(host, path): (status, headers, body)}.
    """
    pages = pages or {}

    def _open(url, timeout):
        host = pf.urlsplit(url).hostname or ""
        spec = pages.get(host, {})
        return FakeConn(host, spec, (404, {}, b""))

    return [
        mock.patch.object(pf, "_open_connection", _open),
        mock.patch.object(pf, "_dig", lambda *a, **k: []),
        mock.patch.object(
            pf.socket, "getaddrinfo", side_effect=socket.gaierror("nxdomain")
        ),
        mock.patch.object(pf, "tls_san_domains", return_value=[]),
        mock.patch.object(pf, "whois_raw", return_value="Domain Name: SLOT.TEST"),
    ]


@contextlib.contextmanager
def patched_passive(pages=None):
    patches = patch_passive(pages)
    for p in patches:
        p.start()
    try:
        yield
    finally:
        for p in patches:
            p.stop()


def page_for(host: str, spec: tuple) -> dict:
    """Shorthand: one host answering '/' with *spec*, 404 elsewhere."""
    return {host: {(host, "/"): spec}}


class TestProcessRecord(unittest.TestCase):
    def test_live_record_has_all_contract_fields(self) -> None:
        page = (200, {"Server": "cloudflare"}, b"<html>Slot Gacor</html>")
        with patched_passive(page_for("slot.test", page)):
            out = pf.process_record(
                {
                    "domain": "slot.test",
                    "etld1": "slot.test",
                    "seed_source": "rec-01",
                    "discovered_at": "2026-12-05T00:00:00+07:00",
                },
                pf.Options(do_whois=True),
            )
        for key in (
            "triage_status", "http_status", "final_url", "redirect_hops",
            "server_header", "html_sha256", "raw_html_snippet", "a_records",
            "ns_records", "tls_san_domains", "favicon_mmh3", "whois_raw",
            "evidence_dir", "fetched_at",
        ):
            self.assertIn(key, out, key)
        self.assertEqual(out["triage_status"], "live_candidate")
        self.assertEqual(out["http_status"], 200)
        self.assertEqual(out["server_header"], "cloudflare")
        self.assertEqual(out["domain"], "slot.test")
        self.assertEqual(out["seed_source"], "rec-01")
        self.assertEqual(
            out["html_sha256"],
            pf.hashlib.sha256(b"<html>Slot Gacor</html>").hexdigest(),
        )
        self.assertIn("Slot Gacor", out["raw_html_snippet"])
        self.assertTrue(out["fetched_at"].endswith("+07:00"))
        self.assertEqual(out["whois_raw"], "Domain Name: SLOT.TEST")

    def test_input_fields_are_preserved(self) -> None:
        with patched_passive():
            out = pf.process_record(
                {
                    "domain": "keep.test",
                    "etld1": "keep.test",
                    "seed_source": "rec-07",
                    "discovered_at": "2026-12-05T01:02:03+07:00",
                    "extra_field": {"nested": 1},
                },
                pf.Options(do_whois=False),
            )
        self.assertEqual(out["seed_source"], "rec-07")
        self.assertEqual(out["discovered_at"], "2026-12-05T01:02:03+07:00")
        self.assertEqual(out["extra_field"], {"nested": 1})

    def test_dead_record(self) -> None:
        with patched_passive():
            out = pf.process_record({"domain": "gone.test"}, pf.Options())
        self.assertEqual(out["triage_status"], "dead")
        self.assertEqual(out["html_sha256"], "")
        self.assertEqual(out["etld1"], "gone.test")

    def test_url_like_domain_is_normalized(self) -> None:
        with patched_passive():
            out = pf.process_record(
                {"domain": "  HTTPS://WWW.Slot.Test/ "}, pf.Options()
            )
        self.assertEqual(out["domain"], "slot.test")
        self.assertEqual(out["etld1"], "slot.test")

    def test_exception_becomes_error_record(self) -> None:
        with mock.patch.object(pf, "fetch_url", side_effect=RuntimeError("kaboom")):
            out = pf.process_record({"domain": "boom.test"}, pf.Options())
        self.assertEqual(out["triage_status"], "error")
        self.assertIn("kaboom", out["error"])

    def test_missing_domain_is_error(self) -> None:
        out = pf.process_record({}, pf.Options())
        self.assertEqual(out["triage_status"], "error")

    def test_capture_only_for_live_candidate(self) -> None:
        calls: list[str] = []

        def fake_capture(domain, etld1, root, *a, **k):
            calls.append(domain)
            return f"/ev/{etld1}"

        live = (200, {}, b"<html>judol</html>")
        with patched_passive(page_for("live.test", live)), \
             mock.patch.object(pf, "capture_evidence", fake_capture):
            out_live = pf.process_record(
                {"domain": "live.test"}, pf.Options(capture_evidence=True)
            )
            pf.process_record(
                {"domain": "dead.test"}, pf.Options(capture_evidence=True)
            )
        self.assertEqual(calls, ["live.test"])
        self.assertEqual(out_live["evidence_dir"], "/ev/live.test")

    def test_capture_disabled_leaves_dir_empty(self) -> None:
        live = (200, {}, b"<html>judol</html>")
        with patched_passive(page_for("live.test", live)), \
             mock.patch.object(pf, "capture_evidence") as m:
            out = pf.process_record({"domain": "live.test"}, pf.Options())
        m.assert_not_called()
        self.assertEqual(out["evidence_dir"], "")

    def test_redirect_hops_are_reported(self) -> None:
        spec = {
            "chain.test": {
                ("chain.test", "/"): (301, {"Location": "/x"}, b""),
                ("chain.test", "/x"): (301, {"Location": "/y"}, b""),
                ("chain.test", "/y"): (200, {}, b"<html>final</html>"),
            }
        }
        with patched_passive(spec):
            out = pf.process_record({"domain": "chain.test"}, pf.Options())
        self.assertEqual(out["redirect_hops"], 2)
        self.assertEqual(out["final_url"], "https://chain.test/y")
        self.assertEqual(out["triage_status"], "live_candidate")

    def test_redirect_cap_is_reported_in_record(self) -> None:
        spec = {"cap.test": {("cap.test", "/"): (301, {"Location": "/r1"}, b"")}}
        for i in range(1, 12):
            spec["cap.test"][("cap.test", f"/r{i}")] = (
                301, {"Location": f"/r{i + 1}"}, b""
            )
        with patched_passive(spec):
            out = pf.process_record({"domain": "cap.test"}, pf.Options())
        self.assertEqual(out["redirect_hops"], 5)
        self.assertTrue(out["redirect_capped"])

    def test_tls_sans_reach_the_record(self) -> None:
        live = (200, {}, b"<html>judol</html>")
        with patched_passive(page_for("sans.test", live)), \
             mock.patch.object(
                 pf, "tls_san_domains",
                 return_value=["a.test", "b.test"],
             ):
            out = pf.process_record({"domain": "sans.test"}, pf.Options())
        self.assertEqual(out["tls_san_domains"], ["a.test", "b.test"])

    def test_favicon_hashed_for_live_only(self) -> None:
        ico = b"\x00\x00\x01\x00" + b"\x11" * 20
        spec = {
            "icon.test": {
                ("icon.test", "/"): (200, {}, b"<html>judol</html>"),
                ("icon.test", "/favicon.ico"): (200, {"Content-Type": "image/x-icon"}, ico),
            }
        }
        with patched_passive(spec):
            out_live = pf.process_record({"domain": "icon.test"}, pf.Options())
        self.assertTrue(out_live["favicon_mmh3"])
        self.assertEqual(out_live["favicon_mmh3"], pf.favicon_mmh3(ico))

    def test_favicon_follows_redirect_to_cdn(self) -> None:
        """Real sites 301 /favicon.ico to www or a CDN (wikipedia, github)."""
        ico = b"\x00\x00\x01\x00" + b"\x22" * 20
        spec = {
            "cdn.test": {
                ("cdn.test", "/"): (200, {}, b"<html>judol</html>"),
                ("cdn.test", "/favicon.ico"): (
                    301, {"Location": "https://static.cdn.test/icon.ico"}, b""),
            },
            "static.cdn.test": {
                ("static.cdn.test", "/icon.ico"): (
                    200, {"Content-Type": "image/x-icon"}, ico),
            },
        }
        with patched_passive(spec):
            out = pf.process_record({"domain": "cdn.test"}, pf.Options())
        self.assertEqual(out["favicon_mmh3"], pf.favicon_mmh3(ico))

    def test_favicon_absent_leaves_hash_empty(self) -> None:
        spec = {"noicon.test": {("noicon.test", "/"): (200, {}, b"<html>judol</html>")}}
        with patched_passive(spec):
            out = pf.process_record({"domain": "noicon.test"}, pf.Options())
        self.assertEqual(out["favicon_mmh3"], "")


class TestShardEndToEnd(unittest.TestCase):
    def _write_shard(self, path: str, rows: list[dict], garbage: bool = True) -> None:
        with open(path, "w", encoding="utf-8") as fh:
            for row in rows:
                fh.write(json.dumps(row) + "\n")
            if garbage:
                fh.write("not json at all\n")
                fh.write(json.dumps({"no_domain": True}) + "\n")
                fh.write("\n")

    def test_end_to_end_shard(self) -> None:
        pages = {
            "live.test": {("live.test", "/"): (
                200, {"Server": "nginx"}, b"<html>judol</html>")},
            "parked.test": {("parked.test", "/"): (
                200, {}, b"<html>this domain is for sale at dan.com</html>")},
            "dead.test": {("dead.test", "/"): (404, {}, b"not found")},
        }
        rows = [
            {"domain": "live.test", "etld1": "live.test",
             "seed_source": "rec-01", "discovered_at": "2026-12-05T00:00:00+07:00"},
            {"domain": "parked.test", "etld1": "parked.test",
             "seed_source": "rec-01", "discovered_at": "2026-12-05T00:00:00+07:00"},
            {"domain": "dead.test", "etld1": "dead.test",
             "seed_source": "rec-01", "discovered_at": "2026-12-05T00:00:00+07:00"},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            inp = os.path.join(tmp, "shard.jsonl")
            out = os.path.join(tmp, "out", "raw.jsonl")
            self._write_shard(inp, rows)

            buf = io.StringIO()
            with patched_passive(pages), contextlib.redirect_stderr(buf):
                rc = pf.main([
                    "--input", inp, "--output", out,
                    "--concurrency", "3", "--timeout", "2", "--no-whois",
                ])
            self.assertEqual(rc, 0, buf.getvalue())
            self.assertIn("processed 3 domain(s)", buf.getvalue())

            with open(out, encoding="utf-8") as fh:
                lines = [json.loads(line) for line in fh if line.strip()]

        self.assertEqual(len(lines), 3)
        by_domain = {row["domain"]: row for row in lines}
        self.assertEqual(by_domain["live.test"]["triage_status"], "live_candidate")
        self.assertEqual(by_domain["parked.test"]["triage_status"], "parked")
        self.assertEqual(by_domain["dead.test"]["triage_status"], "dead")
        for row in lines:
            self.assertTrue(
                {"domain", "etld1", "seed_source", "discovered_at"} <= set(row)
            )
            self.assertTrue(row["fetched_at"].endswith("+07:00"))
            self.assertIn("raw_html_snippet", row)

    def test_output_order_matches_input(self) -> None:
        rows = [{"domain": f"d{i}.test", "etld1": f"d{i}.test"} for i in range(12)]
        with tempfile.TemporaryDirectory() as tmp:
            inp = os.path.join(tmp, "s.jsonl")
            out = os.path.join(tmp, "o.jsonl")
            self._write_shard(inp, rows, garbage=False)
            with patched_passive(), contextlib.redirect_stderr(io.StringIO()):
                rc = pf.main(["--input", inp, "--output", out, "--concurrency", "4"])
            self.assertEqual(rc, 0)
            with open(out, encoding="utf-8") as fh:
                got = [json.loads(line)["domain"] for line in fh]
        self.assertEqual(got, [row["domain"] for row in rows])

    def test_missing_input_returns_2(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stderr(buf):
            rc = pf.main([
                "--input", "/nonexistent/shard.jsonl",
                "--output", "/tmp/x.jsonl",
            ])
        self.assertEqual(rc, 2)
        self.assertIn("input not found", buf.getvalue())

    def test_capture_evidence_flag_propagates(self) -> None:
        rows = [{"domain": "live.test", "etld1": "live.test"}]
        live = page_for("live.test", (200, {}, b"<html>judol</html>"))
        with tempfile.TemporaryDirectory() as tmp:
            inp = os.path.join(tmp, "s.jsonl")
            out = os.path.join(tmp, "o.jsonl")
            root = os.path.join(tmp, "ev")
            self._write_shard(inp, rows, garbage=False)
            with patched_passive(live), \
                 mock.patch.object(
                     pf, "capture_evidence", return_value="/ev/live.test"
                 ) as m, contextlib.redirect_stderr(io.StringIO()):
                rc = pf.main([
                    "--input", inp, "--output", out, "--capture-evidence",
                    "--evidence-root", root,
                ])
            self.assertEqual(rc, 0)
            self.assertTrue(m.called)
            args = m.call_args[0]
            self.assertEqual(args[0], "live.test")
            self.assertEqual(args[1], "live.test")
            self.assertEqual(args[2], root)
            with open(out, encoding="utf-8") as fh:
                row = json.loads(fh.read().strip())
            self.assertEqual(row["evidence_dir"], "/ev/live.test")


class TestContractSurface(unittest.TestCase):
    def test_no_active_methods_used(self) -> None:
        """Nothing beyond GET/HEAD, DNS, whois and TLS may reach a target."""
        source = Path(pf.__file__).read_text(encoding="utf-8")
        for verb in ('"POST"', '"PUT"', '"DELETE"', '"PATCH"', "urllib.request"):
            self.assertNotIn(verb, source, f"{verb} must not appear")

    def test_defaults_match_the_task_contract(self) -> None:
        defaults = pf.Options()
        self.assertEqual(defaults.max_redirects, 5)
        self.assertEqual(defaults.concurrency, 4)
        self.assertEqual(defaults.timeout, 15)
        self.assertEqual(defaults.evidence_root, "state/crawl_evidence")

    def test_cli_rejects_missing_required_args(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()), \
             self.assertRaises(SystemExit) as ctx:
            pf.main([])
        self.assertEqual(ctx.exception.code, 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
