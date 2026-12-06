"""The one row shape the discovery scanner writes (`state/link.csv`).

Every source normalises into `Candidate`; the ledger stores exactly
`CSV_COLUMNS`. Keeping the model and the CSV header in one place is what stops a
later source from adding a field that the ledger silently drops.

Provenance is not optional (plan, Global Constraints): a candidate without
`source`, `source_query` and `first_seen` is rejected at write time by the
ledger, so the fields exist on every row even when a source cannot fill them.

Python 3 standard library only.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any, Mapping

if __package__ in (None, ""):  # pragma: no cover - direct-script import
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from crawler.schema import extract_etld1, normalize_domain, now_iso
else:  # scripts/ is on sys.path whenever `scanner` was importable
    from crawler.schema import extract_etld1, normalize_domain, now_iso

#: Integer-ish fields. `domain_age_days` is genuinely nullable (urlscan omits it
#: for some scans); `judol_score` is a count and defaults to 0.
NULLABLE_INT_FIELDS = ("domain_age_days",)
INT_FIELDS = ("domain_age_days", "judol_score")


def _as_int(value: Any) -> int | None:
    """Read an int from a CSV cell or a JSON number; `None` when it is not one."""
    if value is None or isinstance(value, bool):
        return None if value is None else int(value)
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    text = str(value).strip()
    if not text:
        return None
    try:
        return int(text)
    except ValueError:
        try:
            return int(float(text))
        except ValueError:
            return None


def _as_str(value: Any) -> str:
    """Render any scalar for a string field; `None` becomes `""`."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    text = str(value)
    return text.strip()


@dataclass(frozen=True)
class Candidate:
    """One candidate registrable domain, as a source reported it.

    Frozen on purpose: `precision.classify` returns a copy, so a row's raw
    evidence and its verdict can never drift apart in place.
    """

    domain: str = ""
    etld1: str = ""
    source: str = ""
    source_query: str = ""
    first_seen: str = ""
    title: str = ""
    ip: str = ""
    asn: str = ""
    server: str = ""
    tls_issuer: str = ""
    domain_age_days: int | None = None
    judol_score: int = 0
    precision_verdict: str = ""
    ad_library_id: str = ""
    advertiser: str = ""
    screenshot_url: str = ""
    result_url: str = ""
    notes: str = ""

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Candidate":
        """Build a candidate from a loose mapping (JSON result or CSV dict).

        Missing keys become `""` / `None` rather than raising: a source that
        omits `tlsIssuer` is an ordinary row, not a broken one. `domain` is
        normalised to the submission contract's shape and `etld1` is derived
        from it when the source did not supply one (ADR-003, ADR-006).
        """
        values: dict[str, Any] = {}
        for field in fields(cls):
            values[field.name] = data.get(field.name)

        domain = normalize_domain(_as_str(values["domain"]))
        if not domain:
            # Keep an unparseable string as empty: a row that cannot be
            # normalised cannot be re-fetched and must not masquerade as a domain.
            domain = ""
        values["domain"] = domain

        provided_etld1 = normalize_domain(_as_str(values["etld1"]))
        values["etld1"] = extract_etld1(domain) if domain else extract_etld1(provided_etld1)

        for field in fields(cls):
            if field.name in INT_FIELDS:
                continue
            values[field.name] = _as_str(values[field.name])

        age = _as_int(values["domain_age_days"])
        values["domain_age_days"] = age
        score = _as_int(values["judol_score"])
        values["judol_score"] = 0 if score is None else score

        return cls(**values)

    def to_row(self) -> list[str]:
        """Render the candidate as CSV cells, in `CSV_COLUMNS` order."""
        row: list[str] = []
        for field in fields(self):
            value = getattr(self, field.name)
            if value is None:
                row.append("")
            elif isinstance(value, bool):
                row.append("true" if value else "false")
            else:
                row.append(str(value))
        return row


#: Exact column order of `state/link.csv`, derived from the dataclass so the two
#: can never disagree. Do not reorder without a migration note in the ledger.
CSV_COLUMNS: list[str] = [field.name for field in fields(Candidate)]


def now_wib() -> str:
    """Current instant as ISO 8601 with the explicit `+07:00` offset.

    Delegates to `crawler.schema.now_iso` so `first_seen` and `found_at` use the
    same clock and format (G0 requires the offset, not just a date).
    """
    return now_iso()
