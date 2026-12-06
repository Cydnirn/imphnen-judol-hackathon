#!/usr/bin/env python3
"""Stage 1 of the passive OSINT pipeline: harvest and dedupe seed domains.

Reads whatever the team already has — hand-typed lists, a spreadsheet export, a
JSONL from an earlier run, optionally one Certificate Transparency query — and
writes a single normalized seed file with one record per registrable domain
(eTLD+1). Deduping on eTLD+1 rather than on the hostname is deliberate: ADR-003
fixes a cluster as a set of eTLD+1s, so counting two subdomains of one operator
as two seeds would inflate every later cluster-size claim.

Passive and read-only. No seed domain is ever contacted; the only outbound
request is the crt.sh lookup the operator asks for with `--crtsh-query`, which
reads a public certificate log.

Usage:
  python3 scripts/crawler/seed_harvester.py --input seeds/manual.txt \\
      --input seeds/dump.csv --output state/crawl_seeds.jsonl \\
      --existing state/crawl_seeds.jsonl --shard-size 40 --seed-source manual
  python3 scripts/crawler/seed_harvester.py --crtsh-query "%.slot%.xyz" \\
      --seed-source crt.sh --output state/crawl_seeds_crt.jsonl

An input line, CSV row or JSONL object that cannot be normalized is skipped with
a warning on stderr; one bad seed never aborts a batch.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

if __package__ in (None, ""):  # running as a script, not as scripts.crawler.*
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from crawler.schema import (  # noqa: E402
        CSV_COLUMNS,
        extract_etld1,
        normalize_domain,
        now_iso,
    )
else:  # pragma: no cover - exercised through the package-relative import
    from .schema import CSV_COLUMNS, extract_etld1, normalize_domain, now_iso

CRTSH_URL = "https://crt.sh/?q={query}&output=json"
CRTSH_TIMEOUT = 15
USER_AGENT = "h303-passive-seed-harvester/1.0 (+research; read-only)"
TEXT_SUFFIXES = {".txt", ".list", ".lst"}
CSV_SUFFIXES = {".csv", ".tsv"}
JSONL_SUFFIXES = {".jsonl", ".ndjson", ".json"}
HOST_KEYS = ("domain", "url", "host", "hostname", "site")
# Stage 1 fills these four; every key must exist in schema.CSV_COLUMNS so the
# JSONL and a later CSV export cannot drift apart. Checked at import time.
SEED_FIELDS = ("domain", "etld1", "seed_source", "discovered_at")

if not set(SEED_FIELDS) <= set(CSV_COLUMNS):  # pragma: no cover - schema guard
    raise ImportError("crawler.schema.CSV_COLUMNS is missing a Stage 1 field: "
                      f"{sorted(set(SEED_FIELDS) - set(CSV_COLUMNS))}")


class HarvestStats:
    """Counters for the run summary — no records, just how many of what."""

    def __init__(self) -> None:
        self.read = 0
        self.invalid = 0
        self.duplicate = 0
        self.already_seen = 0
        self.written = 0
        self.subdomains_collapsed = 0


def warn(message: str) -> None:
    print(f"WARN: {message}", file=sys.stderr)


def iter_txt(path: Path) -> list[str]:
    """One seed per line; full-line `#` comments and trailing ` # …` are ignored."""
    out: list[str] = []
    with path.open(encoding="utf-8-sig", errors="replace") as fh:
        for line in fh:
            text = line.strip()
            if not text or text.startswith("#"):
                continue
            # Trailing comment only when preceded by whitespace, so a URL fragment
            # such as `/#/login` survives intact.
            for sep in (" #", "\t#"):
                if sep in text:
                    text = text.split(sep, 1)[0].rstrip()
                    break
            if text:
                out.append(text)
    return out


def iter_csv(path: Path) -> list[str]:
    """Rows of a CSV/TSV export: a `domain`/`url` column, else the first column."""
    delimiter = "\t" if path.suffix.lower() == ".tsv" else ","
    out: list[str] = []
    with path.open(encoding="utf-8-sig", errors="replace", newline="") as fh:
        reader = csv.reader(fh, delimiter=delimiter)
        column: int | None = None
        for row in reader:
            if not row or not any(cell.strip() for cell in row):
                continue
            if column is None:
                lowered = [cell.strip().lower() for cell in row]
                for key in HOST_KEYS:
                    if key in lowered:
                        column = lowered.index(key)
                        break
                if column is not None:
                    continue  # that row was the header
                column = 0
            if column < len(row):
                value = row[column].strip()
                if value:
                    out.append(value)
    return out


def iter_jsonl(path: Path) -> list[str]:
    """One JSON object per line with `domain`, `url`, or `host`.

    A whole-document JSON array of objects (a plain `.json` export) is accepted
    too, since that is what most spreadsheet and API dumps actually are.
    """
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    stripped = text.lstrip()
    if stripped.startswith("["):
        try:
            document = json.loads(text)
        except json.JSONDecodeError as exc:
            warn(f"{path}: not a valid JSON array ({exc.msg}) — no seeds read")
            return []
        out: list[str] = []
        for index, item in enumerate(document, 1):
            if isinstance(item, str) and item.strip():
                out.append(item.strip())
            elif isinstance(item, dict):
                for key in HOST_KEYS:
                    value = item.get(key)
                    if isinstance(value, str) and value.strip():
                        out.append(value.strip())
                        break
                else:
                    warn(f"{path}[{index}]: no {'/'.join(HOST_KEYS)} key — skipped")
            else:
                warn(f"{path}[{index}]: not a string or object — skipped")
        return out

    out = []
    for lineno, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError as exc:
            warn(f"{path}:{lineno}: not JSON ({exc.msg}) — skipped")
            continue
        if isinstance(obj, str):
            out.append(obj)
            continue
        if not isinstance(obj, dict):
            warn(f"{path}:{lineno}: JSON is not an object — skipped")
            continue
        for key in HOST_KEYS:
            value = obj.get(key)
            if isinstance(value, str) and value.strip():
                out.append(value.strip())
                break
        else:
            warn(f"{path}:{lineno}: no {'/'.join(HOST_KEYS)} key — skipped")
    return out


def read_input(path: Path) -> list[str]:
    """Dispatch on suffix; anything unknown is read as a plain text list."""
    suffix = path.suffix.lower()
    if suffix in CSV_SUFFIXES:
        return iter_csv(path)
    if suffix in JSONL_SUFFIXES:
        return iter_jsonl(path)
    if suffix in TEXT_SUFFIXES:
        return iter_txt(path)
    warn(f"{path}: unknown suffix {suffix or '(none)'} — read as a text list")
    return iter_txt(path)


def crtsh_candidates(query: str, timeout: int = CRTSH_TIMEOUT) -> list[str]:
    """Names from a crt.sh JSON response. Any failure returns `[]` and warns.

    crt.sh is best-effort by nature: it rate-limits, times out, and occasionally
    returns an HTML error page with `output=json`. A failure here must not fail
    the batch that had nothing to do with it.
    """
    url = CRTSH_URL.format(query=urllib.parse.quote(query, safe=""))
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT,
                                                   "Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = response.read()
    except urllib.error.HTTPError as exc:
        warn(f"crt.sh HTTP {exc.code} for {query!r} — continuing without it")
        return []
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        warn(f"crt.sh unreachable for {query!r} ({exc}) — continuing without it")
        return []

    try:
        rows = json.loads(payload.decode("utf-8", "replace"))
    except (json.JSONDecodeError, UnicodeError) as exc:
        warn(f"crt.sh returned no JSON for {query!r} ({exc}) — continuing without it")
        return []
    if not isinstance(rows, list):
        warn(f"crt.sh returned {type(rows).__name__}, not a list — ignored")
        return []

    names: list[str] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        values = [row.get("name_value"), row.get("common_name")]
        for value in values:
            if not isinstance(value, str):
                continue
            for raw in value.splitlines():
                name = raw.strip().lstrip("*").lstrip(".")
                if name:
                    names.append(name)
    return names


def load_existing(path: Path) -> tuple[set[str], list[dict]]:
    """eTLD+1 keys and raw records already present in an earlier seed file."""
    seen: set[str] = set()
    kept: list[dict] = []
    with path.open(encoding="utf-8-sig", errors="replace") as fh:
        for lineno, line in enumerate(fh, 1):
            text = line.strip()
            if not text:
                continue
            try:
                obj = json.loads(text)
            except json.JSONDecodeError:
                warn(f"{path}:{lineno}: existing record is not JSON — ignored")
                continue
            if not isinstance(obj, dict):
                continue
            key = obj.get("etld1") or obj.get("domain")
            if not isinstance(key, str):
                continue
            etld = extract_etld1(key) or normalize_domain(key)
            if not etld:
                continue
            seen.add(etld)
            kept.append(obj)
    return seen, kept


def build_records(candidates: list[str], source: str, discovered_at: str,
                  seen: set[str], stats: HarvestStats) -> list[dict]:
    """Normalize, dedupe on eTLD+1 keeping the first sighting, and shape records.

    `seen` is mutated in place so a caller may chain several sources through it;
    it holds eTLD+1 keys that already have a record.
    """
    records: list[dict] = []
    from_input: set[str] = set()
    for raw in candidates:
        stats.read += 1
        domain = normalize_domain(raw)
        if not domain:
            stats.invalid += 1
            warn(f"{source}: ignored unparseable seed {raw!r}")
            continue
        etld = extract_etld1(domain)
        if not etld:
            stats.invalid += 1
            warn(f"{source}: {domain!r} has no registrable domain — ignored")
            continue
        if etld in seen:
            if etld in from_input:
                stats.duplicate += 1
            else:
                stats.already_seen += 1
            if domain != etld:
                stats.subdomains_collapsed += 1
            continue
        seen.add(etld)
        from_input.add(etld)
        records.append({
            "domain": domain,
            "etld1": etld,
            "seed_source": source,
            "discovered_at": discovered_at,
        })
    return records


def write_jsonl(path: Path, records: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        for record in records:
            fh.write(json.dumps(record, ensure_ascii=False, sort_keys=False) + "\n")


def write_shards(records: list[dict], shards_dir: Path, shard_size: int) -> list[Path]:
    """Split into balanced shards of at most `shard_size` records, round-robin.

    Round-robin keeps every shard within one record of the others, so a fixed
    per-shard time budget stays honest across lanes.
    """
    if shard_size <= 0 or not records:
        return []
    count = (len(records) + shard_size - 1) // shard_size
    buckets: list[list[dict]] = [[] for _ in range(count)]
    for index, record in enumerate(records):
        buckets[index % count].append(record)

    shards_dir.mkdir(parents=True, exist_ok=True)
    # A stale shard from an earlier, larger run must not survive to be processed.
    for old in sorted(shards_dir.glob("shard_*.jsonl")):
        old.unlink()

    written: list[Path] = []
    for number, bucket in enumerate(buckets, 1):
        target = shards_dir / f"shard_{number:03d}.jsonl"
        write_jsonl(target, bucket)
        written.append(target)
    return written


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Harvest and dedupe passive OSINT seed domains (Stage 1).",
    )
    parser.add_argument(
        "--input", action="append", default=[], metavar="PATH",
        help="seed file, repeatable: .txt one per line, .csv/.tsv with a "
             "domain/url column, .jsonl with a domain/url key",
    )
    parser.add_argument(
        "--output", default="state/crawl_seeds.jsonl", metavar="PATH",
        help="normalized seed JSONL (default: state/crawl_seeds.jsonl)",
    )
    parser.add_argument(
        "--existing", metavar="PATH",
        help="existing seed JSONL to deduplicate against (read, never modified)",
    )
    parser.add_argument(
        "--shard-size", type=int, default=0, metavar="N",
        help="if >0, also write balanced shards of at most N records each",
    )
    parser.add_argument(
        "--shards-dir", default="state/shards", metavar="PATH",
        help="directory for shard_001.jsonl, ... (default: state/shards)",
    )
    parser.add_argument(
        "--seed-source", default="manual", metavar="LABEL",
        help="seed_source recorded on every record (default: manual)",
    )
    parser.add_argument(
        "--crtsh-query", metavar="QUERY",
        help="also query https://crt.sh/?q=QUERY&output=json (wildcards with %%; "
             "passive public CT log, 15s timeout, failure is not fatal)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(sys.argv[1:] if argv is None else argv)
    stats = HarvestStats()
    discovered_at = now_iso()

    if not args.input and not args.crtsh_query:
        print("FATAL: nothing to harvest — pass --input and/or --crtsh-query",
              file=sys.stderr)
        return 2
    if args.shard_size < 0:
        print("FATAL: --shard-size must be >= 0", file=sys.stderr)
        return 2

    seen: set[str] = set()
    existing_records: list[dict] = []
    if args.existing:
        existing_path = Path(args.existing)
        if existing_path.is_file():
            seen, existing_records = load_existing(existing_path)
            print(f"existing: {len(seen)} registrable domains already known "
                  f"({existing_path})")
        else:
            warn(f"--existing {existing_path} does not exist — starting fresh")

    candidates: list[str] = []
    for source in args.input:
        path = Path(source)
        if not path.is_file():
            print(f"FATAL: input not found: {path}", file=sys.stderr)
            return 2
        rows = read_input(path)
        print(f"input: {len(rows):5d} candidates from {path}")
        candidates.extend(rows)

    if args.crtsh_query:
        ct_rows = crtsh_candidates(args.crtsh_query)
        if ct_rows:
            print(f"crt.sh: {len(ct_rows):5d} names for {args.crtsh_query!r}")
        else:
            warn(f"crt.sh gave nothing usable for {args.crtsh_query!r}")
        candidates.extend(ct_rows)

    records = build_records(candidates, args.seed_source, discovered_at, seen, stats)

    # When --existing points at --output, the run is incremental: keep what was
    # already there and append this run's new findings rather than truncating it.
    incremental = bool(args.existing) and Path(args.existing) == Path(args.output)
    merged = (existing_records + records) if incremental else records

    if not records:
        print("no new registrable domains — nothing written", file=sys.stderr)
        # An empty run must not leave a stale seed file behind to be mistaken for
        # this run's output — but never delete the file we were told to dedupe
        # against.
        target = Path(args.output)
        if target.is_file() and not incremental:
            target.unlink()
        return 0

    output = Path(args.output)
    write_jsonl(output, merged)
    stats.written = len(records)

    print(f"read {stats.read}, wrote {stats.written} new -> {output} "
          f"({len(merged)} records total)")
    print(f"  skipped: {stats.invalid} unparseable, {stats.duplicate} duplicate in "
          f"input, {stats.already_seen} already in --existing")
    print(f"  collapsed {stats.subdomains_collapsed} subdomain sighting(s) into "
          f"their registrable domain")

    shards = write_shards(records, Path(args.shards_dir), args.shard_size)
    if shards:
        sizes = ", ".join(f"{p.name}={sum(1 for line in p.read_text(encoding='utf-8').splitlines() if line.strip())}"
                          for p in shards)
        print(f"shards: {len(shards)} in {args.shards_dir} ({sizes})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
