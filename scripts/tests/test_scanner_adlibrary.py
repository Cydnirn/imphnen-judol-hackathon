#!/usr/bin/env python3
"""Unit tests for `scanner.sources.adlibrary` and its browse MCP client.

No test starts a browser. The browser is a fake that answers in the exact shapes
measured against browse 0.3.1 on 2026-12-06 — `tab: <id>\\n\\n<value>` from
`execute`, `structuredContent.tab` from `tabs new`, an ARRAY for `tabs close` —
so the parsing and the tab-ownership rules are pinned without the relay. The live
smoke test is a separate, deliberate command (plan Task 6 Step 5).
"""

from __future__ import annotations

import json
import pathlib
import sys
import unittest
import urllib.parse

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from scanner.model import Candidate  # noqa: E402
from scanner.sources import _browse_client  # noqa: E402
from scanner.sources import adlibrary  # noqa: E402
from scanner.sources.adlibrary import (  # noqa: E402
    AdLibraryError,
    AdLibrarySource,
    build_search_url,
    landing_url,
    parse_cards,
    scroll_until_stable,
)

#: One card in the exact shape the live extraction script produced on 2026-12-06
#: (77 cards on a scrolled `slot gacor` page). Kept verbatim minus the long tail
#: of the fbclid, because the shape is the contract: `id`, `text`, `link`,
#: `started`.
CARD = {
    "id": "2873302579530551",
    "text": ("Active Library ID: 2873302579530551 Started running on Sep 21, 2025 "
             "ZEUS SLOT Gacor Hari Ini | Situs Slot 4D Terpercaya"),
    "link": "https://l.facebook.com/l.php?u=https%3A%2F%2Fjudol-abc.xyz%2F&h=x",
    "started": "Sep 21, 2025",
}


class TestParseCards(unittest.TestCase):
    def test_parse_extracts_landing_host_from_facebook_wrapper(self):
        raw = json.dumps([{
            "id": "2873302579530551",
            "text": "Active Library ID: 2873302579530551 Started running on Sep 21, 2025",
            "link": "https://l.facebook.com/l.php?u=https%3A%2F%2Fjudol-abc.xyz%2F&h=x",
        }])
        rows = parse_cards(raw, "slot gacor", "2026-12-06T09:00:00+07:00")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].domain, "judol-abc.xyz")
        self.assertEqual(rows[0].ad_library_id, "2873302579530551")
        self.assertEqual(rows[0].source, "adlibrary")
        self.assertEqual(rows[0].source_query, "adlibrary:slot gacor")
        self.assertEqual(rows[0].first_seen, "2026-12-06T09:00:00+07:00")

    def test_parse_skips_cards_without_a_landing_link(self):
        raw = json.dumps([{"id": "1", "text": "Active Library ID: 1", "link": None}])
        self.assertEqual(parse_cards(raw, "slot", "x"), [])

    def test_parse_skips_a_wrapper_with_no_u_parameter(self):
        raw = json.dumps([{"id": "1", "text": "Library ID: 1",
                           "link": "https://l.facebook.com/l.php?h=abc"}])
        self.assertEqual(parse_cards(raw, "slot", "x"), [])

    def test_parse_keeps_a_direct_landing_link(self):
        raw = json.dumps([{"id": "9", "text": "Library ID: 9",
                           "link": "https://direct-operator.site/promo"}])
        rows = parse_cards(raw, "slot", "x")
        self.assertEqual([r.domain for r in rows], ["direct-operator.site"])

    def test_parse_dedupes_on_library_id(self):
        raw = json.dumps([CARD, dict(CARD)])
        self.assertEqual(len(parse_cards(raw, "slot", "x")), 1)

    def test_parse_collapses_two_ads_for_one_operator(self):
        second = {**CARD, "id": "2873302579530599"}
        self.assertEqual(len(parse_cards(json.dumps([CARD, second]), "slot", "x")), 1)

    def test_parse_tolerates_garbage(self):
        self.assertEqual(parse_cards("", "slot", "x"), [])
        self.assertEqual(parse_cards("not json", "slot", "x"), [])
        self.assertEqual(parse_cards("{}", "slot", "x"), [])

    def test_rows_default_to_needs_review_not_judol(self):
        # Measured reality: the Ad Library returns non-judol advertisers, so the
        # adapter must never hand the ledger a `judol` verdict on its own.
        rows = parse_cards(json.dumps([CARD]), "slot gacor", "x")
        for row in rows:
            self.assertIn(row.precision_verdict, ("", "needs_review"))

    def test_title_drops_the_library_id_and_start_line(self):
        rows = parse_cards(json.dumps([CARD]), "slot gacor", "x")
        self.assertNotIn("Library ID", rows[0].title)
        self.assertNotIn("Started running on", rows[0].title)
        self.assertIn("ZEUS SLOT", rows[0].title)

    def test_notes_carry_the_ad_start_date(self):
        rows = parse_cards(json.dumps([CARD]), "slot gacor", "x")
        self.assertIn("started_running=Sep 21, 2025", rows[0].notes)


class TestLandingUrl(unittest.TestCase):
    def test_unwraps_and_percent_decodes(self):
        self.assertEqual(
            landing_url("https://l.facebook.com/l.php?u=https%3A%2F%2Fa-b.xyz%2Fp%3Fq%3D1&h=x"),
            "https://a-b.xyz/p?q=1",
        )

    def test_passes_a_direct_url_through(self):
        self.assertEqual(landing_url("https://a-b.xyz/"), "https://a-b.xyz/")

    def test_empty_stays_empty(self):
        self.assertEqual(landing_url(""), "")


class TestBuildSearchUrl(unittest.TestCase):
    def test_url_is_the_measured_country_scoped_search(self):
        url = build_search_url("slot gacor")
        parsed = urllib.parse.urlsplit(url)
        query = urllib.parse.parse_qs(parsed.query)
        self.assertEqual(parsed.netloc, "www.facebook.com")
        self.assertEqual(parsed.path, "/ads/library/")
        self.assertEqual(query["country"], ["ID"])
        self.assertEqual(query["q"], ["slot gacor"])
        self.assertEqual(query["search_type"], ["keyword_unordered"])
        self.assertEqual(query["active_status"], ["active"])
        self.assertEqual(query["ad_type"], ["all"])
        self.assertEqual(query["media_type"], ["all"])

    def test_country_is_uppercased(self):
        self.assertIn("country=ID", build_search_url("togel", country="id"))


class TestScroll(unittest.TestCase):
    def test_scroll_stops_when_count_is_stable(self):
        counts = iter([10, 40, 40, 40])
        seen = []
        made = scroll_until_stable(lambda: seen.append(next(counts)) or seen[-1],
                                   max_rounds=10, stable_rounds=2)
        self.assertLessEqual(made, 10)
        self.assertEqual(seen[-1], 40)

    def test_scroll_respects_max_rounds(self):
        self.assertEqual(scroll_until_stable(lambda: 5, max_rounds=3, stable_rounds=5), 3)

    def test_scroll_terminates_on_the_real_growth_pattern(self):
        # Measured: 25, 50, 50, 79, 106, 106, 133, 133 — growth with gaps.
        pattern = iter([25, 50, 50, 79, 106, 106, 133, 133])
        made = scroll_until_stable(lambda: next(pattern), max_rounds=12, stable_rounds=2)
        self.assertEqual(made, 8)

    def test_scroll_treats_a_failing_eval_as_no_growth(self):
        def boom():
            raise RuntimeError("page navigated")
        # One growth round (best=0 -> first reading counts as growth) then two
        # failed rounds at the same count; stable_rounds=1 ends it on the second.
        self.assertEqual(scroll_until_stable(boom, max_rounds=3, stable_rounds=1), 2)


class FakeTabs:
    """Stand-in for `_browse_client.BrowseTabs`, answering the measured shapes."""

    def __init__(self, cards=None, *, connected=True, counts=None):
        self.cards = cards if cards is not None else [CARD]
        self.connected = connected
        self.counts = list(counts or [])
        self.opened: list[int] = []
        self.closed: list[int] = []
        self.evaluations: list[str] = []
        self._next = 500000001

    def status(self):
        return {
            "connected": self.connected,
            "extension": {"connected": self.connected,
                          "browserConnected": self.connected},
        }

    def open_tab(self):
        tab = self._next
        self._next += 1
        self.opened.append(tab)
        return tab

    def evaluate(self, tab, code):
        self.evaluations.append(code)
        if "library ID" in code.lower() or "Library ID" in code:
            return json.dumps(self.cards)
        if "window.scrollTo" in code:
            if self.counts:
                return str(self.counts.pop(0))
            return str(len(self.cards))
        return "1000"

    def list_tabs(self):
        return [{"tab": tab, "group": adlibrary.TAB_GROUP} for tab in self.opened]

    def close_all(self):
        closed = list(self.opened)
        self.closed.extend(closed)
        self.opened.clear()
        return closed


class TestAdLibrarySource(unittest.TestCase):
    def test_search_opens_one_tab_scrolls_and_parses(self):
        fake = FakeTabs(counts=[5, 10, 10])
        src = AdLibrarySource(tabs=fake, max_rounds=6, stable_rounds=2,
                              page_wait_ms=0, scroll_pause_ms=0)
        rows = src.search("slot gacor", seen_at="2026-12-06T09:00:00+07:00")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].domain, "judol-abc.xyz")
        self.assertEqual(len(fake.opened), 1)
        self.assertTrue(any("page.goto" in code for code in fake.evaluations))
        goto_code = next(code for code in fake.evaluations if "page.goto" in code)
        # The URL must be embedded as a valid JSON string literal, so a keyword
        # containing a quote or a backslash cannot break out of the JS. Decoding
        # the literal is the only check that actually exercises that.
        literal = goto_code.split("page.goto(", 1)[1].lstrip()
        url = json.loads(literal[:literal.index(",")])
        self.assertEqual(url, build_search_url("slot gacor"))
        self.assertIn("ads/library", url)
        self.assertIn("country=ID", url)

    def test_scroll_records_the_round_that_first_saw_no_growth(self):
        fake = FakeTabs(counts=[5, 5, 5])
        src = AdLibrarySource(tabs=fake, max_rounds=6, stable_rounds=2,
                              page_wait_ms=0, scroll_pause_ms=0)
        rows = src.search("slot", seen_at="x")
        # Round 1 grows to 5; rounds 2 and 3 show no growth, so the scroll ends
        # after the third reading. One round of scroll is the minimum any real
        # search performs, so a lower number would mean the page was never touched.
        self.assertIn("scroll_rounds=3", rows[0].notes)

    def test_search_reuses_one_tab_for_the_whole_keyword(self):
        fake = FakeTabs(counts=[5, 5])
        src = AdLibrarySource(tabs=fake, max_rounds=4, stable_rounds=2,
                              page_wait_ms=0, scroll_pause_ms=0)
        src.search("slot", seen_at="x")
        self.assertEqual(len(fake.opened), 1)

    def test_search_raises_when_the_relay_is_not_connected(self):
        fake = FakeTabs(connected=False)
        src = AdLibrarySource(tabs=fake)
        with self.assertRaises(AdLibraryError):
            src.search("slot")

    def test_close_only_closes_the_tabs_it_opened(self):
        fake = FakeTabs(counts=[5, 5])
        src = AdLibrarySource(tabs=fake, max_rounds=4, stable_rounds=2,
                              page_wait_ms=0, scroll_pause_ms=0)
        src.search("slot", seen_at="x")
        src.close()
        self.assertEqual(fake.closed, [500000001])

    def test_context_manager_closes_on_exception(self):
        fake = FakeTabs()
        with self.assertRaises(AdLibraryError):
            with AdLibrarySource(tabs=fake) as src:
                src._open()
                raise AdLibraryError("boom")
        self.assertEqual(fake.closed, [500000001])


class FakeSession:
    """A scripted MCP session: records requests, answers in the measured shapes."""

    def __init__(self, responses):
        self.responses = responses
        self.requests: list[tuple[str, dict]] = []
        self.started = False
        self.closed = False

    def start(self):
        self.started = True

    def call_tool(self, name, arguments):
        self.requests.append((name, arguments))
        key = name if name != "tabs" else f"tabs.{arguments.get('action')}"
        reply = self.responses.get(key, {"content": [{"type": "text", "text": "{}"}]})
        return reply


class TestBrowseClient(unittest.TestCase):
    def _tabs_client(self, session):
        client = _browse_client.BrowseTabs("h303-test")
        client.session = session
        client._started = True
        return client

    def _make_session(self):
        return FakeSession({
            "status": {"content": [{"type": "text", "text": json.dumps({
                "connected": True,
                "extension": {"connected": True, "browserConnected": True},
            })}]},
            "tabs.new": {"content": [{"type": "text", "text": json.dumps({"tab": 123})}],
                         "structuredContent": {"tab": 123}},
            "tabs.list": {"content": [{"type": "text", "text": json.dumps({
                "tabs": [{"tab": 123, "group": "h303-test"},
                         {"tab": 999, "group": "user-tab"}]})}]},
            "execute": {"content": [{"type": "text", "text": "tab: 123\n\n42"}]},
        })

    def test_open_tab_reads_structured_tab_id(self):
        session = self._make_session()
        self.assertEqual(self._tabs_client(session).open_tab(), 123)

    def test_evaluate_strips_the_tab_prelude(self):
        session = self._make_session()
        client = self._tabs_client(session)
        client.open_tab()
        self.assertEqual(client.evaluate(123, "return 42;"), "42")

    def test_close_all_sends_a_numeric_array_and_spares_foreign_tabs(self):
        session = self._make_session()
        client = self._tabs_client(session)
        client.open_tab()
        client.close_all()
        closes = [args for name, args in session.requests
                  if name == "tabs" and args.get("action") == "close"]
        self.assertEqual(closes, [{"action": "close", "tabs": [123]}])
        self.assertIsInstance(closes[0]["tabs"], list)

    def test_tabs_new_uses_the_action_new_not_open(self):
        session = self._make_session()
        client = self._tabs_client(session)
        client.open_tab()
        actions = [args.get("action") for name, args in session.requests if name == "tabs"]
        self.assertIn("new", actions)
        self.assertNotIn("open", actions)

    def test_open_tab_uses_the_scanner_group(self):
        session = self._make_session()
        self._tabs_client(session).open_tab()
        new_call = next(args for name, args in session.requests
                        if name == "tabs" and args.get("action") == "new")
        self.assertEqual(new_call["group"], "h303-test")

    def test_tool_value_handles_the_measured_execute_shape(self):
        result = {"content": [{"type": "text", "text": "tab: 1\n\n[{\"id\":\"1\"}]"}]}
        self.assertEqual(_browse_client.tool_value(result), "[{\"id\":\"1\"}]")

    def test_tool_value_prefers_structured_content(self):
        result = {"content": [{"type": "text", "text": "{}"}],
                  "structuredContent": {"tabs": []}}
        self.assertEqual(json.loads(_browse_client.tool_value(result)), {"tabs": []})

    def test_call_raises_browse_error_when_binary_is_missing(self):
        with self.assertRaises(_browse_client.BrowseError):
            _browse_client.call("status", {}, binary="/nonexistent/browse")

    def test_scanner_tab_group_is_distinct_from_probe_groups(self):
        self.assertEqual(adlibrary.TAB_GROUP, "h303-judol-scanner")


if __name__ == "__main__":
    unittest.main()
