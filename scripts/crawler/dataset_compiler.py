#!/usr/bin/env python3
"""Compile enriched OSINT crawl records into one deduplicated dataset.

Stage 4 of the passive crawler. It consumes JSONL rows produced by
``signal_extractor.py`` (one JSON object per line, one line per host) and emits
a single CSV plus a run summary:

  state/osint_crawl_dataset.csv    one row per registrable domain (eTLD+1)
  state/osint_crawl_summary.json   counts the orchestrator reads before a
                                   cluster slot is committed (ADR-003)

Two rules from the handbook shape the output, and neither is cosmetic:

  * Identity is the **registrable domain**, never the host (ADR-003, HB §6.3
    no. 4). Subdomains of one operator are one row; a second subdomain is
    confirmation credit at most (HB §9.2 no. 12).
  * A cluster needs **≥2 independent signal classes**, and NS pair / shared IP
    / ASN are the weak class (HB §8 no. 4). The summary therefore counts only
    ``live_candidate`` rows that carry two non-weak classes, so a weak-signal
    pile cannot look like a ready cluster.

Deduplicate by eTLD+1, preferring in this order: ``live_candidate`` over
parked/dead/error, then more signal classes, then more keyword hits, then the
newer ``discovered_at``. Rows are sorted by triage status, then signal richness.

Python 3 standard library only: this must run where nothing is installed.

Usage:
  python3 scripts/crawler/dataset_compiler.py --inputs state/enriched.jsonl
  python3 scripts/crawler/dataset_compiler.py \\
      --inputs 'state/run/enriched.*.jsonl' --output state/osint_crawl_dataset.csv
"""

from __future__ import annotations

import argparse
import csv
import glob
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

WIB = timezone(timedelta(hours=7))

#: Exact column order of the output CSV. Downstream consumers (the dossier
#: builder, the cluster table) index by name, but the order is fixed here so a
#: diff between two runs stays readable.
COLUMNS = [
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

#: Fields serialized as `;`-delimited strings inside one CSV cell.
LIST_FIELDS = (
    "keyword_hits",
    "a_records",
    "ns_records",
    "tls_san_domains",
    "tracker_ids",
    "signal_classes",
)

#: Ranking and sort order. Lower rank sorts first (more valuable row).
TRIAGE_ORDER = {"live_candidate": 0, "parked": 1, "dead": 2, "error": 3}
UNKNOWN_TRIAGE_RANK = len(TRIAGE_ORDER)

#: Signal classes that are weak on their own (HB §8 no. 4, ADR-003): they may
#: corroborate a cluster, but they never make one. `signal_extractor.py` emits
#: `infrastructure` for the NS/A/ASN class and calls a row weak-signal-only when
#: that is its *only* class; the other spellings are accepted so a stage rename
#: cannot quietly turn a weak class into a cluster-carrying one.
WEAK_SIGNAL_CLASSES = frozenset(
    {
        "asn",
        "dns_ns_pair",
        "infrastructure",
        "ip",
        "nameserver",
        "nameservers",
        "ns",
        "ns_pair",
        "shared_hosting",
        "shared_infrastructure",
        "shared_ip",
    }
)

#: Accepted input key spellings per output column. The first name is the one
#: `signal_extractor.py` writes; the rest keep the compiler working when a stage
#: is renamed or a row came from an older run.
ALIASES: dict[str, tuple[str, ...]] = {
    "domain": ("domain", "seed_domain", "host", "hostname"),
    "etld1": ("etld1", "eTLD1", "registrable_domain"),
    "seed_source": ("seed_source", "source", "seed", "seed_from"),
    "discovered_at": ("discovered_at", "found_at", "discovered", "timestamp"),
    "triage_status": ("triage_status", "triage", "status"),
    "http_status": ("http_status", "status_code", "http_code"),
    "final_url": ("final_url", "url", "final"),
    "redirect_hops": ("redirect_hops", "redirects", "hops"),
    "server_header": ("server_header", "server"),
    "page_title": ("page_title", "title"),
    "keyword_hits": ("keyword_hits", "keywords", "keyword_matches"),
    "keyword_count": ("keyword_count", "n_keywords"),
    "html_sha256": ("html_sha256", "body_sha256", "content_sha256", "html_hash"),
    "a_records": ("a_records", "a", "ipv4"),
    "ns_records": ("ns_records", "ns", "nameservers"),
    "registrar": ("registrar", "whois_registrar"),
    "whois_created": ("whois_created", "created", "creation_date", "whois_created_at"),
    "tls_san_domains": ("tls_san_domains", "san_domains", "san", "certificate_san"),
    "favicon_mmh3": ("favicon_mmh3", "favicon_hash", "favicon"),
    "tracker_ids": ("tracker_ids", "trackers", "tracker"),
    "signal_classes": ("signal_classes", "signals", "signal_class", "classes"),
    "weak_signal_only": ("weak_signal_only", "weak_only"),
    "evidence_dir": ("evidence_dir", "evidence", "evidence_path"),
}

#: Two-label public suffixes that need three labels to reach the registrable
#: domain. Kept in step with `scripts/submission_helper.py` so the crawler and
#: the validator agree on what one domain is (ADR-003).
MULTI_SUFFIX = frozenset(
    {
        # Indonesia
        "co.id", "my.id", "web.id", "ac.id", "or.id", "net.id", "sch.id",
        "go.id", "mil.id", "biz.id", "desa.id", "ponpes.id", "d.id",
        # generic second-level registries seen in judol footprints
        "co.uk", "org.uk", "ac.uk", "gov.uk", "me.uk", "com.au", "net.au",
        "org.au", "co.nz", "co.za", "com.br", "com.sg", "com.my", "co.in",
        "com.ph", "com.vn", "co.th", "co.kr", "com.tr", "com.mx", "com.ar",
        "com.hk", "com.tw", "co.jp", "ne.jp", "or.jp",
        # hosting and free-DNS suffixes that behave like public suffixes
        "pages.dev", "workers.dev", "vercel.app", "netlify.app", "web.app",
        "firebaseapp.com", "github.io", "blogspot.com", "r2.dev",
    }
)


# --------------------------------------------------------------------------- #
# Normalization helpers
# --------------------------------------------------------------------------- #
def normalize_host(value: Any) -> str:
    """Lowercase a host, dropping scheme, ``www.``, port, path and trailing dot."""
    if value is None:
        return ""
    text = str(value).strip().lower()
    if not text:
        return ""
    for scheme in ("https://", "http://", "//"):
        if text.startswith(scheme):
            text = text[len(scheme):]
            break
    # cut authority at the first path/query/fragment/port delimiter
    for sep in ("/", "?", "#", ":"):
        text = text.split(sep, 1)[0]
    text = text.strip(".")
    while text.startswith("www."):
        text = text[4:]
    return text


def etld1(host: Any) -> str:
    """Group a hostname to its registrable domain (eTLD+1).

    A two-label public suffix (``co.id``) needs three labels, so
    ``slot1.judi.co.id`` -> ``judi.co.id``, and ``a.slot1.judi.co.id`` too.
    Anything that cannot be grouped is returned as normalized, not dropped: a
    host that survives the fetch is worth seeing even when malformed.
    """
    text = normalize_host(host)
    if not text:
        return ""
    labels = [part for part in text.split(".") if part]
    if len(labels) <= 2:
        return ".".join(labels)
    if ".".join(labels[-2:]) in MULTI_SUFFIX:
        return ".".join(labels[-3:])
    return ".".join(labels[-2:])


def _pick(row: Mapping[str, Any], column: str) -> Any:
    """Return the first present, non-``None`` value for a column's aliases."""
    for key in ALIASES.get(column, (column,)):
        if key in row:
            value = row[key]
            if value is not None:
                return value
    return None


def _as_list(value: Any) -> list[str]:
    """Coerce a scalar or collection into a deduplicated list of strings.

    Accepts a real list/tuple/set, a ``;``/`,`/newline-separated string, or a
    single scalar. Order is preserved (first occurrence wins) and empty items
    are dropped: the same tracker id twice is noise in the dossier's table.
    """
    if value is None:
        return []
    items: Iterable[Any]
    if isinstance(value, (list, tuple, set, frozenset)):
        items = value
    elif isinstance(value, str):
        text = value.strip()
        if not text:
            return []
        for sep in ("\n", ";", ","):
            if sep in text:
                items = text.split(sep)
                break
        else:
            items = [text]
    else:
        items = [value]

    out: list[str] = []
    seen: set[str] = set()
    for item in items:
        if item is None:
            continue
        text = str(item).strip()
        if not text or text in seen:
            continue
        seen.add(text)
        out.append(text)
    return out


def _as_bool(value: Any, default: bool = False) -> bool:
    """Read a JSON scalar as a boolean without trusting its spelling."""
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    text = str(value).strip().lower()
    if text in {"true", "t", "yes", "y", "1", "on"}:
        return True
    if text in {"false", "f", "no", "n", "0", "off", ""}:
        return False
    return default


def _as_int(value: Any, default: int = 0) -> int:
    """Read an integer-ish scalar, falling back to ``default`` on nonsense."""
    if value is None or isinstance(value, bool):
        return default
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    text = str(value).strip()
    if not text:
        return default
    try:
        return int(text)
    except ValueError:
        try:
            return int(float(text))
        except ValueError:
            return default


def _scalar(value: Any) -> str:
    """Render a non-list field for CSV: ``None`` is empty, booleans are words."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, (list, tuple, set, frozenset)):
        return ";".join(_as_list(value))
    return str(value)


def _parse_instant(value: Any) -> datetime | None:
    """Parse an ISO-8601 timestamp; ``None`` when absent or unparseable."""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:  # naive: assume WIB, the team's working clock
        return parsed.replace(tzinfo=WIB)
    return parsed


def triage_rank(status: str) -> int:
    """Sort rank for a triage status; unknown statuses land last."""
    return TRIAGE_ORDER.get(str(status or "").strip().lower(), UNKNOWN_TRIAGE_RANK)


def independent_signal_classes(classes: Sequence[str]) -> list[str]:
    """Return the classes that can carry a cluster on their own (non-weak).

    Case and separators are folded first, so ``NS-Pair`` and ``ns_pair`` are the
    same weak class. The original spelling is what the CSV shows; this list is
    only used for counting (HB §8 no. 4).
    """
    out: list[str] = []
    seen: set[str] = set()
    for raw in classes:
        key = raw.strip().lower().replace("-", "_").replace(" ", "_")
        if not key or key in seen:
            continue
        seen.add(key)
        if key in WEAK_SIGNAL_CLASSES:
            continue
        out.append(raw)
    return out


# --------------------------------------------------------------------------- #
# Row shaping
# --------------------------------------------------------------------------- #
def normalize_row(raw: Mapping[str, Any]) -> dict[str, Any]:
    """Project one input object onto the CSV columns, keeping lists as lists.

    Nothing here raises on a missing or misspelled field: a crawl row with no
    WHOIS answer is a normal row, not an error, and dropping it would hide the
    domain from the cluster table.
    """
    row: dict[str, Any] = {}
    for column in COLUMNS:
        value = _pick(raw, column)
        row[column] = _as_list(value) if column in LIST_FIELDS else value

    domain = normalize_host(row.get("domain"))
    row["domain"] = domain
    # The compiler owns eTLD+1, not the upstream stage (ADR-003): derive it from
    # the host so a fetcher that groups by hostname cannot inflate a cluster,
    # and fall back to the supplied value only when there is no host to use.
    provided_etld1 = normalize_host(_pick(raw, "etld1"))
    row["etld1"] = etld1(domain) if domain else etld1(provided_etld1)

    classes = _as_list(row.get("signal_classes"))
    row["signal_classes"] = classes

    if _pick(raw, "keyword_count") is None:
        row["keyword_count"] = len(_as_list(row.get("keyword_hits")))
    else:
        row["keyword_count"] = _as_int(_pick(raw, "keyword_count"), len(_as_list(row.get("keyword_hits"))))

    # Weak-only is read from the row when the extractor set it, and derived
    # otherwise: a row whose every class is NS/IP/ASN is weak by construction.
    if _pick(raw, "weak_signal_only") is None:
        row["weak_signal_only"] = bool(classes) and not independent_signal_classes(classes)
    else:
        row["weak_signal_only"] = _as_bool(_pick(raw, "weak_signal_only"))

    for column in ("http_status", "redirect_hops"):
        raw_value = _pick(raw, column)
        row[column] = "" if raw_value in (None, "") else str(_as_int(raw_value, 0))

    for column in COLUMNS:
        if column in LIST_FIELDS:
            continue
        if column in ("keyword_count", "weak_signal_only"):
            continue
        value = row[column]
        if isinstance(value, (list, tuple, set, frozenset)):
            row[column] = ";".join(_as_list(value))
        elif value is not None and not isinstance(value, str):
            row[column] = _scalar(value)

    row["_signal_count"] = len(classes)
    row["_independent_count"] = len(independent_signal_classes(classes))
    row["_keyword_count"] = _as_int(row.get("keyword_count"), 0)
    row["_discovered_at"] = _parse_instant(row.get("discovered_at"))
    return row


def dedupe_key(row: Mapping[str, Any]) -> tuple:
    """Ranking key for the winner of an eTLD+1 group; larger is better.

    1. ``live_candidate`` beats parked/dead/error (a dead row is not evidence).
    2. More signal classes beats fewer (richer cluster material).
    3. More keyword hits beats fewer.
    4. Newer ``discovered_at`` beats older.
    Ties keep the earliest input row, so a re-run on the same files is stable.
    """
    instant = row["_discovered_at"]
    return (
        -triage_rank(row.get("triage_status", "")),
        row["_signal_count"],
        row["_keyword_count"],
        instant.timestamp() if instant is not None else float("-inf"),
    )


def sort_key(row: Mapping[str, Any]) -> tuple:
    """Deterministic output order: status, then richness, then eTLD+1."""
    return (
        triage_rank(row.get("triage_status", "")),
        -row["_signal_count"],
        -row["_keyword_count"],
        str(row.get("etld1", "")),
        str(row.get("domain", "")),
    )


def select_rows(rows: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Keep one row per eTLD+1 (best rank) and sort the survivors.

    Rows without a usable eTLD+1 are kept under their normalized domain so a
    malformed host is still visible; a row with neither is dropped, because a
    domain-less line cannot be re-fetched and cannot back a claim (G1).
    """
    best: dict[str, dict[str, Any]] = {}
    for row in rows:
        key = row["etld1"] or row["domain"]
        if not key:
            continue
        current = best.get(key)
        if current is None or dedupe_key(row) > dedupe_key(current):
            best[key] = row
    return sorted(best.values(), key=sort_key)


# --------------------------------------------------------------------------- #
# Input / output
# --------------------------------------------------------------------------- #
def expand_inputs(patterns: Iterable[str]) -> list[str]:
    """Expand globs and files into a stable, de-duplicated path list.

    A pattern with no match is an error, not a silent empty run: an empty
    dataset is indistinguishable from a broken stage, and the summary would
    look like a valid crawl of zero domains.
    """
    paths: list[str] = []
    seen: set[str] = set()
    for pattern in patterns:
        matches = sorted(glob.glob(pattern, recursive=True)) if any(ch in pattern for ch in "*?[") else []
        if not matches:
            candidates = [pattern]
        else:
            candidates = matches
        for candidate in candidates:
            path = Path(candidate)
            if not path.is_file():
                raise FileNotFoundError(f"input not found: {pattern!r} (resolved {candidate!r})")
            resolved = str(path.resolve())
            if resolved in seen:
                continue
            seen.add(resolved)
            paths.append(str(path))
    return paths


def read_rows(paths: Iterable[str]) -> tuple[list[dict[str, Any]], int]:
    """Read JSONL files and return (normalized rows, total parsed line count).

    Blank lines are ignored. A malformed line is reported on stderr and skipped
    rather than aborting the compile: a truncated last line from a killed fetch
    stage must not throw away the other 40 000 rows.
    """
    rows: list[dict[str, Any]] = []
    parsed = 0
    for path in paths:
        with open(path, encoding="utf-8") as handle:
            for lineno, line in enumerate(handle, 1):
                text = line.strip()
                if not text:
                    continue
                try:
                    raw = json.loads(text)
                except json.JSONDecodeError as exc:
                    print(f"warning: {path}:{lineno}: skipped malformed JSON ({exc})", file=sys.stderr)
                    continue
                if not isinstance(raw, dict):
                    print(f"warning: {path}:{lineno}: skipped non-object row", file=sys.stderr)
                    continue
                parsed += 1
                rows.append(normalize_row(raw))
    return rows, parsed


def build_summary(
    all_rows: Sequence[Mapping[str, Any]],
    selected: Sequence[Mapping[str, Any]],
    total_input_rows: int,
    generated_at: datetime | None = None,
) -> dict[str, Any]:
    """Build the summary JSON: what the crawl saw, and what survived as identity."""
    when = generated_at or datetime.now(WIB)

    by_status: dict[str, int] = {status: 0 for status in TRIAGE_ORDER}
    for row in selected:
        status = str(row.get("triage_status") or "").strip()
        by_status[status] = by_status.get(status, 0) + 1

    multi_signal = sum(
        1
        for row in selected
        if str(row.get("triage_status") or "").strip().lower() == "live_candidate"
        and row["_independent_count"] >= 2
        and not row["weak_signal_only"]
    )

    hashes: dict[str, set[str]] = {}
    for row in selected:
        digest = str(row.get("html_sha256") or "").strip()
        if not digest:
            continue
        identity = str(row.get("etld1") or row.get("domain") or "").strip()
        if not identity:
            continue
        hashes.setdefault(digest, set()).add(identity)
    shared = {digest: sorted(members) for digest, members in sorted(hashes.items()) if len(members) >= 2}

    return {
        "generated_at": when.astimezone(WIB).isoformat(timespec="seconds"),
        "total_input_rows": total_input_rows,
        "unique_etld1_rows": len(selected),
        "duplicates_removed": max(total_input_rows - len(selected), 0),
        "by_triage_status": dict(sorted(by_status.items())),
        "multi_signal_candidates": multi_signal,
        "shared_html_hashes": shared,
    }


def write_csv(path: str | Path, rows: Sequence[Mapping[str, Any]]) -> None:
    """Write the dataset CSV with the exact header order in ``COLUMNS``."""
    target = Path(path)
    if target.parent and str(target.parent) not in ("", "."):
        target.parent.mkdir(parents=True, exist_ok=True)
    with open(target, "w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(COLUMNS)
        for row in rows:
            writer.writerow([serialize_cell(row, column) for column in COLUMNS])


def serialize_cell(row: Mapping[str, Any], column: str) -> str:
    """Render one CSV cell: lists as `;`-delimited, ``None`` as empty."""
    if column in LIST_FIELDS:
        return ";".join(_as_list(row.get(column)))
    if column == "keyword_count":
        return str(_as_int(row.get(column), 0))
    if column == "weak_signal_only":
        return "true" if _as_bool(row.get(column), False) else "false"
    return _scalar(row.get(column))


def write_summary(path: str | Path, summary: Mapping[str, Any]) -> None:
    """Write the summary JSON (UTF-8, trailing newline, stable key order)."""
    target = Path(path)
    if target.parent and str(target.parent) not in ("", "."):
        target.parent.mkdir(parents=True, exist_ok=True)
    with open(target, "w", encoding="utf-8") as handle:
        json.dump(summary, handle, indent=2, ensure_ascii=False)
        handle.write("\n")


def compile_dataset(
    inputs: Iterable[str],
    output: str | Path = "state/osint_crawl_dataset.csv",
    summary: str | Path = "state/osint_crawl_summary.json",
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Run the whole compile: expand, read, dedupe, sort, write, summarize."""
    paths = expand_inputs(inputs)
    all_rows, total = read_rows(paths)
    selected = select_rows(all_rows)
    result = build_summary(all_rows, selected, total)
    write_csv(output, selected)
    write_summary(summary, result)
    return selected, result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dataset_compiler.py",
        description="Compile enriched crawler JSONL into one deduplicated CSV + summary.",
    )
    parser.add_argument(
        "--inputs",
        nargs="+",
        required=True,
        metavar="PATH",
        help="one or more enriched JSONL files or glob patterns",
    )
    parser.add_argument(
        "--output",
        default="state/osint_crawl_dataset.csv",
        help="CSV path (default: %(default)s)",
    )
    parser.add_argument(
        "--summary",
        default="state/osint_crawl_summary.json",
        help="summary JSON path (default: %(default)s)",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        selected, summary = compile_dataset(args.inputs, args.output, args.summary)
    except FileNotFoundError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(
        f"wrote {len(selected)} rows to {args.output} "
        f"({summary['total_input_rows']} input rows, "
        f"{summary['duplicates_removed']} duplicates removed, "
        f"{summary['multi_signal_candidates']} multi-signal live candidates)"
    )
    print(f"wrote summary to {args.summary}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
