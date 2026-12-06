"""Shared schema for the passive OSINT pipeline.

One record per registrable domain (eTLD+1). Stage 1 fills four fields —
`domain`, `etld1`, `seed_source`, `discovered_at` — and every later stage adds
the columns it can support with evidence. `CSV_COLUMNS` is the single source of
truth for that flat shape so a later export cannot drift from the JSONL.

Normalization answers to the same rule the submission contract uses
(`docs/agents/CONTRACTS.md` §3.3, enforced as gate G0): lowercase, no scheme, no
`www.`, no path/query/fragment/port, no trailing dot. Grouping follows ADR-003:
a cluster is a set of eTLD+1s, so a subdomain must never be counted as a new
domain.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

# Handbook deadlines are WIB (UTC+07:00) and `found_at`/`discovered_at` carry the
# explicit offset; "+07:00" is required, not cosmetic.
WIB = timezone(timedelta(hours=7))

# Column order is part of the contract — do not reorder.
CSV_COLUMNS: list[str] = [
    "domain",
    "etld1",
    "seed_source",
    "discovered_at",
    "triage_status",
    "http_status",
    "final_url",
    "redirect_hops",
    "server_header",
    "page_title",
    "keyword_hits",
    "keyword_count",
    "html_sha256",
    "a_records",
    "ns_records",
    "registrar",
    "whois_created",
    "tls_san_domains",
    "favicon_mmh3",
    "tracker_ids",
    "signal_classes",
    "weak_signal_only",
    "evidence_dir",
]

# Two-label public suffixes met in Indonesian and regional hostnames, plus the
# free-host registries judol operators use as throwaways (ADR-006). Not the full
# Public Suffix List — the subset that stops the common "subdomain counted as a
# new domain" error. Mirrors validate_submission.MULTI_SUFFIX on purpose.
#
# The free-host block is not "foreign noise to delete": `akun-login.pages.dev` and
# `ac-loginhtml-amp.pages.dev` are two operators, and without these entries both
# collapse to `pages.dev`, so the second one is silently lost (ADR-006). Keep them.
MULTI_SUFFIX: frozenset[str] = frozenset({
    "co.id", "ac.id", "or.id", "web.id", "sch.id", "go.id", "mil.id", "net.id",
    "biz.id", "my.id", "ponpes.id", "desa.id", "co.uk", "org.uk", "com.au",
    "co.jp", "com.sg", "com.my", "co.in", "com.br", "com.tr", "co.za",
    # free-host registries: the registrable unit is the label before the registry
    "pages.dev", "blogspot.com", "vercel.app", "netlify.app", "github.io",
    "weebly.com", "web.app", "firebaseapp.com", "r2.dev", "workers.dev",
})

# ASCII hostname label: alphanumeric edges, hyphens allowed inside, 1-63 chars.
_LABEL_RE = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\Z")
# A top-level label is alphabetic, or a punycode/IDN form such as `xn--9dbhblg6d`.
_TLD_RE = re.compile(r"(?:[a-z]{2,63}|xn--[a-z0-9]+(?:-[a-z0-9]+)*)\Z")

_SCHEME_RE = re.compile(r"^[a-z][a-z0-9+.-]*://", re.I)


def now_iso() -> str:
    """Current instant in WIB as ISO 8601 with an explicit `+07:00` offset."""
    return datetime.now(WIB).isoformat(timespec="seconds")


def normalize_domain(raw: str) -> str:
    """Reduce any seed spelling to a bare hostname; `""` when it is not one.

    Accepts scheme, `www.`, credentials, port, path, query, fragment, mixed case,
    a trailing dot, and leading/trailing space. Returns the empty string rather
    than raising so a batch importer can skip a bad line and keep the rest — the
    caller decides whether an empty result is fatal.
    """
    if not isinstance(raw, str):
        return ""
    value = raw.strip()
    if not value:
        return ""
    value = _SCHEME_RE.sub("", value)
    # Drop userinfo: the host starts after the last '@' before any path.
    value = value.split("/", 1)[0]
    value = value.split("?", 1)[0]
    value = value.split("#", 1)[0]
    value = value.split("\\", 1)[0]
    if "@" in value:
        value = value.rsplit("@", 1)[1]
    # Bracketed IPv6 literal is not a registrable domain.
    if value.startswith("["):
        return ""
    # A port is only a port when the part after the colon is numeric; anything else
    # (`example.com:notaport`) is a malformed seed, not a hostname.
    if ":" in value:
        host, _, port = value.partition(":")
        if not port.isdigit():
            return ""
        value = host
    value = value.lower().strip()
    while value.endswith("."):
        value = value[:-1]
    while value.startswith("www."):
        value = value[4:]
    while value.endswith("."):
        value = value[:-1]
    if not value or len(value) > 253:
        return ""
    if any(ord(ch) > 127 for ch in value):
        try:
            value = value.encode("idna").decode("ascii")
        except (UnicodeError, ValueError):
            return ""
    labels = value.split(".")
    if len(labels) < 2:
        return ""
    if not all(_LABEL_RE.match(label) for label in labels):
        return ""
    if not _TLD_RE.match(labels[-1]):
        return ""
    return value


def extract_etld1(domain: str) -> str:
    """Return the registrable domain (eTLD+1) of a hostname, or `""`.

    `a.b.example.co.id` -> `example.co.id`; `example.com` -> `example.com`.
    A suffix with no registrable label left (`co.id` on its own, or a lone `com`)
    has no eTLD+1 and yields `""`.
    """
    host = normalize_domain(domain)
    if not host:
        return ""
    labels = host.split(".")
    if len(labels) < 2:
        return ""
    last_two = ".".join(labels[-2:])
    if last_two in MULTI_SUFFIX:
        if len(labels) < 3:
            return ""
        return ".".join(labels[-3:])
    return last_two
