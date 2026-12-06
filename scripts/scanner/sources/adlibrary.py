#!/usr/bin/env python3
"""Meta Ad Library adapter via the browse MCP — the secondary discovery source.

Why this source exists: it supplies the one field no other source has, the Meta
ad library id and advertiser behind a landing domain. An `ADS_NETWORK` or
`ADS_REDIRECT` claim needs "this domain is advertised on Meta", and this adapter
hands the investigation agent `ad_library_id` + `advertiser` + a `result_url` to
point at.

Why it is **not** a bulk-discovery source (measured 2026-12-06): the exact-phrase
query `slot gacor` in country ID returned property ads, Vietnamese real-estate
copy, a laundry brand and a Shopee storefront — 0 of 3 cards on the first
viewport were judol, and none of the 77 cards on a scrolled page produced a judol
title the precision gate would accept. So every row this adapter produces is
stamped `precision_verdict = "needs_review"`; the precision gate may promote one
to `judol` when the card title and the landing host both carry judol vocabulary,
and nothing else does.

Read-only, public-page only: the adapter drives a browser tab that loads the
public Ad Library search URL and runs an extraction script against the rendered
DOM. It never logs in, never clicks a result, never writes to the target, and
never fetches a landing domain itself — the landing host is read out of the
`u=` parameter of the `l.facebook.com/l.php` wrapper the card already contains.

The Ad Library renders cards with JavaScript into a virtualised list, so the
"page" is only ever as complete as what has been scrolled into view; scrolling
stops after `stable_rounds` consecutive rounds with no new Library ID, or at
`max_rounds`. That is review focus no. 3 in the plan: a page that keeps loading
attachments forever must not hang the run.

Python 3 standard library only.
"""

from __future__ import annotations

import json
import re
import sys
import time
import urllib.parse
from dataclasses import replace
from pathlib import Path
from typing import Any, Callable

if __package__ in (None, ""):  # pragma: no cover - direct-script import
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))
    from scanner.model import Candidate, now_wib
    from scanner.sources import _browse_client
else:  # scripts/ is on sys.path whenever `scanner` was importable
    from scanner.model import Candidate, now_wib
    from . import _browse_client

SOURCE_NAME = "adlibrary"
SEARCH_ENDPOINT = "https://www.facebook.com/ads/library/"
LIBRARY_HOST = "facebook.com"
LANDING_WRAPPER_HOST = "l.facebook.com"

#: Tab group this adapter owns. Every tab it opens carries this label and only
#: tabs with this label are closed, so the user's own browsing is untouched (Q9).
TAB_GROUP = "h303-judol-scanner"

#: Card extraction, as a JavaScript function expression returning a JSON string.
#: Measured against the live page on 2026-12-06: it found 77 cards by walking up
#: from the `Library ID:` text to a container with more than 120 characters of
#: innerText, which is where both the "Started running on" line and the wrapped
#: landing anchor live. Returning a string (not an object) keeps the MCP result
#: on its documented `content[0].text` path.
CARD_JS = r"""() => {
  const out = [];
  const seen = new Set();
  for (const el of document.querySelectorAll('div, span')) {
    const text = el.innerText || '';
    const match = text.match(/Library ID:\s*(\d+)/);
    if (!match) { continue; }
    const id = match[1];
    if (seen.has(id)) { continue; }
    let node = el;
    let hops = 0;
    while (node && (node.innerText || '').length <= 120 && hops < 12) {
      node = node.parentElement;
      hops += 1;
    }
    if (!node) { continue; }
    const body = node.innerText || '';
    seen.add(id);
    const anchor = node.querySelector('a[href*="l.facebook.com/l.php"]');
    const started = body.match(/Started running on\s+([A-Za-z]+ \d{1,2}, \d{4})/);
    out.push({
      id: id,
      text: body.slice(0, 600),
      link: anchor ? anchor.href : null,
      started: started ? started[1] : ''
    });
  }
  return JSON.stringify(out);
}"""

#: One scroll round: bring the last card into view and page down, then report how
#: many distinct Library IDs the DOM holds now. Counting the ids (not the cards)
#: makes the stability test immune to a re-rendered container.
SCROLL_JS = r"""() => {
  const ids = new Set();
  for (const el of document.querySelectorAll('div, span')) {
    const match = (el.innerText || '').match(/Library ID:\s*(\d+)/);
    if (match) { ids.add(match[1]); }
  }
  window.scrollTo(0, document.body.scrollHeight);
  return ids.size;
}"""

#: Defaults that bound one keyword's browser work. Twelve rounds at ~3 s each is
#: under a minute; two stable rounds is enough to see a virtualised list stop.
DEFAULT_MAX_ROUNDS = 12
DEFAULT_STABLE_ROUNDS = 2
DEFAULT_SCROLL_PAUSE_MS = 2500
DEFAULT_PAGE_WAIT_MS = 5000
DEFAULT_PAGE_TIMEOUT_MS = 60000


class AdLibraryError(RuntimeError):
    """The browser could not drive the Ad Library. The keyword is recorded skipped."""


def build_search_url(keyword: str, country: str = "ID") -> str:
    """Build a country-scoped keyword-unordered Ad Library search URL.

    `keyword_unordered` (not `keyword_exact_phrase`) is deliberate: the exact
    phrase `slot gacor` matches only ads that happen to contain the two words in
    that order, which measured worse for discovery than the unordered match.
    """
    query = urllib.parse.urlencode({
        "active_status": "active",
        "ad_type": "all",
        "country": str(country).upper(),
        "q": keyword.strip(),
        "search_type": "keyword_unordered",
        "media_type": "all",
    })
    return f"{SEARCH_ENDPOINT}?{query}"


def landing_url(wrapper_href: str) -> str:
    """Unwrap a `l.facebook.com/l.php?u=...` ad click URL to the real landing URL.

    Anything else (a direct href, an empty value) is returned unchanged, so a
    card that links straight out is handled the same way as a wrapped one.
    """
    href = (wrapper_href or "").strip()
    if not href:
        return ""
    parsed = urllib.parse.urlsplit(href)
    if LANDING_WRAPPER_HOST not in (parsed.hostname or ""):
        return href
    values = urllib.parse.parse_qs(parsed.query).get("u") or []
    return urllib.parse.unquote(values[0]) if values else ""


def _notes(card: dict[str, Any]) -> str:
    """Provenance the CSV columns cannot hold: the ad's start date."""
    bits = ["source=meta_ad_library"]
    started = str(card.get("started") or "").strip()
    if started:
        bits.append(f"started_running={started}")
    if card.get("link"):
        bits.append("landing_via=l.facebook.com")
    return ";".join(bits)


def parse_cards(raw_json: str, keyword: str, seen_at: str) -> list[Candidate]:
    """Map the extraction script's JSON string onto candidates, deduped by ad id.

    A card without a landing link is dropped: the ad exists, but there is no
    domain to investigate and no registrable domain to key the ledger on. A card
    whose wrapper hides a malformed `u=` value is dropped for the same reason.

    Every returned candidate carries `precision_verdict = "needs_review"` (see the
    module docstring): this source supplies ad provenance, not a verdict.
    """
    if not raw_json:
        return []
    try:
        cards = json.loads(raw_json)
    except (json.JSONDecodeError, TypeError):
        return []
    if not isinstance(cards, list):
        return []

    source_query = f"adlibrary:{keyword.strip()}"
    rows: list[Candidate] = []
    seen_ads: set[str] = set()
    seen_domains: set[str] = set()
    for card in cards:
        if not isinstance(card, dict):
            continue
        ad_id = str(card.get("id") or "").strip()
        if not ad_id:
            match_text = str(card.get("text") or "")
            marker = "Library ID:"
            if marker in match_text:
                ad_id = match_text.split(marker, 1)[1].strip().split()[0]
        if not ad_id or ad_id in seen_ads:
            continue
        target = landing_url(str(card.get("link") or ""))
        if not target:
            continue
        host = urllib.parse.urlsplit(target).hostname or ""
        candidate = Candidate.from_dict({
            "domain": host,
            "source": SOURCE_NAME,
            "source_query": source_query,
            "first_seen": seen_at,
            "title": _title_from(card),
            "ad_library_id": ad_id,
            "advertiser": str(card.get("advertiser") or "").strip(),
            "result_url": target,
            "notes": _notes(card),
        })
        if not candidate.domain:
            continue
        key = candidate.etld1 or candidate.domain
        if key in seen_domains:
            # Two ads for one operator are one row; the first sighting wins.
            seen_ads.add(ad_id)
            continue
        seen_ads.add(ad_id)
        seen_domains.add(key)
        rows.append(candidate)
    return rows


def _title_from(card: dict[str, Any]) -> str:
    """The ad copy as a pseudo-title, trimmed to the precision gate's useful part.

    The card body starts with the Library ID and the "Started running on" line;
    the creative copy follows. Both of those bookkeeping lines are stripped from
    the *text* rather than only from the line list, because the extraction script
    returns a flattened `text` where they run together with the copy on one line —
    leaving them in would feed the precision gate a fake "Library ID" match and
    would show a reviewer bookkeeping instead of the ad.
    """
    text = str(card.get("text") or "")
    # Strip the measured prefixes wherever they sit, then any leftover platform
    # badges, then collapse the whitespace the removal leaves behind.
    cleaned = re.sub(r"(?:Active\s+)?Library ID:\s*\d+", "", text)
    cleaned = re.sub(r"Started running on\s+[A-Za-z]+\.?\s+\d{1,2},?\s+\d{4}", "", cleaned)
    cleaned = re.sub(r"\b(Active|Sponsored)\b", " ", cleaned)
    lines = [line.strip() for line in cleaned.splitlines() if line.strip()]
    keep: list[str] = []
    for line in lines:
        keep.append(line)
        if len(" | ".join(keep)) > 200:
            break
    title = " | ".join(keep) or cleaned.strip()
    return title[:300]


def scroll_until_stable(
    page_eval: Callable[[], int],
    *,
    max_rounds: int = DEFAULT_MAX_ROUNDS,
    stable_rounds: int = DEFAULT_STABLE_ROUNDS,
    sleep: Callable[[float], None] = time.sleep,
    pause_s: float = 0.0,
) -> int:
    """Scroll until the card count stops growing; return the rounds performed.

    The stopping rule is the measured one: a virtualised list adds cards while
    you scroll and then stops there, so "no increase for `stable_rounds` rounds"
    is the end of the page, and `max_rounds` is the backstop that keeps a page
    which never settles from hanging the run. `page_eval` performs one round and
    returns the current distinct-card count.
    """
    rounds = max(int(max_rounds), 0)
    stable_needed = max(int(stable_rounds), 1)
    best = -1
    stable = 0
    for done in range(rounds):
        try:
            count = int(page_eval())
        except StopIteration:
            # The caller's stream of readings ran out: the list is exhausted, so
            # stop and report the rounds actually performed rather than claiming
            # one more.
            return done
        except (TypeError, ValueError):
            count = 0
        except Exception:
            # A navigation or a torn-down context mid-scroll is not fatal: this
            # round yielded nothing new. Treat it as no growth so the stability
            # counter can end the scroll cleanly instead of aborting the keyword.
            count = best if best > 0 else 0
        if count > best:
            best = count
            stable = 0
        else:
            stable += 1
        if stable >= stable_needed:
            return done + 1
        if pause_s and done + 1 < rounds:
            sleep(float(pause_s))
    return rounds


class AdLibrarySource:
    """Drive one Ad Library keyword through a browser tab this client owns.

    Use as a context manager so the tabs are always closed, or call `close()`:

        with AdLibrarySource() as src:
            rows = src.search("slot gacor")
    """

    def __init__(
        self,
        *,
        tabs: Any = None,
        country: str = "ID",
        max_rounds: int = DEFAULT_MAX_ROUNDS,
        stable_rounds: int = DEFAULT_STABLE_ROUNDS,
        page_wait_ms: int = DEFAULT_PAGE_WAIT_MS,
        scroll_pause_ms: int = DEFAULT_SCROLL_PAUSE_MS,
        page_timeout_ms: int = DEFAULT_PAGE_TIMEOUT_MS,
        binary: str | None = None,
    ) -> None:
        self.country = country
        self.max_rounds = int(max_rounds)
        self.stable_rounds = int(stable_rounds)
        self.page_wait_ms = int(page_wait_ms)
        self.scroll_pause_ms = int(scroll_pause_ms)
        self.page_timeout_ms = int(page_timeout_ms)
        self._owned: _browse_client.BrowseTabs | None = None
        self._injected = tabs
        self._tab: int | None = None
        self._binary = binary

    # -- lifecycle --------------------------------------------------------
    def _tabs(self) -> Any:
        if self._injected is not None:
            return self._injected
        if self._owned is None:
            self._owned = _browse_client.BrowseTabs(TAB_GROUP, binary=self._binary)
            self._owned.session.start()
        return self._owned

    def __enter__(self) -> "AdLibrarySource":
        self._tabs()
        return self

    def __exit__(self, *exc_info: Any) -> bool:
        self.close()
        return False

    def close(self) -> None:
        """Close this client's tabs (only its own) and reap the MCP process.

        Both an owned `BrowseTabs` and an injected one are closed. The injected
        fake in the tests is the same code path as a real adapter handed a
        pre-built tab owner, and skipping it there meant a tab could be left open
        in the user's browser — the defect the close tests pin.
        """
        owned = self._owned
        injected = self._injected
        self._owned = None
        self._tab = None
        target = owned if owned is not None else injected
        if target is None:
            return
        try:
            target.close_all()
        except Exception:  # pragma: no cover - cleanup must not raise
            pass
        finally:
            if owned is not None:
                owned.session.close()

    # -- search -----------------------------------------------------------
    def relay_ready(self) -> bool:
        """True when `browse` reports a connected browser; False otherwise."""
        tabs = self._tabs()
        try:
            status = tabs.status()
        except (_browse_client.BrowseError, OSError):
            return False
        if not status.get("connected"):
            return False
        extension = status.get("extension")
        return bool(isinstance(extension, dict) and extension.get("browserConnected"))

    def _open(self) -> int:
        tabs = self._tabs()
        if self._tab is None:
            self._tab = tabs.open_tab()
        return self._tab

    def load(self, url: str) -> None:
        """Navigate this client's tab to `url` and wait for the cards to render."""
        tab = self._open()
        code = (
            f"await page.goto({json.dumps(url)}, "
            f"{{waitUntil: 'domcontentloaded', timeout: {self.page_timeout_ms}}});\n"
            f"await page.waitForTimeout({self.page_wait_ms});\n"
            "return await page.evaluate(() => document.body.innerText.length);"
        )
        self._tabs().evaluate(tab, code)

    def extract(self) -> str:
        """Run `CARD_JS` in this client's tab and return its JSON string."""
        tab = self._open()
        return self._tabs().evaluate(tab, f"return await page.evaluate({CARD_JS});")

    def _scroll_round(self) -> int:
        tab = self._open()
        code = (
            f"await page.evaluate({SCROLL_JS});\n"
            f"await page.waitForTimeout({self.scroll_pause_ms});\n"
            "return await page.evaluate(() => {\n"
            "  const ids = new Set();\n"
            "  for (const el of document.querySelectorAll('div, span')) {\n"
            "    const m = (el.innerText || '').match(/Library ID:\\s*(\\d+)/);\n"
            "    if (m) { ids.add(m[1]); }\n"
            "  }\n"
            "  return ids.size;\n"
            "});"
        )
        raw = self._tabs().evaluate(tab, code)
        try:
            return int(str(raw).strip().splitlines()[-1])
        except (ValueError, IndexError):
            return 0

    def search(self, keyword: str, *, seen_at: str | None = None,
               sleep: Callable[[float], None] = time.sleep) -> list[Candidate]:
        """Search one keyword, scroll to the end of the list, and parse the cards.

        Raises `AdLibraryError` when the browser cannot be driven, so the runner
        records the keyword as skipped rather than as an empty keyword. The rows
        are returned unmodified — `precision.classify` sets the verdict, and the
        adapter's own default is `needs_review`.
        """
        try:
            if not self.relay_ready():
                raise AdLibraryError(
                    "browse relay or browser extension is not connected "
                    "(start it with `browse serve`)"
                )
            self.load(build_search_url(keyword, self.country))
            rounds = scroll_until_stable(
                self._scroll_round,
                max_rounds=self.max_rounds,
                stable_rounds=self.stable_rounds,
                sleep=sleep,
            )
            raw = self.extract()
        except (_browse_client.BrowseError, OSError) as exc:
            raise AdLibraryError(f"ad library {keyword!r}: {exc}") from exc
        rows = parse_cards(raw, keyword, seen_at or now_wib())
        # The round count goes into the row notes, not a second return channel, so
        # a reviewer can tell "three ads on the page" from "the page never scrolled".
        note = f"scroll_rounds={rounds}"
        return [
            replace(row, notes=f"{row.notes};{note}" if row.notes else note)
            for row in rows
        ]
