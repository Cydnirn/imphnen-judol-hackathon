#!/usr/bin/env python3
"""Discover judol candidate domains from public sources into `state/link.csv`.

This is the scanner's only entry point. It queries public search APIs, scores
each candidate with the precision gate, and appends the survivors to one CSV
ledger with provenance. It never fetches a candidate, never writes under
`submissions/`, and never authenticates anywhere (AGENTS.md §2.7, §9).

    python3 scripts/scanner/run_scan.py --source urlscan --keyword slot --keyword togel
    python3 scripts/scanner/run_scan.py --source urlscan --limit 200
    python3 scripts/scanner/run_scan.py --source all --keyword "slot gacor" --dry-run
    python3 scripts/scanner/run_scan.py --export-snapshot   # refresh the committed seeds

Exit codes:
  0  every keyword ran and its rows were written
  2  a setup problem: unreadable state dir, missing dependency, bad flag
  3  one or more keywords were skipped after retries / source errors; the rows
     from the keywords that did work are still written

Why 3 rather than 0 or 1: a skipped keyword is a real, reportable outcome of a
run that otherwise succeeded, and a CI harness needs to tell "the source was
down for one keyword" apart from "the scanner is broken".

Python 3 standard library only.
"""

from __future__ import annotations

import argparse
import csv
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Iterable, Sequence

if __package__ in (None, ""):  # pragma: no cover - direct-script import
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from scanner.ledger import Ledger
    from scanner.model import CSV_COLUMNS, Candidate, now_wib
    from scanner.precision import classify
    from scanner.sources import adlibrary as adlibrary_source
    from scanner.sources import urlscan
else:
    from .ledger import Ledger
    from .model import CSV_COLUMNS, Candidate, now_wib
    from .precision import classify
    from .sources import adlibrary as adlibrary_source
    from .sources import urlscan

DEFAULT_LINK_CSV = "state/link.csv"
DEFAULT_STATE_DIR = "state"
DEFAULT_SNAPSHOT = "docs/agents/SEEDS-live.csv"

#: Only rows the gate called judol may enter the committed snapshot; a snapshot
#: of maybes would be a list of accusations, and HB §9.1 no. 6 penalises a
#: reported non-judol domain at -2 each.
SNAPSHOT_VERDICT = "judol"
SNAPSHOT_MAX_ROWS = 200

EXIT_OK = 0
EXIT_SETUP = 2
EXIT_PARTIAL = 3


class SetupError(RuntimeError):
    """A problem that makes the whole run impossible, not just one keyword."""


class KeywordSkipped(RuntimeError):
    """One keyword could not be scanned; the rest of the run continues."""


def discover(
    keywords: Sequence[str],
    *,
    source: str = "urlscan",
    size: int = 100,
    searcher: Callable[..., list[Candidate]] | None = None,
    ad_source: Any = None,
    report: Callable[[str], None] = print,
) -> tuple[list[Candidate], list[tuple[str, str]], list[str]]:
    """Run every keyword through the chosen source.

    Returns `(rows, skipped, completed)` where `skipped` pairs a keyword with the
    reason it was dropped and `completed` names the keywords that produced a
    result (possibly empty). The separation matters: a keyword that legitimately
    found nothing is not a failure, and the two must not be reported as one.
    """
    rows: list[Candidate] = []
    skipped: list[tuple[str, str]] = []
    completed: list[str] = []
    seen_at = now_wib()

    urlscan_search = searcher or urlscan.search
    owns_ad_source = False
    if source == "adlibrary" and ad_source is None:
        ad_source = adlibrary_source.AdLibrarySource()
        owns_ad_source = True

    try:
        for keyword in keywords:
            try:
                found: list[Candidate] = []
                if source in ("urlscan", "all"):
                    found += urlscan_search(keyword, size=size, seen_at=seen_at)
                if source in ("adlibrary", "all"):
                    found += ad_source.search(keyword, seen_at=seen_at)
            except (urlscan.SourceError, adlibrary_source.AdLibraryError, OSError) as exc:
                # A source that cannot answer is reported per keyword and the
                # run continues; silently returning [] would look like a clean
                # keyword that found nothing, which is how a dead source hides.
                skipped.append((keyword, str(exc)))
                report(f"skip {keyword!r}: {exc}")
                continue
            scored = [classify(candidate) for candidate in found]
            rows.extend(scored)
            completed.append(keyword)
            judol = sum(1 for c in scored if c.precision_verdict == SNAPSHOT_VERDICT)
            report(f"{keyword!r}: {len(scored)} rows ({judol} judol)")
    finally:
        if owns_ad_source and ad_source is not None:
            ad_source.close()

    return rows, skipped, completed


def _cap(rows: Iterable[Candidate], limit: int) -> list[Candidate]:
    """Trim to `limit`, keeping the higher-scoring rows first when over budget."""
    materialised = list(rows)
    if limit <= 0 or len(materialised) <= limit:
        return materialised
    ranked = sorted(materialised, key=lambda c: (-c.judol_score, c.domain))
    return ranked[:limit]


def write_snapshot(rows: Iterable[Candidate], path: Path, *, stamp: str | None = None) -> int:
    """Write the committed seed snapshot: judol rows only, ranked, capped.

    A snapshot is an editable, citable artefact, so it carries its own header
    line naming the instant it was taken. The live `state/link.csv` is the thing
    that churns; this file is the dated evidence of what the scanner believed.
    """
    selected = [r for r in rows if r.precision_verdict == SNAPSHOT_VERDICT]
    selected.sort(key=lambda c: (-c.judol_score, c.first_seen, c.domain))
    selected = selected[:SNAPSHOT_MAX_ROWS]
    path.parent.mkdir(parents=True, exist_ok=True)
    taken = stamp or now_wib()
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(f"# snapshot: {taken}\n")
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(CSV_COLUMNS)
        for row in selected:
            writer.writerow(row.to_row())
    return len(selected)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="run_scan.py",
        description="Harvest judol candidate domains from public sources into a CSV ledger.",
    )
    parser.add_argument(
        "--source", choices=("urlscan", "adlibrary", "all"), default="urlscan",
        help="which source to query (default: urlscan, the only one with measured precision)",
    )
    parser.add_argument(
        "--keyword", action="append", default=[], metavar="TEXT",
        help="search keyword, repeatable; defaults to the source's own keyword list",
    )
    parser.add_argument("--size", type=int, default=100, help="urlscan results per keyword")
    parser.add_argument(
        "--limit", type=int, default=0,
        help="cap rows written this run (0 = no cap); highest-scoring win",
    )
    parser.add_argument(
        "--state-dir", default=DEFAULT_STATE_DIR, metavar="PATH",
        help=f"state directory (default: {DEFAULT_STATE_DIR})",
    )
    parser.add_argument(
        "--link-csv", default=DEFAULT_LINK_CSV, metavar="PATH",
        help=f"ledger CSV (default: {DEFAULT_LINK_CSV})",
    )
    parser.add_argument(
        "--snapshot", default=DEFAULT_SNAPSHOT, metavar="PATH",
        help=f"committed seed snapshot written by --export-snapshot (default: {DEFAULT_SNAPSHOT})",
    )
    parser.add_argument(
        "--export-snapshot", action="store_true",
        help="write the committed snapshot from the existing ledger and exit",
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="scan and report, but write nothing to disk",
    )
    return parser


def main(argv: Sequence[str] | None = None, *, report: Callable[[str], None] = print) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    state_dir = Path(args.state_dir)
    link_csv = Path(args.link_csv)

    # --export-snapshot works from the ledger alone and never touches a network.
    if args.export_snapshot:
        try:
            ledger = Ledger(link_csv, progress_path=state_dir / "scanner" / "progress.json")
            rows = list(ledger.load().values())
        except OSError as exc:
            report(f"error: cannot read {link_csv}: {exc}")
            return EXIT_SETUP
        if not rows:
            report(f"error: {link_csv} holds no rows; run a scan first")
            return EXIT_SETUP
        written = write_snapshot(rows, Path(args.snapshot))
        report(f"snapshot: {written} judol rows -> {args.snapshot}")
        return EXIT_OK

    keywords = list(args.keyword) or list(urlscan.DEFAULT_KEYWORDS)
    if args.size <= 0:
        report("error: --size must be positive")
        return EXIT_SETUP

    try:
        state_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        report(f"error: cannot create {state_dir}: {exc}")
        return EXIT_SETUP

    rows, skipped, completed = discover(
        keywords, source=args.source, size=args.size, report=report
    )
    rows = _cap(rows, args.limit)

    if args.dry_run:
        report(f"dry-run: {len(rows)} rows from {len(completed)} keyword(s), nothing written")
        for candidate in rows[:5]:
            report(f"  {candidate.domain} {candidate.precision_verdict} {candidate.judol_score}")
        if skipped:
            report(f"dry-run: {len(skipped)} keyword(s) skipped")
            return EXIT_PARTIAL
        return EXIT_OK

    try:
        ledger = Ledger(link_csv, progress_path=state_dir / "scanner" / "progress.json")
        ledger.load()
        written = ledger.append(rows)
        for keyword in completed:
            ledger.mark_keyword_done(keyword)
    except OSError as exc:
        report(f"error: cannot write {link_csv}: {exc}")
        return EXIT_SETUP

    report(f"wrote {written} new rows to {link_csv} ({len(rows)} scanned)")
    if skipped:
        report(f"WARNING: {len(skipped)} keyword(s) skipped; rows above are still valid")
        return EXIT_PARTIAL
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
