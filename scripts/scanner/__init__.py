"""Discovery scanner for judol candidate domains — passive, public-source only.

The package has one job: harvest candidate registrable domains from public search
APIs into `state/link.csv`, with provenance and a measured precision verdict, so a
separate investigation agent can decide what to promote into
`submissions/<id>/`. It never fetches a candidate, never writes under
`submissions/`, and never authenticates anywhere (AGENTS.md §2.1, §2.7).

Public surface:

    from scanner import Candidate, CSV_COLUMNS, now_wib
"""

from __future__ import annotations

if __package__ in (None, ""):  # pragma: no cover - import guard for direct runs
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from scanner.model import CSV_COLUMNS, Candidate, now_wib
else:  # pragma: no cover - the normal package import
    from .model import CSV_COLUMNS, Candidate, now_wib

__all__ = ["CSV_COLUMNS", "Candidate", "now_wib"]
