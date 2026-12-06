#!/usr/bin/env python3
"""Thin MCP stdio client for the `browse` tool — one process per call, no state.

The Ad Library adapter is the only part of the scanner that needs a real browser:
the search page renders its result cards with JavaScript, so an HTTP GET returns
an empty shell. `browse mcp` speaks MCP over the same stdio JSON-RPC 2.0 lines
every agent client uses (one JSON object per line on stdout), and `browse` itself
starts its relay on demand, so this module needs no key, no login and no browser
of its own.

Why a subprocess per call instead of a long-lived server: a scan is a handful of
calls per keyword, a crashed page eval must not poison the rest of the run, and a
fresh handshake is the cheapest way to guarantee the client never holds a tab
hostage after an exception. `BrowseTabs` below is the one piece with a lifetime —
it closes exactly the tabs it opened, by numeric id, in `finally`.

Measured 2026-12-06 against browse 0.3.1: the tool result for `execute` arrives as
a `content[0].text` string shaped `"tab: <id>\n\n<value>"`, the new-tab id is in
`result.structuredContent.tab`, and `tabs` rejects the action `"open"` — the action
that creates a tab is `"new"`. Closing takes `tabs` as an ARRAY of numeric ids;
the string `"all"` is rejected.

Python 3 standard library only.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

PROTOCOL_VERSION = "2024-11-05"
CLIENT_INFO = {"name": "h303-judol-scanner", "version": "1.0"}
DEFAULT_TIMEOUT = 90.0
DEFAULT_BROWSE = "~/.local/bin/browse"


class BrowseError(RuntimeError):
    """The browse MCP server could not answer, or answered with a JSON-RPC error.

    Callers treat this as "the source is unavailable this run" and record the
    keyword as skipped — never as an empty result (urlscan's `SourceError`
    contract, applied to the browser source).
    """


def browse_binary() -> str | None:
    """Locate the browse binary: `$BROWSE_BIN`, `~/.local/bin/browse`, then `PATH`."""
    override = os.environ.get("BROWSE_BIN", "").strip()
    if override:
        return override if Path(override).expanduser().is_file() else None
    local = Path(DEFAULT_BROWSE).expanduser()
    if local.is_file():
        return str(local)
    return shutil.which("browse")


def _error_text(message: Any) -> str:
    """Fold a JSON-RPC `error` object into one line for an exception message."""
    if isinstance(message, dict):
        return f"{message.get('code', '?')}: {message.get('message', '')}"
    return str(message)


class McpSession:
    """A single `browse mcp` process, handshaken and driven line by line.

    Used as a context manager so the process is always reaped, including when an
    evaluation raises. Requests are matched to responses by their own id: the
    server may emit notifications or log lines between responses, and a client
    that just takes the next line would read the wrong one.
    """

    def __init__(self, *, binary: str | None = None, timeout: float = DEFAULT_TIMEOUT) -> None:
        resolved = binary or browse_binary()
        if not resolved:
            raise BrowseError(
                "browse not found (looked for $BROWSE_BIN, ~/.local/bin/browse and PATH)"
            )
        self.binary = resolved
        self.timeout = float(timeout)
        self._proc: subprocess.Popen[str] | None = None
        self._next_id = 1

    # -- lifecycle --------------------------------------------------------
    def __enter__(self) -> "McpSession":
        self.start()
        return self

    def __exit__(self, *exc_info: Any) -> bool:
        self.close()
        return False

    def start(self) -> None:
        """Spawn `browse mcp` and complete the MCP handshake."""
        try:
            self._proc = subprocess.Popen(
                [self.binary, "mcp"],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                bufsize=1,
            )
        except OSError as exc:  # pragma: no cover - depends on the host
            raise BrowseError(f"cannot start {self.binary!r}: {exc}") from exc
        self._request(
            "initialize",
            {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": CLIENT_INFO,
            },
        )
        self._notify("notifications/initialized")

    def close(self) -> None:
        """Close stdin, then terminate; never raise from cleanup."""
        proc = self._proc
        self._proc = None
        if proc is None:
            return
        try:
            if proc.stdin and not proc.stdin.closed:
                proc.stdin.close()
        except OSError:  # pragma: no cover - already gone
            pass
        try:
            proc.terminate()
            proc.wait(timeout=5)
        except (subprocess.TimeoutExpired, OSError):  # pragma: no cover - wedged child
            try:
                proc.kill()
            except OSError:
                pass
        for stream in (proc.stdout, proc.stderr):
            try:
                if stream and not stream.closed:
                    stream.close()
            except OSError:  # pragma: no cover
                pass

    # -- JSON-RPC ---------------------------------------------------------
    def _write(self, payload: dict[str, Any]) -> None:
        proc = self._proc
        if proc is None or proc.stdin is None:
            raise BrowseError("browse MCP session is not started")
        try:
            proc.stdin.write(json.dumps(payload) + "\n")
            proc.stdin.flush()
        except (BrokenPipeError, ValueError) as exc:
            raise BrowseError(f"browse MCP closed its stdin ({exc})") from exc

    def _notify(self, method: str) -> None:
        self._write({"jsonrpc": "2.0", "method": method})

    def _read_response(self, request_id: int) -> dict[str, Any]:
        """Read stdout until the response carrying `request_id` arrives."""
        proc = self._proc
        if proc is None or proc.stdout is None:
            raise BrowseError("browse MCP session is not started")
        deadline = time.monotonic() + self.timeout
        while True:
            if time.monotonic() > deadline:
                raise BrowseError(
                    f"browse MCP did not answer request {request_id} within {self.timeout:.0f}s"
                )
            line = proc.stdout.readline()
            if not line:
                raise BrowseError(
                    "browse MCP exited before answering "
                    f"request {request_id}; is the relay up? (`browse serve`)"
                )
            line = line.strip()
            if not line:
                continue
            try:
                message = json.loads(line)
            except json.JSONDecodeError:
                # Log noise on stdout is not a protocol error worth failing on.
                continue
            if not isinstance(message, dict):
                continue
            # Notifications and server-initiated requests carry no matching id.
            if message.get("id") != request_id:
                continue
            if "error" in message:
                raise BrowseError(
                    f"{message.get('method', 'request')} failed: {_error_text(message['error'])}"
                )
            result = message.get("result")
            return result if isinstance(result, dict) else {}

    def _request(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        request_id = self._next_id
        self._next_id += 1
        self._write(
            {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}
        )
        return self._read_response(request_id)

    def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """Invoke one MCP tool and return its raw `result` object."""
        return self._request("tools/call", {"name": name, "arguments": arguments})


def tool_value(result: dict[str, Any]) -> str:
    """Extract the tool's payload from a `tools/call` result.

    Measured shape for `execute`: `content[0].text` is
    `"tab: <id>\\n\\n<value>"`; for `status`/`tabs` it is the JSON document
    itself. `structuredContent` is preferred when the server sends it.
    """
    structured = result.get("structuredContent")
    if isinstance(structured, dict) and structured:
        return json.dumps(structured)
    content = result.get("content")
    if isinstance(content, list) and content:
        first = content[0]
        if isinstance(first, dict):
            text = first.get("text")
            if isinstance(text, str):
                # Drop the "tab: <id>" prelude a tab-scoped call prepends.
                if text.startswith("tab:"):
                    _, _, rest = text.partition("\n\n")
                    return rest
                return text
    if isinstance(result, (dict, list)):
        return json.dumps(result)
    return ""


def call(tool: str, arguments: dict[str, Any], *, timeout: float = DEFAULT_TIMEOUT,
         binary: str | None = None) -> dict[str, Any]:
    """Call one browse MCP tool in a throwaway session; return its raw result.

    This is the interface the plan names. Long-lived tab work (which must be
    closed afterwards) goes through `BrowseTabs`, not through repeated calls here,
    because a new process per call would forget which tabs it opened.
    """
    with McpSession(binary=binary, timeout=timeout) as session:
        return session.call_tool(tool, arguments)


class BrowseTabs:
    """Own a named tab group: open tabs in it, then close exactly those tabs.

    The user's own tabs are never touched: every tab this class creates carries
    `group`, and `close_all` closes only ids this instance opened (or, if listing
    fails, the ids it recorded itself). That is the scanner's promise that a run
    never steals the user's focus or closes their work.
    """

    def __init__(self, group: str, *, binary: str | None = None,
                 timeout: float = DEFAULT_TIMEOUT) -> None:
        self.group = str(group)
        self.binary = binary
        self.timeout = float(timeout)
        self.session = McpSession(binary=binary, timeout=timeout)
        self.tabs: list[int] = []
        self._started = False

    def __enter__(self) -> "BrowseTabs":
        self.session.start()
        self._started = True
        return self

    def __exit__(self, *exc_info: Any) -> bool:
        self.close_all()
        self.session.close()
        self._started = False
        return False

    def _call(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        return self.session.call_tool(tool, arguments)

    def status(self) -> dict[str, Any]:
        """`browse status` as a dict; raises `BrowseError` when not connected."""
        value = tool_value(self._call("status", {}))
        try:
            return json.loads(value)
        except json.JSONDecodeError as exc:  # pragma: no cover - server shape change
            raise BrowseError(f"browse status is not JSON: {exc}") from exc

    def open_tab(self) -> int:
        """Create a tab in this client's group and return its numeric id."""
        result = self._call("tabs", {"action": "new", "group": self.group})
        tab: Any = None
        structured = result.get("structuredContent")
        if isinstance(structured, dict):
            tab = structured.get("tab")
        if tab is None:
            try:
                tab = json.loads(tool_value(result)).get("tab")
            except (json.JSONDecodeError, AttributeError):
                tab = None
        if tab is None:
            raise BrowseError("tabs new returned no tab id")
        tab_id = int(tab)
        self.tabs.append(tab_id)
        return tab_id

    def list_tabs(self) -> list[dict[str, Any]]:
        """The full tab list, used to find stragglers that belong to `group`."""
        value = tool_value(self._call("tabs", {"action": "list"}))
        try:
            payload = json.loads(value)
        except json.JSONDecodeError:
            return []
        tabs = payload.get("tabs") if isinstance(payload, dict) else payload
        return [t for t in tabs if isinstance(t, dict)] if isinstance(tabs, list) else []

    def evaluate(self, tab: int, code: str) -> str:
        """Run `code` as an async function body in `tab` and return its value."""
        result = self._call("execute", {"code": code, "tab": int(tab)})
        return tool_value(result)

    def close_all(self) -> list[int]:
        """Close every tab this client opened; return the ids it closed.

        `tabs` lists group membership, so a tab that was opened here and somehow
        lost from `self.tabs` is still recovered. A tab in the user's own window
        is never in this group and is never closed.
        """
        targets = list(dict.fromkeys(self.tabs))
        try:
            for entry in self.list_tabs():
                if entry.get("group") != self.group:
                    continue
                tab_id = entry.get("tab")
                if isinstance(tab_id, int) and tab_id not in targets:
                    targets.append(tab_id)
        except (BrowseError, OSError):
            # Listing is best-effort: the recorded ids are still exact.
            pass
        closed: list[int] = []
        for tab_id in targets:
            try:
                self._call("tabs", {"action": "close", "tabs": [tab_id]})
                closed.append(tab_id)
            except BrowseError:  # pragma: no cover - tab already gone
                continue
            if tab_id in self.tabs:
                self.tabs.remove(tab_id)
        return closed
