#!/usr/bin/env python3
"""`state/link.csv` — the scanner's single ledger, written atomically.

Two properties matter more than speed:

  * **Identity is eTLD+1.** Two subdomains of one operator are one row; two
    different free-host sites (`akun-login.pages.dev`, `ac-loginhtml-amp.pages.dev`)
    are two rows (ADR-003, ADR-006). Dedupe is keyed on `Candidate.etld1`.
  * **A killed run never corrupts the file.** Every write goes to a sibling
    `.tmp` file and is moved into place with `os.replace`, so a reader sees the
    old file or the new one, never half a row. A re-run skips what is already
    there instead of duplicating it.

The ledger also persists which keywords a run already finished
(`state/scanner/progress.json`), so a run that stopped after `togel` resumes at
`zeus` rather than spending the source budget again (review focus no. 2).

Python 3 standard library only.
"""

from __future__ import annotations

import csv
import io
import json
import os
import sys
from pathlib import Path
from typing import Iterable

if __package__ in (None, ""):  # pragma: no cover - direct-script import
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from scanner.model import CSV_COLUMNS, Candidate, now_wib
else:  # scripts/ is on sys.path whenever `scanner` was importable
    from scanner.model import CSV_COLUMNS, Candidate, now_wib

DEFAULT_STATE_DIR = "state"
DEFAULT_LINK_CSV = "state/link.csv"
PROGRESS_NAME = "progress.json"


def _atomic_write_text(path: Path, text: str) -> None:
    """Write `text` to `path` via a sibling temporary file and `os.replace`.

    The temporary file lives in the same directory so the replace is a rename on
    one filesystem, which is the operation that is actually atomic. On failure the
    temporary file is removed and the original is untouched.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    try:
        with open(tmp, "w", encoding="utf-8", newline="") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


class Ledger:
    """Read, dedupe and append candidates in `state/link.csv`."""

    def __init__(self, path: Path | str = DEFAULT_LINK_CSV, *,
                 progress_path: Path | str | None = None,
                 require_provenance: bool = False) -> None:
        self.path = Path(path)
        self.progress_path = (
            Path(progress_path) if progress_path is not None
            else self.path.parent / "scanner" / PROGRESS_NAME
        )
        #: The CLI turns this on: a row with no `source`, `source_query` or
        #: `first_seen` cannot be re-derived, so it is refused at write time
        #: (plan, Global Constraints). Off for direct unit use.
        self.require_provenance = require_provenance
        self._rows: dict[str, Candidate] | None = None

    # -- read -------------------------------------------------------------
    def load(self) -> dict[str, Candidate]:
        """Load the ledger keyed by eTLD+1; a missing file is an empty ledger.

        A malformed row is skipped rather than aborting: one bad line from an
        older format must not make a resumable run look corrupted.
        """
        rows: dict[str, Candidate] = {}
        if self.path.is_file():
            with open(self.path, encoding="utf-8", newline="") as handle:
                for record in csv.DictReader(handle):
                    candidate = Candidate.from_dict(record)
                    key = candidate.etld1 or candidate.domain
                    if not key:
                        continue
                    rows.setdefault(key, candidate)
        self._rows = rows
        return rows

    def _loaded(self) -> dict[str, Candidate]:
        return self._rows if self._rows is not None else self.load()

    @property
    def rows(self) -> dict[str, Candidate]:
        """All rows currently in the ledger, loaded on first use."""
        return self._loaded()

    # -- write ------------------------------------------------------------
    def append(self, candidates: Iterable[Candidate]) -> int:
        """Append new candidates; return how many rows were actually written.

        Collisions are resolved in favour of the row already in the ledger: the
        first sighting is the provenance the dossier can replay. Rows without a
        usable eTLD+1 are dropped — they cannot be keyed and cannot be re-fetched.
        """
        rows = self._loaded()
        fresh: list[Candidate] = []
        for candidate in candidates:
            key = candidate.etld1 or candidate.domain
            if not key or key in rows:
                continue
            if self.require_provenance and not (
                candidate.source and candidate.source_query and candidate.first_seen
            ):
                continue
            rows[key] = candidate
            fresh.append(candidate)

        if not fresh:
            return 0

        ordered = list(rows.values())
        buffer = _csv_text(ordered)
        _atomic_write_text(self.path, buffer)
        return len(fresh)

    # -- resume -----------------------------------------------------------
    def done_keywords(self) -> set[str]:
        """Keywords recorded as finished in `state/scanner/progress.json`."""
        payload = self._read_progress()
        raw = payload.get("completed_keywords", [])
        if not isinstance(raw, list):
            return set()
        return {str(item) for item in raw if str(item).strip()}

    def mark_keyword_done(self, keyword: str) -> None:
        """Record one finished keyword, preserving earlier entries."""
        keyword = str(keyword).strip()
        if not keyword:
            return
        payload = self._read_progress()
        completed = payload.get("completed_keywords")
        if not isinstance(completed, list):
            completed = []
        if keyword not in completed:
            completed.append(keyword)
        payload["completed_keywords"] = [str(item) for item in completed]
        payload["updated_at"] = now_wib()
        _atomic_write_text(
            self.progress_path,
            json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        )

    def _read_progress(self) -> dict:
        if not self.progress_path.is_file():
            return {}
        try:
            payload = json.loads(self.progress_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, UnicodeError, OSError):
            return {}
        return payload if isinstance(payload, dict) else {}


def _csv_text(rows: Iterable[Candidate]) -> str:
    """Render the whole ledger as CSV text, header first, `\\n` line endings."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(CSV_COLUMNS)
    for candidate in rows:
        writer.writerow(candidate.to_row())
    return buffer.getvalue()
