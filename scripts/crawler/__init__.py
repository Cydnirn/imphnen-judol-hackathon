"""Passive OSINT pipeline.

Stage 1 (`seed_harvester.py`) turns messy hand-collected seed lists into one
normalized JSONL, one record per *registrable* domain (eTLD+1). Later stages
fill the remaining `schema.CSV_COLUMNS` from their own evidence capture.

Nothing in this package contacts a seed domain. The only outbound request any
module here may make is a Certificate Transparency lookup the operator asks for
explicitly on the command line, which is a passive public-log read.
"""

from __future__ import annotations

__all__ = ["schema", "seed_harvester"]
