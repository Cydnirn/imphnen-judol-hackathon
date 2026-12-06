#!/usr/bin/env python3
"""Stage 2 of the passive OSINT crawler: fetch raw signal for each shard domain.

Input  : JSONL shard, one object per line
         {"domain", "etld1", "seed_source", "discovered_at"}
Output : JSONL, same fields plus the passive observations Stage 3 classifies
         on: triage_status, http_status, final_url, redirect_hops,
         server_header, html_sha256, raw_html_snippet, a_records, ns_records,
         tls_san_domains, favicon_mmh3, whois_raw, evidence_dir, fetched_at.

Passive by construction. The only things this module does to a target are:

  * one HTTP ``GET`` per redirect hop (never POST/PUT, no forms, no auth),
  * a DNS lookup (``dig`` when present, ``socket`` otherwise),
  * a TLS handshake it closes immediately, to read the certificate's SANs,
  * ``whois`` for registration metadata,
  * optionally one call to ``scripts/capture_evidence.py`` for a domain that
    already looks live.

That is the whole surface. No path fuzzing, no version probing, no writes to
the target, no evasion (Handbook §9.2 no. 10). A 403 with content is recorded
as ``live_candidate`` -- it is evidence of life, not a challenge to bypass.

Usage:
  python3 scripts/crawler/passive_fetcher.py \\
      --input state/shards/rec-01.jsonl \\
      --output state/raw/rec-01.raw.jsonl \\
      --capture-evidence

Python 3 standard library only: no requests, no dnspython, no mmh3, no
cryptography. The favicon hash and the X.509 SAN walk are implemented here so
a fenced audit machine with nothing installed can re-derive the same numbers.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import http.client
import ipaddress
import json
import os
import re
import socket
import ssl
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from urllib.parse import urljoin, urlsplit

WIB = timezone(timedelta(hours=7))

UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/158.0.0.0 Safari/537.36"
)
# A page is enough to classify; we are not mirroring the site.
MAX_BODY = 2 * 1024 * 1024
# whois can be 40 KB of boilerplate for some registries; keep the line readable.
MAX_WHOIS = 30000
SNIPPET_CHARS = 4000

#: capture_evidence.py lives next to this module's parent directory.
CAPTURE_SCRIPT = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "capture_evidence.py"
)


# --------------------------------------------------------------------------
# MurmurHash3 x86 32-bit, signed -- the Shodan favicon convention
# --------------------------------------------------------------------------
_C1 = 0xCC9E2D51
_C2 = 0x1B873593


def murmurhash3_x86_32(data: bytes, seed: int = 0) -> int:
    """Return the 32-bit MurmurHash3 of *data* as a signed int.

    Shodan's ``http.favicon.hash`` is ``mmh3.hash(base64.encodebytes(icon))``,
    i.e. this function over the base64 text *with* newlines, signed. See
    :func:`favicon_mmh3`.
    """
    h = seed & 0xFFFFFFFF
    length = len(data)
    nblocks = length // 4

    for i in range(nblocks):
        k = int.from_bytes(data[i * 4 : i * 4 + 4], "little")
        k = (k * _C1) & 0xFFFFFFFF
        k = ((k << 15) | (k >> 17)) & 0xFFFFFFFF
        k = (k * _C2) & 0xFFFFFFFF
        h ^= k
        h = ((h << 13) | (h >> 19)) & 0xFFFFFFFF
        h = (h * 5 + 0xE6546B64) & 0xFFFFFFFF

    tail = data[nblocks * 4 :]
    k1 = 0
    if len(tail) >= 3:
        k1 ^= tail[2] << 16
    if len(tail) >= 2:
        k1 ^= tail[1] << 8
    if len(tail) >= 1:
        k1 ^= tail[0]
        k1 = (k1 * _C1) & 0xFFFFFFFF
        k1 = ((k1 << 15) | (k1 >> 17)) & 0xFFFFFFFF
        k1 = (k1 * _C2) & 0xFFFFFFFF
        h ^= k1

    h ^= length
    h ^= h >> 16
    h = (h * 0x85EBCA6B) & 0xFFFFFFFF
    h ^= h >> 13
    h = (h * 0xC2B2AE35) & 0xFFFFFFFF
    h ^= h >> 16
    return h - 0x100000000 if h & 0x80000000 else h


def favicon_mmh3(favicon_bytes: bytes) -> str:
    """Shodan-style favicon hash as a string, or "" when there is no icon.

    ``base64.encodebytes`` is the newline-wrapped encoder -- exactly what
    Shodan feeds to mmh3 -- so the digest only matches theirs if the newlines
    are kept. Pivoting on this hash is the fastest way to find sibling sites
    built from one judol template (HB §6.3 no. 4, content signal class).
    """
    if not favicon_bytes:
        return ""
    return str(murmurhash3_x86_32(base64.encodebytes(favicon_bytes)))


# --------------------------------------------------------------------------
# Minimal DER walk, just enough to read subjectAltName
# --------------------------------------------------------------------------
_OID_SAN = b"\x06\x03\x55\x1d\x11"  # 2.5.29.17
_GENERAL_NAME_DNS = 0x82  # [2] IMPLICIT IA5String


def _read_tlv(buf: bytes, off: int) -> tuple[int, bytes, int]:
    """Read one DER TLV at *off* -> (tag, value, next_offset)."""
    if off + 2 > len(buf):
        raise ValueError("truncated TLV header")
    tag = buf[off]
    first = buf[off + 1]
    if first < 0x80:
        length = first
        header = 2
    else:
        count = first & 0x7F
        if count == 0 or count > 4:
            raise ValueError("unsupported DER length form")
        if off + 2 + count > len(buf):
            raise ValueError("truncated DER length")
        length = int.from_bytes(buf[off + 2 : off + 2 + count], "big")
        header = 2 + count
    start = off + header
    end = start + length
    if end > len(buf):
        raise ValueError("DER value overruns buffer")
    return tag, buf[start:end], end


def _collect_dns_names(blob: bytes, out: list[str], seen: set[str], depth: int = 0) -> None:
    """Walk DER TLVs recursively and collect ``[2] IA5String`` DNS names."""
    if depth > 8:
        return
    off = 0
    while off < len(blob):
        try:
            tag, value, off = _read_tlv(blob, off)
        except ValueError:
            return
        if tag == _GENERAL_NAME_DNS:
            name = value.decode("ascii", "replace").strip().strip(".").lower()
            if name and name not in seen:
                seen.add(name)
                out.append(name)
        elif tag & 0x20 or tag == 0x30:  # constructed: SEQUENCE/SET or [n]
            _collect_dns_names(value, out, seen, depth + 1)


def parse_sans_from_der(der: bytes) -> list[str]:
    """dNSName SANs from a DER certificate, without the ``cryptography`` dep.

    Finds the subjectAltName OID, takes the OCTET STRING that follows it (the
    DER-encoded ``GeneralNames``), then walks it for ``[2] IA5String`` values.
    A certificate we cannot read yields ``[]`` -- never an exception, because a
    malformed cert must not sink the whole shard.
    """
    if not der:
        return []
    names: list[str] = []
    seen: set[str] = set()
    start = 0
    while True:
        idx = der.find(_OID_SAN, start)
        if idx < 0:
            break
        start = idx + len(_OID_SAN)
        try:
            _, _, next_off = _read_tlv(der, idx)
        except ValueError:
            continue
        value = b""
        try:
            tag, inner, after = _read_tlv(der, next_off)
            if tag == 0x01:  # BOOLEAN critical flag, when present
                tag, inner, after = _read_tlv(der, after)
            if tag == 0x04:  # OCTET STRING wrapping GeneralNames
                value = inner
        except ValueError:
            continue
        if value:
            _collect_dns_names(value, names, seen)
    return names


def parse_sans_from_cert_dict(cert: dict | None) -> list[str]:
    """dNSName SANs from ``ssl.SSLSocket.getpeercert()``'s dict form."""
    if not cert:
        return []
    out: list[str] = []
    seen: set[str] = set()
    for entry in cert.get("subjectAltName", ()) or ():
        try:
            kind, value = entry[0], entry[1]
        except (IndexError, TypeError):
            continue
        if kind != "DNS":
            continue
        name = str(value).strip().strip(".").lower()
        if name and name not in seen:
            seen.add(name)
            out.append(name)
    return out


# --------------------------------------------------------------------------
# Parked / block-page fingerprints
# --------------------------------------------------------------------------
#: Strong, unambiguous parking-seller markers.
PARKED_PATTERNS = re.compile(
    r"sedoparking|sedo\.com|dan\.com|afternic|hugedomains|bodis\.com|"
    r"parkingcrew|domainmarket\.com|undeveloped\.com|"
    r"this domain is for sale|this domain has expired|"
    r"the domain .{0,80} is for sale|buy this domain|"
    r"domain for sale|make an offer (?:on|for) this domain|"
    r"parked (?:free|domain)|domain parking|"
    r"this domain (?:name )?is available|"
    r"checkout\.godaddy\.com|godaddy\.com/forsale|"
    r"is parked free, courtesy of",
    re.IGNORECASE,
)

#: National block pages -- Komdigi / TrustPositif / Internet Positif. A judol
#: seed that has already been blocked tells us the site was real, so it is
#: still worth a dossier entry, but the page itself is not the site.
BLOCK_PATTERNS = re.compile(
    r"internet\s*positif|internetpositif|trust\s*\+\s*positif|trustpositif|"
    r"komdigi\.go\.id|kominfo\.go\.id|nav-site\.kominfo|"
    r"konten negatif|situs (?:ini )?diblokir|akses (?:ke )?(?:situs|laman) ini "
    r"(?:telah )?diblokir|laman ini diblokir|internet sehat|blockpage|"
    r"this (?:site|domain) (?:has been )?blocked by",
    re.IGNORECASE,
)

#: Headers of a parking page are tiny; markers that deep in the HTML are
#: usually a judol keyword-stuffing list, not the page's own subject.
PARKED_SCAN_CHARS = 8000


def parked_reason(body_text: str) -> str:
    """Which parking/block fingerprint matched, or "" for a normal page."""
    head = body_text[:PARKED_SCAN_CHARS]
    m = BLOCK_PATTERNS.search(head)
    if m:
        return f"block-page:{m.group(0).lower()[:40]}"
    m = PARKED_PATTERNS.search(head)
    if m:
        return f"parked:{m.group(0).lower()[:40]}"
    return ""


# --------------------------------------------------------------------------
# Fetch result
# --------------------------------------------------------------------------
@dataclass
class FetchResult:
    status: int | None = None
    final_url: str = ""
    hops: int = 0
    chain: list[dict] = field(default_factory=list)
    headers: dict = field(default_factory=dict)
    body: bytes = b""
    error: str = ""
    error_kind: str = ""  # dns | refused | timeout | tls | http | other | ""
    redirect_capped: bool = False
    scheme_fallback: bool = False

    @property
    def server_header(self) -> str:
        return self.headers.get("server", "")

    @property
    def content_type(self) -> str:
        return self.headers.get("content-type", "")


def _classify_exception(exc: BaseException) -> str:
    if isinstance(exc, socket.gaierror):
        return "dns"
    if isinstance(exc, (TimeoutError, socket.timeout)):
        return "timeout"
    if isinstance(exc, ConnectionRefusedError):
        return "refused"
    if isinstance(exc, ssl.SSLError):
        return "tls"
    if isinstance(exc, http.client.HTTPException):
        return "http"
    if isinstance(exc, OSError):
        return "network"
    return "other"


def _open_connection(url: str, timeout: float):
    """Connection object for *url*. Patched out in tests."""
    parts = urlsplit(url)
    host = parts.hostname or ""
    port = parts.port
    if parts.scheme == "https":
        # Deliberately unverified. This is passive recon of suspect judol hosts:
        # expired, self-signed and mismatched certs are the normal case, and a
        # verified handshake would make the host look dead. Only a certificate
        # read happens here -- no credentials, no session, nothing trusted is
        # sent -- so there is no MITM surface to protect. A peer's claims are
        # never treated as evidence; the raw bytes on disk are.
        ctx = ssl._create_unverified_context()
        return http.client.HTTPSConnection(
            host, port or 443, timeout=timeout, context=ctx
        )
    return http.client.HTTPConnection(host, port or 80, timeout=timeout)


def _request_path(url: str) -> str:
    parts = urlsplit(url)
    path = parts.path or "/"
    if parts.query:
        path += "?" + parts.query
    return path


def _request_once(url: str, timeout: float) -> tuple[int, dict, bytes, str]:
    """One GET, no redirect following -> (status, headers, body, url)."""
    conn = _open_connection(url, timeout)
    try:
        conn.request(
            "GET",
            _request_path(url),
            headers={
                "User-Agent": UA,
                "Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
                "Accept-Language": "id-ID,id;q=0.9,en;q=0.8",
                "Connection": "close",
            },
        )
        resp = conn.getresponse()
        headers = {k.lower(): v for k, v in resp.getheaders()}
        try:
            body = resp.read(MAX_BODY)
        except (http.client.IncompleteRead, OSError):
            body = b""
        return resp.status, headers, body, url
    finally:
        try:
            conn.close()
        except Exception:  # noqa: BLE001 - a dead socket is not an error here
            pass


def fetch_url(domain: str, timeout: float = 15, max_redirects: int = 5) -> FetchResult:
    """GET ``https://domain/`` and follow up to *max_redirects* hops manually.

    Manual following is the point: ``http.client`` will not do it for us, so
    every hop lands in ``chain`` and the count is auditable (HB §6.3 no. 8:
    the committee re-fetches; our redirect count must match theirs).
    """
    result = FetchResult()
    current = f"https://{domain}/"

    while True:
        try:
            status, headers, body, url = _request_once(current, timeout)
        except Exception as exc:  # noqa: BLE001 - classified below, never raised
            kind = _classify_exception(exc)
            if (
                not result.scheme_fallback
                and current.startswith("https://")
                and kind in {"tls", "refused", "timeout", "network", "http"}
            ):
                # Plenty of these hosts answer only on :80.
                result.scheme_fallback = True
                current = "http://" + current[len("https://") :]
                continue
            result.error = f"{type(exc).__name__}: {exc}"
            result.error_kind = kind
            result.final_url = result.final_url or current
            return result

        result.chain.append(
            {
                "url": url,
                "status": status,
                "location": headers.get("location", ""),
            }
        )
        result.status = status
        result.headers = headers
        result.body = body
        result.final_url = url

        location = headers.get("location", "")
        if 300 <= status < 400 and location:
            if result.hops >= max_redirects:
                result.redirect_capped = True
                return result
            result.hops += 1
            current = urljoin(url, location)
            continue
        return result


# --------------------------------------------------------------------------
# Passive collection: DNS, TLS, WHOIS, favicon
# --------------------------------------------------------------------------
def _dig(domain: str, rrtype: str, timeout: float = 5) -> list[str]:
    cmd = ["dig", "+short", f"+time={max(1, int(timeout))}", "+tries=1", rrtype, domain]
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=timeout + 5)
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
        return []
    if proc.returncode != 0:
        return []
    out = []
    for line in proc.stdout.decode("utf-8", "replace").splitlines():
        line = line.strip()
        if not line or line.startswith(";"):
            continue
        out.append(line)
    return out


def _is_hostname(value: str) -> bool:
    """Loosely valid DNS name: labels of alnum/hyphen, at least one dot."""
    if not value or len(value) > 253 or "." not in value:
        return False
    label = re.compile(r"^(?!-)[a-z0-9-]{1,63}(?<!-)$")
    return all(label.match(part) for part in value.strip(".").split("."))


def dns_records(domain: str, timeout: float = 5) -> tuple[list[str], list[str]]:
    """(A records, NS records). ``socket`` is the A-record fallback only.

    ``dig`` is preferred because it shows us what the resolver answered rather
    than what the local stub decided; NS records are only reachable through it.
    """
    a_records: list[str] = []
    for value in _dig(domain, "A", timeout):
        try:
            a_records.append(str(ipaddress.ip_address(value.split()[0])))
        except ValueError:
            continue
    if not a_records:
        try:
            infos = socket.getaddrinfo(domain, None, socket.AF_INET)
        except (socket.gaierror, OSError):
            infos = []
        seen = set()
        for info in infos:
            addr = info[4][0]
            if addr not in seen:
                seen.add(addr)
                a_records.append(addr)

    ns_records: list[str] = []
    for value in _dig(domain, "NS", timeout):
        name = str(value).split()[0].strip().strip(".").lower()
        if _is_hostname(name) and name not in ns_records:
            ns_records.append(name)
    return a_records, ns_records


def tls_san_domains(domain: str, timeout: float = 10) -> list[str]:
    """SANs from the target's certificate. One handshake, then hang up.

    ``CERT_NONE`` is the same deliberate choice as in :func:`_open_connection`:
    a shared judol certificate is usually invalid, and refusing to look at it
    would throw away the strongest content signal class we have.
    """
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    der = b""
    cert: dict | None = None
    try:
        with socket.create_connection((domain, 443), timeout=timeout) as raw:
            with ctx.wrap_socket(raw, server_hostname=domain) as tls:
                der = tls.getpeercert(binary_form=True) or b""
                try:
                    cert = tls.getpeercert()
                except ValueError:
                    cert = None
    except (OSError, ssl.SSLError, ValueError):
        return []
    names = parse_sans_from_der(der)
    if not names:
        names = parse_sans_from_cert_dict(cert)
    return names


def whois_raw(domain: str, timeout: float = 20) -> str:
    """Raw ``whois`` output, capped. Empty when the binary is missing."""
    try:
        proc = subprocess.run(
            ["whois", domain], capture_output=True, timeout=timeout
        )
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
        return ""
    text = proc.stdout.decode("utf-8", "replace")
    if len(text) > MAX_WHOIS:
        text = text[:MAX_WHOIS] + "\n# truncated by passive_fetcher\n"
    return text


_ICON_MAGIC = (
    b"\x00\x00\x01\x00",  # ICO
    b"\x89PNG",  # PNG
    b"GIF8",  # GIF
    b"BM",  # BMP
    b"\x00\x00\x02\x00",  # CUR
)


def favicon_from_response(
    status: int | None, content_type: str, body: bytes
) -> str:
    """Hash only a real icon -- never a 404 HTML page dressed as /favicon.ico."""
    if status is None or not (200 <= status < 300) or not body:
        return ""
    looks_icon = body.startswith(_ICON_MAGIC) or b"<svg" in body[:512].lower()
    if not looks_icon and "image/" not in (content_type or "").lower():
        return ""
    return favicon_mmh3(body)


def _get_following(url: str, timeout: float, max_hops: int = 3) -> tuple[int, dict, bytes, str]:
    """Small redirect-following GET for non-page assets (favicons).

    Sites routinely 301 ``/favicon.ico`` to ``www.`` or a CDN, so a
    non-following fetch would report "no icon" for exactly the hosts that have
    one. Bounded hops, GET only, same passivity as the page fetch.
    """
    current = url
    status, headers, body = 0, {}, b""
    for _ in range(max_hops + 1):
        status, headers, body, fetched = _request_once(current, timeout)
        location = headers.get("location", "")
        if 300 <= status < 400 and location:
            current = urljoin(fetched, location)
            continue
        return status, headers, body, fetched
    return status, headers, body, current


def favicon_hash(base_url: str, domain: str, timeout: float = 10) -> str:
    """``/favicon.ico`` next to the page that answered, else the bare host."""
    candidates = []
    if base_url:
        candidates.append(urljoin(base_url, "/favicon.ico"))
    candidates.append(f"https://{domain}/favicon.ico")
    seen = set()
    for url in candidates:
        if url in seen:
            continue
        seen.add(url)
        try:
            status, headers, body, _ = _get_following(url, timeout)
        except Exception:  # noqa: BLE001 - an absent icon is not a failure
            continue
        digest = favicon_from_response(
            status, headers.get("content-type", ""), body
        )
        if digest:
            return digest
    return ""


# --------------------------------------------------------------------------
# Triage
# --------------------------------------------------------------------------
DEAD_KINDS = {"dns", "refused", "timeout", "network"}


def classify_triage(result: FetchResult, body_text: str) -> tuple[str, str]:
    """(triage_status, reason) for one fetch.

    ``dead`` outranks everything: a 404 body full of judol keywords is a dead
    host, and saying otherwise would put a claim behind a page that no longer
    resolves (HB §9.1 no. 6).
    """
    if result.error_kind:
        if result.error_kind in DEAD_KINDS:
            return "dead", f"network:{result.error_kind}"
        return "error", f"fetch:{result.error_kind}:{result.error[:80]}"

    status = result.status
    if status in (404, 410):
        return "dead", f"http:{status}"
    if status is not None and 500 <= status <= 599:
        return "dead", f"http:{status}"

    if not result.body and status is not None and status >= 400:
        return "dead", f"http:{status}:empty"

    reason = parked_reason(body_text)
    if reason:
        return "parked", reason

    if status is not None and (200 <= status < 400 or status in (401, 403, 451)):
        return "live_candidate", f"http:{status}"
    if status is not None and result.body:
        return "live_candidate", f"http:{status}"
    return "error", f"unexpected:{status}"


# --------------------------------------------------------------------------
# Evidence capture (optional, live_candidate only)
# --------------------------------------------------------------------------
def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_manifest(workdir: str, submission_id: str) -> None:
    """Mirror capture_evidence.py's manifest shape so G1 tooling reads both."""
    ev = os.path.join(workdir, "evidence")
    files = {}
    for name in sorted(os.listdir(ev)) if os.path.isdir(ev) else []:
        path = os.path.join(ev, name)
        if os.path.isfile(path) and name != "manifest.json":
            files[name] = {
                "sha256": _sha256_file(path),
                "bytes": os.path.getsize(path),
            }
    manifest = {
        "submission_id": submission_id,
        "captured_at": datetime.now(WIB).isoformat(timespec="seconds"),
        "evidence": files,
    }
    with open(os.path.join(ev, "manifest.json"), "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=2)


def _fallback_capture(
    workdir: str,
    submission_id: str,
    domain: str,
    result: FetchResult,
    a_records: list[str],
    ns_records: list[str],
    whois_text: str,
) -> None:
    """Write headers/dns/page/manifest ourselves when capture_evidence fails.

    Same five artefacts by name, same directory layout, so a later
    ``capture_evidence.py --dir`` re-hash sees a consistent tree.
    """
    ev = os.path.join(workdir, "evidence")
    os.makedirs(ev, exist_ok=True)
    stamp = datetime.now(WIB).strftime("%Y-%m-%dT%H:%M:%S%z")

    header_lines = [
        f"# captured_at: {stamp}",
        f"# domain: {domain}",
        f"# final_url: {result.final_url}",
        f"# status: {result.status}",
        f"# redirects: {result.hops}{' (capped)' if result.redirect_capped else ''}",
        "",
    ]
    for hop in result.chain:
        header_lines.append(
            f"# hop {hop['url']} -> {hop['status']} {hop['location']}".rstrip()
        )
    header_lines.append("")
    for key in sorted(result.headers):
        header_lines.append(f"{key}: {result.headers[key]}")
    with open(os.path.join(ev, "headers.txt"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(header_lines) + "\n")

    dns_lines = [f"# captured_at: {stamp}", f"# domain: {domain}", ""]
    dns_lines.append("$ A")
    dns_lines.extend(a_records or ["(empty)"])
    dns_lines.append("")
    dns_lines.append("$ NS")
    dns_lines.extend(ns_records or ["(empty)"])
    with open(os.path.join(ev, "dns.txt"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(dns_lines) + "\n")

    with open(os.path.join(ev, "page.html"), "wb") as fh:
        fh.write(result.body or b"")

    if whois_text:
        with open(os.path.join(ev, "whois.txt"), "w", encoding="utf-8") as fh:
            fh.write(whois_text)

    _write_manifest(workdir, submission_id)


def capture_evidence(
    domain: str,
    etld1: str,
    evidence_root: str,
    result: FetchResult,
    a_records: list[str],
    ns_records: list[str],
    whois_text: str,
    timeout: float = 15,
) -> str:
    """Run capture_evidence.py for one live host -> evidence dir, or "".

    ``capture_evidence.py`` captures with ``--submission/--domain/--out-root``
    and lays files out as ``<root>/<id>/evidence/``; its ``--dir`` mode only
    re-hashes an existing tree, so passing ``--dir`` alone would capture
    nothing. Hence this exact flag pair, then a direct write as the fallback.
    """
    workdir = os.path.join(evidence_root, etld1)
    try:
        os.makedirs(workdir, exist_ok=True)
    except OSError:
        return ""

    if os.path.isfile(CAPTURE_SCRIPT):
        cmd = [
            sys.executable,
            CAPTURE_SCRIPT,
            "--submission",
            etld1,
            "--domain",
            domain,
            "--out-root",
            evidence_root,
        ]
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                timeout=max(120.0, timeout * 8),
            )
            ok = proc.returncode == 0 and os.path.isfile(
                os.path.join(workdir, "evidence", "page.html")
            )
        except (subprocess.TimeoutExpired, OSError):
            ok = False
        if ok:
            return workdir

    _fallback_capture(
        workdir, etld1, domain, result, a_records, ns_records, whois_text
    )
    return workdir


# --------------------------------------------------------------------------
# Per-record pipeline
# --------------------------------------------------------------------------
@dataclass
class Options:
    evidence_root: str = "state/crawl_evidence"
    timeout: float = 15
    max_redirects: int = 5
    capture_evidence: bool = False
    include_html: bool = False
    do_whois: bool = True
    concurrency: int = 4


def now_iso() -> str:
    return datetime.now(WIB).isoformat(timespec="seconds")


def normalize_domain(value: str) -> str:
    """Bare host from whatever upstream handed us: no scheme, port or path.

    Stage 1 should already emit bare domains, but a shard that slipped a URL
    through must not silently become a broken request -- HB §5.1 requires the
    seed be a bare domain, so we normalize here and record what we used.
    """
    dom = str(value or "").strip().lower()
    if "//" in dom:
        dom = urlsplit(dom).hostname or ""
    else:
        dom = dom.split("/", 1)[0].split("?", 1)[0]
        if ":" in dom:
            dom = dom.split(":", 1)[0]
    dom = dom.strip().strip(".")
    if dom.startswith("www."):
        dom = dom[len("www.") :]
    return dom.strip(".")


def process_record(record: dict, opts: Options) -> dict:
    """One input object in, one enriched object out. Never raises."""
    out = dict(record)
    domain = normalize_domain(record.get("domain", ""))
    etld1 = normalize_domain(record.get("etld1") or "") or domain
    out["domain"] = domain
    out["etld1"] = etld1
    out["fetched_at"] = now_iso()

    base = {
        "triage_status": "error",
        "http_status": None,
        "final_url": "",
        "redirect_hops": 0,
        "server_header": "",
        "html_sha256": "",
        "raw_html_snippet": "",
        "a_records": [],
        "ns_records": [],
        "tls_san_domains": [],
        "favicon_mmh3": "",
        "whois_raw": "",
        "evidence_dir": "",
    }
    if not domain:
        out.update(base)
        out["triage_status"] = "error"
        out["error"] = "missing domain"
        return out

    try:
        result = fetch_url(domain, opts.timeout, opts.max_redirects)
        a_records, ns_records = dns_records(domain, min(opts.timeout, 5))
        sans = tls_san_domains(domain, opts.timeout)
        body = result.body or b""
        body_text = body.decode("utf-8", "replace")
        status, reason = classify_triage(result, body_text)

        whois_text = ""
        if opts.do_whois:
            whois_text = whois_raw(domain, max(opts.timeout, 10))

        favicon = ""
        if status == "live_candidate":
            favicon = favicon_hash(result.final_url, domain, opts.timeout)

        out.update(base)
        out.update(
            {
                "triage_status": status,
                "triage_reason": reason,
                "http_status": result.status,
                "final_url": result.final_url,
                "redirect_hops": result.hops,
                "redirect_capped": result.redirect_capped,
                "redirect_chain": result.chain,
                "server_header": result.server_header,
                "content_type": result.content_type,
                "html_sha256": _sha256_bytes(body) if body else "",
                "raw_html_snippet": body_text[:SNIPPET_CHARS],
                "a_records": a_records,
                "ns_records": ns_records,
                "tls_san_domains": sans,
                "favicon_mmh3": favicon,
                "whois_raw": whois_text,
                "error": "",
            }
        )
        if opts.include_html:
            out["raw_html"] = body_text

        if opts.capture_evidence and status == "live_candidate":
            evidence_dir = capture_evidence(
                domain,
                etld1,
                opts.evidence_root,
                result,
                a_records,
                ns_records,
                whois_text,
                opts.timeout,
            )
            out["evidence_dir"] = evidence_dir
            page_path = os.path.join(evidence_dir, "evidence", "page.html")
            if evidence_dir and os.path.isfile(page_path):
                out["page_html_path"] = page_path
        return out
    except Exception as exc:  # noqa: BLE001 - one bad host must not kill a shard
        out.update(base)
        out["triage_status"] = "error"
        out["error"] = f"{type(exc).__name__}: {exc}"
        out["fetched_at"] = now_iso()
        return out


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------
def read_shard(path: str) -> tuple[list[dict], int]:
    """Read JSONL -> (records, bad_line_count). Blank lines are not bad."""
    records: list[dict] = []
    bad = 0
    with open(path, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                bad += 1
                continue
            if not isinstance(obj, dict) or not obj.get("domain"):
                bad += 1
                continue
            records.append(obj)
    return records, bad


def run(input_path: str, output_path: str, opts: Options, verbose: bool = False) -> dict:
    records, bad = read_shard(input_path)
    results: list[dict] = []
    total = len(records)

    with ThreadPoolExecutor(max_workers=max(1, int(opts.concurrency))) as pool:
        for idx, row in enumerate(
            pool.map(lambda rec: process_record(rec, opts), records), start=1
        ):
            results.append(row)
            if verbose:
                print(
                    f"[{idx}/{total}] {row.get('domain','')} "
                    f"{row.get('triage_status')} "
                    f"{row.get('http_status')} hops={row.get('redirect_hops')}",
                    file=sys.stderr,
                )

    out_dir = os.path.dirname(os.path.abspath(output_path))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as fh:
        for row in results:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")

    tally: dict[str, int] = {}
    for row in results:
        tally[row.get("triage_status", "error")] = (
            tally.get(row.get("triage_status", "error"), 0) + 1
        )
    return {"total": total, "bad_lines": bad, "tally": tally, "output": output_path}


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(
        description="Stage 2 passive fetcher: raw signal per shard domain"
    )
    ap.add_argument("--input", required=True, help="input shard JSONL")
    ap.add_argument("--output", required=True, help="output raw JSONL")
    ap.add_argument(
        "--evidence-root", default="state/crawl_evidence", help="evidence root dir"
    )
    ap.add_argument("--concurrency", type=int, default=4, help="worker threads")
    ap.add_argument("--timeout", type=float, default=15, help="per-request seconds")
    ap.add_argument(
        "--max-redirects", type=int, default=5, help="redirect hops to follow"
    )
    ap.add_argument(
        "--capture-evidence",
        action="store_true",
        help="run capture_evidence.py for live_candidate rows",
    )
    ap.add_argument(
        "--include-html", action="store_true", help="embed full raw_html in output"
    )
    ap.add_argument("--no-whois", action="store_true", help="skip whois lookups")
    ap.add_argument("--verbose", action="store_true", help="per-row progress on stderr")
    args = ap.parse_args(argv)

    if not os.path.isfile(args.input):
        print(f"FATAL: input not found: {args.input}", file=sys.stderr)
        return 2

    opts = Options(
        evidence_root=args.evidence_root,
        timeout=args.timeout,
        max_redirects=args.max_redirects,
        capture_evidence=args.capture_evidence,
        include_html=args.include_html,
        do_whois=not args.no_whois,
        concurrency=max(1, args.concurrency),
    )

    try:
        summary = run(args.input, args.output, opts, args.verbose)
    except OSError as exc:
        print(f"FATAL: {exc}", file=sys.stderr)
        return 2

    tally = ", ".join(f"{k}={v}" for k, v in sorted(summary["tally"].items()))
    print(
        f"processed {summary['total']} domain(s) -> {summary['output']}"
        f" ({tally or 'none'})"
        + (f"; skipped {summary['bad_lines']} bad line(s)" if summary["bad_lines"] else ""),
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
