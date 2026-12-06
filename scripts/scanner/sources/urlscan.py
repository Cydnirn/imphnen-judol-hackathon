#!/usr/bin/env python3
"""urlscan.io Search API adapter — the scanner's primary discovery source.

Why this source: the search index already holds the pages, so the scanner reads
what urlscan observed instead of contacting a target itself. Measured on
2026-12-06: `page.title:slot`, `page.title:zeus` and `page.title:togel` returned
100 % judol rows in a 100-row sample, ~1.3 s per sequential query, no key and no
rate limit. That is why it is the only source allowed to do bulk discovery.

Paging is **by keyword, not by offset**. The API returns `total` and `results`
with no usable cursor (`next` absent, `has_more` present), so a caller that wants
more rows issues another title keyword, not another page request.

Read-only: GET only, never a POST/PUT/DELETE, and the target domain is only ever
recorded as a string.
"""

from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable

if __package__ in (None, ""):  # pragma: no cover - direct-script import
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))
    from scanner.model import Candidate, now_wib
else:  # scripts/ is on sys.path whenever `scanner` was importable
    from scanner.model import Candidate, now_wib

SEARCH_ENDPOINT = "https://urlscan.io/api/v1/search/"
TITLE_OPERATOR = "page.title"
USER_AGENT = "h303-passive-scanner/1.0 (+research; read-only; no-auth)"

#: Title keywords with measured judol precision (2026-12-06). One keyword is one
#: page of results; the API has no cursor, so this list is the paging mechanism.
DEFAULT_KEYWORDS: tuple[str, ...] = (
    "slot", "togel", "maxwin", "gacor", "rtp", "zeus", "olympus", "hoki",
    "jackpot", "bandar", "pasaran", "judi",
)

#: HTTP statuses worth another attempt. 429 is explicit in the handbook as "not a
#: penalty, back off and retry" (HB §13.3); a 5xx is the index having a bad minute.
RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})


class SourceError(RuntimeError):
    """A source could not answer after retries. The run records it as skipped."""


def build_search_url(keyword: str, size: int = 100) -> str:
    """Build a title-search URL for one keyword.

    The whole query is percent-encoded once, so `page.title` and the colon survive
    as `page.title%3A…` and a multi-word keyword becomes `%20`, not `+`.
    """
    query = f"{TITLE_OPERATOR}:{keyword.strip()}"
    encoded = urllib.parse.quote(query, safe="")
    return f"{SEARCH_ENDPOINT}?q={encoded}&size={int(size)}"


def _notes(page: dict[str, Any]) -> str:
    """Compact, human-readable provenance urlscan gave us beyond the columns."""
    bits: list[str] = []
    status = page.get("status")
    if status not in (None, ""):
        bits.append(f"status={status}")
    tls_days = page.get("tlsValidDays")
    if tls_days not in (None, ""):
        bits.append(f"tls_valid_days={tls_days}")
    apex_age = page.get("apexDomainAgeDays")
    if apex_age not in (None, ""):
        bits.append(f"apex_age_days={apex_age}")
    return ";".join(bits)


def parse_results(payload: dict[str, Any], keyword: str, seen_at: str) -> list[Candidate]:
    """Map a search response onto candidates, one per registrable domain.

    A result with no `page.domain` is skipped: it cannot be re-fetched and cannot
    back a claim. Duplicate domains inside one payload (several scans of the same
    site) collapse to the first occurrence; the ledger dedupes across runs.
    """
    if not isinstance(payload, dict):
        return []
    results = payload.get("results")
    if not isinstance(results, list):
        return []

    source_query = f"{TITLE_OPERATOR}:{keyword.strip()}"
    rows: list[Candidate] = []
    seen: set[str] = set()
    for item in results:
        if not isinstance(item, dict):
            continue
        page = item.get("page")
        if not isinstance(page, dict):
            continue
        domain = page.get("domain") or page.get("apexDomain") or ""
        if not isinstance(domain, str) or not domain.strip():
            continue

        candidate = Candidate.from_dict({
            "domain": domain,
            "source": "urlscan",
            "source_query": source_query,
            "first_seen": seen_at,
            "title": page.get("title") or "",
            "ip": page.get("ip") or "",
            "asn": page.get("asnname") or "",
            "server": page.get("server") or "",
            "tls_issuer": page.get("tlsIssuer") or "",
            "domain_age_days": page.get("domainAgeDays"),
            "screenshot_url": item.get("screenshot") or "",
            "result_url": item.get("result") or "",
            "notes": _notes(page),
        })
        if not candidate.domain:
            continue
        key = candidate.etld1 or candidate.domain
        if key in seen:
            continue
        seen.add(key)
        rows.append(candidate)
    return rows


def _close_quietly(exc: BaseException) -> None:
    """Close an `HTTPError`'s response body so it does not linger to cleanup."""
    close = getattr(exc, "close", None)
    if callable(close):
        try:
            close()
        except Exception:  # pragma: no cover - close() on a detached body
            pass


def _get(url: str, timeout: int, http: Callable[..., Any]) -> bytes:
    """One GET, returning the raw body. Raises whatever `http` raises."""
    request = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        method="GET",
    )
    with http(request, timeout=timeout) as response:
        return response.read()


def search(
    keyword: str,
    *,
    size: int = 100,
    timeout: int = 40,
    http: Callable[..., Any] = urllib.request.urlopen,
    retries: int = 3,
    backoff: float = 1.0,
    sleep: Callable[[float], None] = time.sleep,
    seen_at: str | None = None,
) -> list[Candidate]:
    """Search one title keyword and return its candidates.

    A 429 or 5xx is retried up to `retries` attempts with `backoff * 2**n` seconds
    between them. When every attempt fails, `SourceError` is raised — never an
    empty list — so the runner records the keyword as skipped instead of treating
    a dead source as a keyword with no results.
    """
    url = build_search_url(keyword, size)
    attempts = max(int(retries), 1)
    last_reason = "no attempt made"
    for attempt in range(attempts):
        try:
            raw = _get(url, timeout, http)
        except urllib.error.HTTPError as exc:
            last_reason = f"HTTP {exc.code}"
            code = exc.code
            _close_quietly(exc)
            if code not in RETRY_STATUSES:
                raise SourceError(f"urlscan {keyword!r}: HTTP {code}") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_reason = f"{type(exc).__name__}: {exc}"
        else:
            try:
                payload = json.loads(raw.decode("utf-8", "replace"))
            except (json.JSONDecodeError, UnicodeError) as exc:
                raise SourceError(
                    f"urlscan {keyword!r}: response is not JSON ({exc})"
                ) from exc
            return parse_results(payload, keyword, seen_at or now_wib())

        if attempt + 1 < attempts and backoff:
            sleep(backoff * (2 ** attempt))

    raise SourceError(f"urlscan {keyword!r}: gave up after {attempts} attempts ({last_reason})")
