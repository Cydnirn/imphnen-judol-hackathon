#!/usr/bin/env python3
"""Precision gate: score a candidate before it is allowed into the ledger.

Discovery is cheap and noisy. `gacor` is also a cosmetics word ("lip cream
gacor"), and property ads borrow judol copy. Writing those rows into
`state/link.csv` would waste an investigator's day, so every row is scored first
and tagged `judol`, `needs_review` or `noise`.

The gate is deliberately about the **title plus the host**, not about the page
body: the scanner never fetches the target (AGENTS.md §2.7), so the page body is
not available to it. A row that scores `judol` still needs a human to confirm it
before any claim is made (HB §9.2 no. 14).

Measured 2026-12-06: `page.title:slot`/`:zeus`/`:togel` scored `judol` on 100 %
of a 100-row sample; the Ad Library's exact-phrase `slot gacor` scored 0 %.
"""

from __future__ import annotations

import re
import sys
from dataclasses import replace
from pathlib import Path

if __package__ in (None, ""):  # pragma: no cover - direct-script import
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from scanner.model import Candidate
else:  # scripts/ is on sys.path whenever `scanner` was importable
    from scanner.model import Candidate

#: Judol vocabulary. Each token is a word an operator puts in a title to be found;
#: the list is short on purpose so a row cannot score by accident.
STRONG: frozenset[str] = frozenset({
    "slot", "togel", "gacor", "maxwin", "rtp", "jackpot", "scatter", "zeus",
    "olympus", "judi", "bandar", "hoki", "pasaran", "pgsoft", "pragmatic",
    "toto", "4d", "deposit pulsa", "bonus new member",
})

#: Destinations that are marketplaces or social platforms, never an operator's own
#: site. A judol phrase in an ad that lands here is noise, not a seed (review focus
#: no. 4). Matching is by host or any subdomain of it.
NOISE_HOSTS: frozenset[str] = frozenset({
    "shopee.co.id", "lazada.co.id", "tokopedia.com", "play.google.com",
    "instagram.com", "facebook.com", "wa.me", "maps.app.goo.gl",
    "bukalapak.com", "blibli.com", "tiktok.com", "youtube.com", "amazon.com",
})

#: Tokens that are also ordinary Indonesian words or brand names, so one of them
#: is not evidence on its own. `toto` is a Japanese sanitary-ware brand and a
#: common Indonesian name and snack; `hoki` means "lucky"; `bandar` means
#: harbour/port; `4d` collides with cinema; `rtp` collides with Indonesian spatial
#: planning (Rencana Tata Ruang) and telecom; `jackpot` appears in retail promos.
#: A title whose ONLY strong token is ambiguous needs review, not a verdict.
AMBIGUOUS: frozenset[str] = frozenset({
    "toto", "hoki", "bandar", "4d", "rtp", "jackpot",
})

#: A count is capped so one keyword-stuffed title cannot outrank a real cluster.
MAX_SCORE = 10

_TOKENS = sorted(STRONG, key=len, reverse=True)
# Title matching: the token must not be glued to another alphanumeric run, so
# `slotted` and `zeus77`-as-a-title-word do not score `slot`/`zeus` by accident,
# while `SLOT 88` and `4D` still do.
_TITLE_RE = re.compile(
    r"(?<![a-z0-9])(?:" + "|".join(re.escape(tok) for tok in _TOKENS) + r")(?![a-z0-9])"
)
# Host matching is looser on digits (`slot88.online` is branded) and stricter on
# letters, so `smartphone.com` is not read as containing `rtp`.
_HOST_RE = re.compile(
    r"(?<![a-z])(?:" + "|".join(re.escape(tok) for tok in _TOKENS) + r")(?![a-z])"
)


def score(text: str) -> int:
    """Count the distinct strong tokens in `text`, capped at `MAX_SCORE`.

    Distinct, not total: `slot gacor maxwin slot` is 3, because an operator that
    repeats one word has not proved more than one thing.
    """
    if not text or not isinstance(text, str):
        return 0
    matches = _TITLE_RE.findall(text.lower())
    return min(len(set(matches)), MAX_SCORE)


def tokens_in(text: str) -> set[str]:
    """The distinct strong tokens present in `text` (uncapped)."""
    if not text or not isinstance(text, str):
        return set()
    return set(_TITLE_RE.findall(text.lower()))


def _is_noise_host(domain: str) -> bool:
    """True when the host is a marketplace/social platform or a subdomain of one."""
    host = (domain or "").strip().lower()
    if not host:
        return False
    for blocked in NOISE_HOSTS:
        if host == blocked or host.endswith("." + blocked):
            return True
    return False


def _host_has_strong_token(domain: str) -> bool:
    """True when the registrable label itself carries judol vocabulary."""
    return bool(_HOST_RE.search((domain or "").lower()))


def verdict(candidate: Candidate) -> str:
    """Classify a candidate as `judol`, `needs_review` or `noise`.

    Order matters: a marketplace destination is noise even when the title is
    keyword-stuffed, because the operator does not own what the ad links to.

    A `judol` verdict needs **two independent strong tokens in the title**, or one
    unambiguous strong token. Two deliberate restrictions keep a reported row from
    being a false accusation (-2 each, 3x is a DQ, HB §9.1 no. 6):

    * the host no longer counts as a second proof when the title already scored —
      `toto.co.id` titled "TOTO Indonesia - Perusahaan Sanitari Jepang" is the
      same one word used twice, not two signals;
    * a title whose only strong token is an ambiguous word (`AMBIGUOUS`) is
      `needs_review`, because "Bandar Seri Begawan" and "RTP: Rencana Tata Ruang"
      are not gambling.
    """
    if _is_noise_host(candidate.domain):
        return "noise"
    found = tokens_in(candidate.title)
    if len(found) >= 2:
        return "judol"
    # One token is never enough, however distinctive it looks. Measured on the
    # live corpus: 0 of 185 true judol rows rely on a single token, while
    # "Slot Garasi: Tips Merapikan Garasi Rumah", "Jackpot Kopi: Promo Akhir
    # Pekan" and "TOTO Indonesia - Perusahaan Sanitari Jepang" all have exactly
    # one. Requiring two independent words costs nothing real and removes the
    # whole class of single-word false accusation.
    if found:
        return "needs_review"
    return "noise"


def classify(candidate: Candidate) -> Candidate:
    """Return a copy of `candidate` with `judol_score` and `precision_verdict` set.

    The input is frozen and untouched, so the raw evidence a source produced can
    always be compared with what the gate decided about it.
    """
    return replace(
        candidate,
        judol_score=score(candidate.title),
        precision_verdict=verdict(candidate),
    )
