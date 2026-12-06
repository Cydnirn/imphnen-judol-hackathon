#!/usr/bin/env python3
"""Stage 3 of the passive OSINT crawler: offline signal extraction.

Reads the raw JSONL produced by Stage 2 (``passive_fetcher.py``) and writes an
enriched JSONL that preserves every upstream field and adds the extracted
signals a dossier claim can cite:

  page_title        cleaned ``<title>`` text
  keyword_hits      unique judol keywords matched (case-insensitive)
  keyword_count     len(keyword_hits)
  evidence_quotes   short raw-HTML snippets proving each hit (Gate G1)
  tracker_ids       GA4 / GTM / UA / Meta Pixel / AdSense / LiveChat / Tawk /
                    Crisp identifiers, sorted and de-duplicated
  registrar         WHOIS registrar
  whois_created     WHOIS creation date, normalised to YYYY-MM-DD when possible
  signal_classes    independent signal classes matched (ADR-003)
  weak_signal_only  True when infrastructure is the *only* class matched

Design constraints (do not relax without an ADR):

* **stdlib only.** No third-party imports, so the module runs and its tests
  pass on a clean Python 3 install.
* **Zero network.** This stage never opens a socket: it reads ``page.html``,
  ``whois.txt`` and ``dns.txt`` from ``evidence_dir`` when they exist and
  otherwise falls back to the inline fields of the JSONL record. The committee
  re-fetches independently (HB §6.3); this stage only organises what was
  already captured.
* **Evidence before claim.** A keyword hit without a raw-HTML quote is not
  usable at Gate G1, so ``evidence_quotes`` is produced alongside
  ``keyword_hits`` and never invented.

Signal-class rules (ADR-003, ``docs/agents/adr/003-cluster-identity-etld1.md``):

  content_tracker   tracker_ids or favicon_mmh3 is non-empty
  certificate       tls_san_domains names >= 2 distinct registrable domains
  infrastructure    a_records or ns_records is non-empty  (weak class)
  naming_series     etld1's brand label looks like a numbered series
                    (slot88, gacor777, toto4d)

A cluster may not rest on ``infrastructure`` alone, which is what
``weak_signal_only`` reports.

Usage:
  python3 scripts/crawler/signal_extractor.py \\
      --input  submissions/SUB-000123/evidence/raw.jsonl \\
      --output submissions/SUB-000123/evidence/signals.jsonl
"""

from __future__ import annotations

import argparse
import bisect
import html as html_mod
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Iterable

# --------------------------------------------------------------------------- #
# Constants
# --------------------------------------------------------------------------- #

REPO_ROOT = Path(__file__).resolve().parents[2]

# Two-label public suffixes, same list as scripts/submission_helper.py so this
# module and the gate code group domains identically.
MULTI_SUFFIX: set[str] = {
    "co.id", "ac.id", "or.id", "web.id", "sch.id", "go.id", "mil.id", "net.id",
    "biz.id", "my.id", "ponpes.id", "desa.id", "co.uk", "org.uk", "com.au",
    "co.jp", "com.sg", "com.my", "co.in", "com.br", "com.tr", "co.za",
}

# Curated Indonesian judol lexicon. Phrases over bare tokens: "slot" alone is a
# UI word, "slot gacor" is not. Order is the order quotes are collected in, so
# keep the specific phrases first.
JUDOL_KEYWORDS: tuple[str, ...] = (
    "slot gacor",
    "slot online",
    "situs slot",
    "daftar slot",
    "slot88",
    "judi online",
    "judi slot",
    "bandar togel",
    "togel online",
    "prediksi togel",
    "keluaran togel",
    "buku mimpi",
    "togel",
    "toto4d",
    "toto",
    "rtp live",
    "rtp slot",
    "maxwin",
    "scatter",
    "pragmatic play",
    "pg soft",
    "habanero",
    "joker123",
    "idn poker",
    "poker online",
    "casino online",
    "live casino",
    "deposit pulsa",
    "deposit qris",
    "link alternatif",
    "bola88",
    "sbobet",
    "jackpot",
)

# Trackers ------------------------------------------------------------------ #
TRACKER_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("ga4", re.compile(r"\bG-[A-Z0-9]{4,12}\b")),
    ("gtm", re.compile(r"\bGTM-[A-Z0-9]{4,10}\b")),
    ("ua", re.compile(r"\bUA-\d{4,10}-\d{1,4}\b")),
    ("adsense", re.compile(r"\bca-pub-\d{6,20}\b")),
    ("pixel", re.compile(r"fbq\(\s*['\"]init['\"]\s*,\s*['\"](\d{6,20})['\"]")),
    ("livechat", re.compile(r"__lc\s*=\s*\{[^}]*?license\s*:\s*['\"]?(\d{6,12})")),
    ("livechat", re.compile(r"livechatinc\.com/tracking\.js\?[^\"'\s]*\bid=(\d{6,12})")),
    ("tawk", re.compile(r"embed\.tawk\.to/([A-Za-z0-9]{10,})/([A-Za-z0-9]{6,})")),
    ("tawk", re.compile(r"tawk\.to/([A-Za-z0-9]{18,})")),
    ("crisp", re.compile(r"CRISP_WEBSITE_ID\s*=\s*['\"]([0-9a-fA-F][0-9a-fA-F-]{30,40})['\"]")),
)

# WHOIS --------------------------------------------------------------------- #
# "Registrar WHOIS Server" must not be read as a registrar name: the pattern
# anchors on the colon directly after the key.
WHOIS_REGISTRAR_RES: tuple[re.Pattern[str], ...] = (
    re.compile(r"^\s*Registrar Organization\s*:\s*(.+)$", re.I | re.M),
    re.compile(r"^\s*Registrar Name\s*:\s*(.+)$", re.I | re.M),
    re.compile(r"^\s*Sponsoring Registrar\s*:\s*(.+)$", re.I | re.M),
    re.compile(r"^\s*Registrar\s*:\s*(.+)$", re.I | re.M),
)

WHOIS_CREATED_RE = re.compile(
    r"^\s*(?:Creation Date|Created Date|Created On|Created|Domain Registration Date"
    r"|Registration Time|Registered On|Registered)\s*:\s*(.+)$",
    re.I | re.M,
)

WHOIS_PLACEHOLDER_RE = re.compile(
    r"^(?:redacted(?:\s+for\s+privacy)?|not disclosed|none|n/?a|unknown|"
    r"statutory masking enabled|-+)$",
    re.I,
)

# Trailing context is ``(?!\d)`` rather than ``\b`` because registry output
# glues the time straight on: ``2021-04-05T10:00:00Z`` has no word boundary
# between ``05`` and ``T``.
DATE_TOKEN_RES: tuple[re.Pattern[str], ...] = (
    re.compile(r"(\d{4})-(\d{2})-(\d{2})(?!\d)"),
    re.compile(r"(\d{1,2})-([A-Za-z]{3})-(\d{4})(?!\d)"),
    re.compile(r"(?<!\d)(\d{1,2})\.(\d{1,2})\.(\d{4})(?!\d)"),
    re.compile(r"(?<!\d)(\d{4})/(\d{2})/(\d{2})(?!\d)"),
    re.compile(r"(?<!\d)(\d{4})\.(\d{2})\.(\d{2})(?!\d)"),
)

MONTHS: dict[str, int] = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}

# eTLD+1 series: brand letters + a number run, optionally with a short suffix
# (toto4d) or a trailing number group (toto4d88).
# A brand label carrying a number run: digits may lead (88hoki) or trail
# (slot88), and a short unit suffix is common (toto4d, toto4d88). Labels longer
# than MAX_SERIES_LABEL are brand words, not series, so "24hourfitness" is out.
SERIES_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"^[a-z]{2,}\d{1,5}$"),
    re.compile(r"^[a-z]{2,}\d{1,4}[a-z]{1,3}$"),
    re.compile(r"^[a-z]{2,}\d{1,4}[a-z]{1,3}\d{1,4}$"),
    re.compile(r"^[a-z]{2,}[-_]?\d{1,5}[-_]?[a-z]{0,3}$"),
    re.compile(r"^\d{1,4}[a-z]{3,}$"),
    re.compile(r"^\d{1,4}[a-z]{3,}\d{1,4}$"),
)
MAX_SERIES_LABEL = 12

# Helpers ------------------------------------------------------------------- #
_TAG_RE = re.compile(r"<[^>]*>", re.S)
_TITLE_RE = re.compile(r"<title\b[^>]*>(.*?)</title\s*>", re.I | re.S)
_WS_RE = re.compile(r"\s+")
_SEP = r"(?:[\s\u00a0]+|&nbsp;|&#0*160;|&#x0*a0;)+"
# Boundaries block letters, not digits: judol brands glue numbers onto the
# term ("togel88", "slot88", "maxwin777"), and dropping those hits would lose
# the strongest content evidence. "scattered" still does not hit "scatter".
_KEYWORD_RES: dict[str, re.Pattern[str]] = {
    kw: re.compile(
        r"(?<![a-z])" + _SEP.join(re.escape(t) for t in kw.split()) + r"(?![a-z])",
        re.I,
    )
    for kw in JUDOL_KEYWORDS
}
_IPV4_RE = re.compile(r"^(?:(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)\.){3}(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)$")
_HOSTNAME_RE = re.compile(r"^(?!-)[a-z0-9-]{1,63}(?<!-)(\.(?!-)[a-z0-9-]{1,63}(?<!-))+$")


# --------------------------------------------------------------------------- #
# Text handling
# --------------------------------------------------------------------------- #
class _TextMap:
    """Tag-stripped text plus the raw-HTML range behind every text segment."""

    __slots__ = ("text", "_text_starts", "_spans")

    def __init__(self, segments: list[tuple[int, int, int]], text: str) -> None:
        # segments: (text_offset, html_offset, length)
        self.text = text
        self._text_starts = [seg[0] for seg in segments]
        self._spans = [(seg[1], seg[1] + seg[2]) for seg in segments]

    def _segment_index(self, index: int) -> int:
        if not self._spans:
            return 0
        i = bisect.bisect_right(self._text_starts, index) - 1
        return max(0, min(i, len(self._spans) - 1))

    def html_offset(self, index: int) -> int:
        """Raw-HTML offset of one text index, clamped into its segment."""
        if not self._spans:
            return 0
        i = self._segment_index(index)
        text_start, html_start, length = (
            self._text_starts[i],
            self._spans[i][0],
            self._spans[i][1] - self._spans[i][0],
        )
        return html_start + max(0, min(length, index - text_start))

    def html_span(self, start: int, end: int) -> tuple[int, int]:
        """Raw-HTML range covering every segment the text span touches.

        A match that begins in one text node and ends in the next (``Judi
        <b>online</b>``) widens to both full nodes, so the quote stays
        well-formed markup instead of a half-open tag.
        """
        if not self._spans:
            return 0, 0
        first = self._segment_index(start)
        last = self._segment_index(max(start, end - 1))
        return self._spans[first][0], self._spans[last][1]


def strip_tags_with_map(markup: str) -> _TextMap:
    """Return the visible text of *markup* plus a text-index -> html-range map.

    Segments are joined with a single space so that ``Judi <b>online</b>`` and
    ``Daftar Slot</h1>Judi`` keep word boundaries: a tag is a token break in
    rendered text, and the keyword matcher relies on that.
    """
    segments: list[tuple[int, int, int]] = []
    parts: list[str] = []
    cursor = 0
    text_len = 0

    def add_chunk(start: int, chunk: str) -> None:
        nonlocal text_len
        segments.append((text_len, start, len(chunk)))
        parts.append(chunk)
        parts.append(" ")
        text_len += len(chunk) + 1

    for match in _TAG_RE.finditer(markup):
        if match.start() > cursor:
            add_chunk(cursor, markup[cursor:match.start()])
        cursor = match.end()
    if cursor < len(markup):
        add_chunk(cursor, markup[cursor:])
    return _TextMap(segments, "".join(parts))


def normalize_whitespace(value: str) -> str:
    """Collapse runs of whitespace to single spaces and trim the ends."""
    return _WS_RE.sub(" ", value or "").strip()


def strip_tags(markup: str) -> str:
    """Remove tags and return whitespace-normalised text."""
    return normalize_whitespace(_TAG_RE.sub(" ", markup or ""))


def extract_title(markup: str) -> str:
    """Return the cleaned ``<title>`` text, or "" when there is no title."""
    if not markup:
        return ""
    match = _TITLE_RE.search(markup)
    if not match:
        return ""
    inner = _TAG_RE.sub(" ", match.group(1))
    return normalize_whitespace(html_mod.unescape(inner))


# --------------------------------------------------------------------------- #
# Keywords and quotes
# --------------------------------------------------------------------------- #
def _quote_for_span(
    markup: str, text_map: _TextMap, start: int, end: int, limit: int = 200, pad: int = 48
) -> str:
    """A short raw-HTML snippet proving the match (Gate G1 evidence).

    The window is cut from the original bytes, never re-rendered, so the quote
    can be grepped straight back out of ``page.html``. Edges snap outward to
    tag and word boundaries: a quote that ends inside ``<b>`` or mid-word is
    harder to verify and looks trimmed.
    """
    node_start, node_end = text_map.html_span(start, end)
    hit_start = text_map.html_offset(start)
    lo = max(node_start, hit_start - pad)
    hi = min(node_end, text_map.html_offset(max(start, end - 1)) + 1 + pad)

    # Snap the left edge forward to the start of a word.
    if lo > node_start:
        space = re.search(r"\s", markup[lo:hit_start])
        if space:
            lo += space.end()
    # Snap the right edge back to the end of a word (never before the match).
    match_end = text_map.html_offset(max(start, end - 1)) + 1
    if hi < node_end:
        back = markup[match_end:hi]
        space_index = max(back.rfind(" "), back.rfind("\n"), back.rfind("\t"))
        if space_index >= 0:
            hi = match_end + space_index
    # Widen through closing tags so the snippet is balanced markup.
    for _ in range(8):
        if not markup.startswith("</", hi):
            break
        close = markup.find(">", hi)
        if close < 0:
            break
        hi = close + 1

    snippet = markup[lo:hi].strip()
    # One enclosing closing tag is context; a run of them is noise.
    tail = re.search(r"(?:</[a-zA-Z][^>]*>)+$", snippet)
    if tail and tail.group(0).count("</") > 1:
        first_close = re.match(r"</[a-zA-Z][^>]*>", tail.group(0)).group(0)
        snippet = snippet[: tail.start()] + first_close
    if len(snippet) > limit:
        snippet = snippet[:limit].rstrip() + "\u2026"
    return snippet


def extract_keyword_hits(markup: str) -> tuple[list[str], list[str]]:
    """Return (unique keyword hits, one raw-HTML quote per hit).

    Matching runs on tag-stripped text so ``slot <b>gacor</b>`` still hits
    ``slot gacor``; the quote is cut from the original markup at the mapped
    offsets, so it is a byte prefix of what the server actually served.
    """
    if not markup:
        return [], []
    text_map = strip_tags_with_map(markup)
    haystack = text_map.text
    if not haystack.strip():
        return [], []
    hits: list[str] = []
    quotes: list[str] = []
    for keyword in JUDOL_KEYWORDS:
        match = _KEYWORD_RES[keyword].search(haystack)
        if not match:
            continue
        quote = _quote_for_span(markup, text_map, match.start(), match.end())
        if not quote:
            continue
        hits.append(keyword)
        quotes.append(quote)
    return hits, quotes


# --------------------------------------------------------------------------- #
# Trackers
# --------------------------------------------------------------------------- #
def extract_tracker_ids(markup: str) -> list[str]:
    """Extract GA4/GTM/UA, AdSense, Meta Pixel and chat-widget ids.

    Ids keep their provider prefix (``G-ABC123``, ``fbq:123``, ``tawk:a/b``) so a
    dossier table can say which provider each id belongs to.
    """
    if not markup:
        return []
    found: set[str] = set()
    for kind, pattern in TRACKER_PATTERNS:
        for match in pattern.finditer(markup):
            if kind in ("ga4", "gtm", "ua", "adsense"):
                found.add(match.group(0))
            elif kind == "pixel":
                found.add(f"fbq:{match.group(1)}")
            elif kind == "tawk":
                groups = [g for g in match.groups() if g]
                found.add("tawk:" + "/".join(groups))
            else:  # livechat, crisp
                found.add(f"{kind}:{match.group(1)}")
    return sorted(found)


# --------------------------------------------------------------------------- #
# WHOIS
# --------------------------------------------------------------------------- #
def parse_whois(text: str) -> tuple[str | None, str | None]:
    """Parse (registrar, creation date) from a WHOIS response.

    Scattered TLDs redact these fields; a placeholder is not a value, so it
    yields ``None`` rather than a claim the committee cannot reproduce.
    """
    if not text:
        return None, None
    registrar: str | None = None
    for pattern in WHOIS_REGISTRAR_RES:
        for match in pattern.finditer(text):
            candidate = normalize_whitespace(match.group(1))
            candidate = re.sub(r"\s*\((?:https?://[^)]*)\)\s*$", "", candidate)
            if not candidate or WHOIS_PLACEHOLDER_RE.match(candidate):
                continue
            registrar = candidate
            break
        if registrar:
            break

    created: str | None = None
    for match in WHOIS_CREATED_RE.finditer(text):
        raw_value = normalize_whitespace(match.group(1))
        if not raw_value or WHOIS_PLACEHOLDER_RE.match(raw_value):
            continue
        created = _normalize_date(raw_value)
        break
    return registrar, created


def _normalize_date(value: str) -> str:
    """Normalise the common WHOIS date shapes to YYYY-MM-DD, else keep the raw text."""
    for pattern in DATE_TOKEN_RES:
        match = pattern.search(value)
        if not match:
            continue
        groups = match.groups()
        if len(groups[0]) == 4:  # 2019-04-05, 2019/04/05, 2019.04.05
            year, month, day = groups
        elif groups[1].isalpha():  # 05-apr-2019
            year, month, day = groups[2], str(MONTHS.get(groups[1].lower(), "")), groups[0]
            if not month:
                continue
        else:  # 05.04.2019 (day first, as most registry outputs are)
            day, month, year = groups
        try:
            y, m, d = int(year), int(month), int(day)
        except ValueError:
            continue
        if not (1900 <= y <= 2100 and 1 <= m <= 12 and 1 <= d <= 31):
            continue
        return f"{y:04d}-{m:02d}-{d:02d}"
    return value


# --------------------------------------------------------------------------- #
# DNS
# --------------------------------------------------------------------------- #
def parse_dns(text: str) -> dict[str, list[str]]:
    """Parse ``capture_evidence.py`` dns.txt (dig sections) or zone-file style.

    Returns ``{"a": [...], "ns": [...], "cname": [...]}``; MX/TXT are ignored
    because they are not part of the cluster signal.
    """
    result: dict[str, list[str]] = {"a": [], "ns": [], "cname": []}
    if not text:
        return result
    current: str | None = None

    def add(rtype: str | None, value: str) -> None:
        value = value.strip().strip('"')
        if not rtype or not value:
            return
        if rtype == "A":
            if _IPV4_RE.match(value) and value not in result["a"]:
                result["a"].append(value)
        elif rtype == "NS":
            host = value.rstrip(".").lower()
            if _HOSTNAME_RE.match(host) and host not in result["ns"]:
                result["ns"].append(host)
        elif rtype == "CNAME":
            host = value.rstrip(".").lower()
            if _HOSTNAME_RE.match(host) and host not in result["cname"]:
                result["cname"].append(host)

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or line.startswith(";"):
            continue
        if line.startswith("$"):
            match = re.search(r"\b(A|AAAA|CNAME|NS|MX|TXT)\b", line)
            current = match.group(1) if match else None
            continue
        if line.lower().startswith("(no ") or line.lower() == "(empty)":
            continue
        parts = line.split()
        if "IN" in parts:
            idx = parts.index("IN")
            if idx + 1 < len(parts):
                add(parts[idx + 1].upper(), parts[-1])
            continue
        if len(parts) >= 5 and parts[-2].upper() in ("A", "AAAA", "NS", "CNAME"):
            add(parts[-2].upper(), parts[-1])
            continue
        if current:
            add(current, line)
    return result


# --------------------------------------------------------------------------- #
# Domains
# --------------------------------------------------------------------------- #
def normalize_host(raw: Any) -> str:
    """Lowercase a host, drop scheme/path/port/wildcard, keep it bare."""
    if not isinstance(raw, str):
        return ""
    host = raw.strip().lower()
    host = re.sub(r"^[a-z][a-z0-9+.-]*://", "", host)
    host = re.split(r"[/?#]", host, maxsplit=1)[0]
    host = host.split("@")[-1]
    host = host.split(":")[0]
    host = host.replace("*", "")
    host = host.strip(".")
    while host.startswith("www."):
        host = host[4:]
    return host


def etld1(host: str) -> str:
    """Group a hostname to its registrable domain (eTLD+1)."""
    labels = [x for x in normalize_host(host).split(".") if x]
    if not labels:
        return ""
    if len(labels) <= 2:
        return ".".join(labels)
    last2 = ".".join(labels[-2:])
    return ".".join(labels[-3:]) if last2 in MULTI_SUFFIX else last2


def brand_label(host: str) -> str:
    """First label of the registrable domain: ``slot88.xyz`` -> ``slot88``."""
    registered = etld1(host)
    return registered.split(".")[0] if registered else ""


def looks_like_naming_series(host: str) -> bool:
    """True when the brand label carries a number run (slot88, gacor777, toto4d)."""
    label = brand_label(host)
    if not label or len(label) > MAX_SERIES_LABEL or not re.search(r"\d", label):
        return False
    return any(pattern.match(label) for pattern in SERIES_PATTERNS)


# --------------------------------------------------------------------------- #
# Record helpers
# --------------------------------------------------------------------------- #
def _as_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [v.strip() for v in re.split(r"[,;\s]+", value) if v.strip()]
    if isinstance(value, dict):
        value = [value]
    out: list[str] = []
    if isinstance(value, Iterable):
        for item in value:
            if isinstance(item, str):
                out.append(item.strip())
            elif isinstance(item, dict):
                for key in ("value", "address", "data", "ip", "host", "name", "domain", "ns"):
                    raw = item.get(key)
                    if isinstance(raw, str) and raw.strip():
                        out.append(raw.strip())
                        break
    return [v for v in out if v]


def _normalize_sans(record: dict[str, Any]) -> list[str]:
    sans: list[str] = []
    for raw in _as_list(record.get("tls_san_domains")):
        host = normalize_host(re.sub(r"^\s*dns:", "", raw, flags=re.I))
        if host and _HOSTNAME_RE.match(host) and host not in sans:
            sans.append(host)
    return sans


def _favicon_hash(record: dict[str, Any]) -> str:
    raw = record.get("favicon_mmh3")
    if isinstance(raw, dict):
        for key in ("mmh3", "hash", "value"):
            if isinstance(raw.get(key), (str, int)) and str(raw.get(key)).strip():
                return str(raw[key]).strip()
        return ""
    if isinstance(raw, (str, int)) and str(raw).strip():
        return str(raw).strip()
    return ""


def record_domain(record: dict[str, Any]) -> str:
    """Best available host for the record, in the order Stage 2 may emit it."""
    for key in ("seed_domain", "domain", "host", "hostname", "url", "final_url"):
        host = normalize_host(record.get(key))
        if host:
            return host
    return ""


def compute_signal_classes(record: dict[str, Any]) -> list[str]:
    """ADR-003 independent signal classes present for this record, sorted."""
    classes: list[str] = []
    if record.get("tracker_ids") or _favicon_hash(record):
        classes.append("content_tracker")

    sans = _normalize_sans(record)
    if len({etld1(s) for s in sans if etld1(s)}) >= 2:
        classes.append("certificate")

    if _as_list(record.get("a_records")) or _as_list(record.get("ns_records")):
        classes.append("infrastructure")

    host = (record.get("etld1") or "").strip() or record_domain(record)
    if host and looks_like_naming_series(host):
        classes.append("naming_series")

    return sorted(classes)


def is_weak_signal_only(signal_classes: list[str]) -> bool:
    """Weak-signal-only means infrastructure is the *only* class matched."""
    return signal_classes == ["infrastructure"]


# --------------------------------------------------------------------------- #
# Evidence loading
# --------------------------------------------------------------------------- #
def resolve_evidence_dir(
    record: dict[str, Any],
    input_path: str | os.PathLike[str] | None = None,
    single_record: bool = False,
) -> Path | None:
    """Locate ``evidence_dir``, tolerating relative paths and missing fields."""
    raw: Any = record.get("evidence_dir") or record.get("evidence_path") or record.get("evidence")
    if isinstance(raw, dict):
        raw = raw.get("path") or raw.get("dir") or ""
    candidates: list[Path] = []
    if isinstance(raw, str) and raw.strip():
        base = Path(raw.strip()).expanduser()
        candidates.append(base)
        if not base.is_absolute():
            candidates.append(Path.cwd() / base)
            if input_path is not None:
                candidates.append(Path(input_path).resolve().parent / base)
            candidates.append(REPO_ROOT / base)
    elif input_path is not None and single_record:
        # Stage 2 may write a one-domain JSONL straight into the evidence
        # directory. Only safe for a single-record file: in a batch every
        # record would otherwise claim the same page.html, which is exactly
        # the reused-evidence defect HB §9.1 no. 3 penalises.
        sibling = Path(input_path).resolve().parent
        if any((sibling / name).is_file() for name in ("page.html", "whois.txt", "dns.txt")):
            candidates.append(sibling)
    for candidate in candidates:
        if candidate.is_dir():
            return candidate
    return candidates[0] if candidates else None


def _read_text(path: Path) -> str | None:
    try:
        if path.is_file():
            return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    return None


def load_sources(
    record: dict[str, Any],
    input_path: str | os.PathLike[str] | None = None,
    single_record: bool = False,
) -> dict[str, Any]:
    """Resolve the three evidence sources, disk first and inline second."""
    evidence_dir = resolve_evidence_dir(record, input_path, single_record)
    page: str | None = None
    whois: str | None = None
    dns: str | None = None
    if evidence_dir is not None:
        page = _read_text(evidence_dir / "page.html")
        whois = _read_text(evidence_dir / "whois.txt")
        dns = _read_text(evidence_dir / "dns.txt")

    if page is None:
        page = record.get("raw_html") or record.get("raw_html_snippet") or ""
    if whois is None:
        whois = record.get("whois_raw") or ""
    if isinstance(whois, dict):
        whois = json.dumps(whois, ensure_ascii=False)

    a_records = _as_list(record.get("a_records"))
    ns_records = _as_list(record.get("ns_records"))
    if dns:
        parsed = parse_dns(dns)
        a_records = a_records or parsed["a"]
        ns_records = ns_records or parsed["ns"]

    return {
        "page_html": page or "",
        "whois_text": whois or "",
        "a_records": a_records,
        "ns_records": ns_records,
    }


# --------------------------------------------------------------------------- #
# Enrichment
# --------------------------------------------------------------------------- #
#: ``etld1`` is emitted because dataset_compiler.py reads it as the first
#: spelling for its registrable-domain column, and because it is the key the
#: naming_series rule is decided on (ADR-003).
EXTRACTED_FIELDS: tuple[str, ...] = (
    "page_title",
    "keyword_hits",
    "keyword_count",
    "evidence_quotes",
    "tracker_ids",
    "registrar",
    "whois_created",
    "signal_classes",
    "weak_signal_only",
    "etld1",
)


def enrich_record(
    record: dict[str, Any],
    input_path: str | os.PathLike[str] | None = None,
    single_record: bool = False,
) -> dict[str, Any]:
    """Return a new record: upstream fields preserved, extracted fields added."""
    sources = load_sources(record, input_path, single_record)
    page_html: str = sources["page_html"]

    title = extract_title(page_html)
    hits, quotes = extract_keyword_hits(page_html)
    trackers = extract_tracker_ids(page_html)
    registrar, created = parse_whois(sources["whois_text"])

    enriched = dict(record)
    enriched["page_title"] = title
    enriched["keyword_hits"] = hits
    enriched["keyword_count"] = len(hits)
    enriched["evidence_quotes"] = quotes
    enriched["tracker_ids"] = trackers
    enriched["registrar"] = registrar
    enriched["whois_created"] = created

    # Signal classes are computed from the merged view: upstream addresses
    # (a_records/ns_records) plus whatever dns.txt supplied.
    view = dict(record)
    view["tracker_ids"] = trackers
    view["a_records"] = sources["a_records"]
    view["ns_records"] = sources["ns_records"]
    classes = compute_signal_classes(view)
    enriched["signal_classes"] = classes
    enriched["weak_signal_only"] = is_weak_signal_only(classes)
    enriched["etld1"] = etld1(record.get("etld1") or record_domain(record))

    # An `infrastructure` class must be citable: when it came from dns.txt
    # rather than from the upstream record, carry the addresses forward so the
    # dossier table and dataset_compiler.py can name them. Upstream values win.
    if not _as_list(record.get("a_records")) and sources["a_records"]:
        enriched["a_records"] = list(sources["a_records"])
    if not _as_list(record.get("ns_records")) and sources["ns_records"]:
        enriched["ns_records"] = list(sources["ns_records"])
    return enriched


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def _iter_jsonl(path: Path) -> Iterable[tuple[int, dict[str, Any] | None]]:
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for number, line in enumerate(handle, start=1):
            text = line.strip()
            if not text:
                continue
            try:
                record = json.loads(text)
            except json.JSONDecodeError as exc:
                print(f"WARN line {number}: not JSON ({exc}) -- skipped", file=sys.stderr)
                yield number, None
                continue
            if not isinstance(record, dict):
                print(f"WARN line {number}: not a JSON object -- skipped", file=sys.stderr)
                yield number, None
                continue
            yield number, record


def _count_records(path: Path, limit: int = 2) -> int:
    """Count non-blank JSON lines, stopping at *limit*: only 1-vs-many matters."""
    count = 0
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            if line.strip():
                count += 1
                if count >= limit:
                    break
    return count


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="signal_extractor.py",
        description="Stage 3: offline signal extraction over Stage 2 raw JSONL.",
    )
    parser.add_argument("--input", required=True, help="raw JSONL from passive_fetcher.py")
    parser.add_argument("--output", required=True, help="enriched JSONL to write")
    parser.add_argument("--quiet", action="store_true", help="suppress the summary on stderr")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    input_path = Path(args.input).expanduser()
    output_path = Path(args.output).expanduser()

    if not input_path.is_file():
        print(f"ERROR input not found: {input_path}", file=sys.stderr)
        return 2

    output_path.parent.mkdir(parents=True, exist_ok=True)
    single_record = _count_records(input_path) == 1

    total = kept = errors = 0
    keyword_total = 0
    tracker_total = 0
    weak_only = 0

    with output_path.open("w", encoding="utf-8") as out:
        for number, record in _iter_jsonl(input_path):
            total += 1
            if record is None:
                errors += 1
                continue
            try:
                enriched = enrich_record(record, input_path, single_record)
            except Exception as exc:  # keep the pipeline alive; the row is still auditable
                print(f"WARN line {number}: extraction failed ({exc})", file=sys.stderr)
                enriched = dict(record)
                for field in EXTRACTED_FIELDS:
                    default = [] if field.endswith("s") or field == "keyword_hits" else ""
                    enriched.setdefault(field, default)
                enriched["keyword_count"] = 0
                enriched["weak_signal_only"] = False
                enriched["extract_error"] = str(exc)
                errors += 1
            out.write(json.dumps(enriched, ensure_ascii=False, sort_keys=False) + "\n")
            kept += 1
            keyword_total += int(enriched.get("keyword_count") or 0)
            tracker_total += len(enriched.get("tracker_ids") or [])
            weak_only += 1 if enriched.get("weak_signal_only") else 0

    if not args.quiet:
        print(
            f"signal_extractor: {kept}/{total} records -> {output_path} "
            f"(keyword hits {keyword_total}, tracker ids {tracker_total}, "
            f"weak-signal-only {weak_only}, skipped {errors})",
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
