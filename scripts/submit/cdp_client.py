#!/usr/bin/env python3
"""Pure-stdlib Chrome DevTools Protocol client (RFC 6455 WebSocket + CDP RPC).

Why hand-rolled: the submission runner must have **zero** third-party
dependencies (no playwright, no websockets, no requests), so the whole transport
is `socket` + `hashlib` + `base64` + `struct`.

Three layers:

  WebSocketClient  a client-side RFC 6455 connection (masked frames, continuation
                   reassembly, automatic PONG, graceful CLOSE)
  CdpClient        JSON-RPC over that socket: `call("Page.navigate", {...})`,
                   buffering async events that arrive while an RPC is in flight
  BrowserLauncher  resolves a browser binary, opens an ephemeral debugging port,
                   spawns a *headed* window against a profile directory that lives
                   outside the repository (Gate G6), and attaches instead of
                   spawning when a port is already answering

Nothing in this module decides anything about a submission: it only moves bytes.
The gated policy (never type credentials, never solve Turnstile, never click
Submit) lives in `portal.py`.
"""

from __future__ import annotations

import base64
import errno
import hashlib
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections import deque
from pathlib import Path
from typing import Any, Iterable, NamedTuple

__all__ = [
    "CdpClient",
    "CdpError",
    "BrowserLauncher",
    "Frame",
    "IncompleteFrame",
    "WebSocketClient",
    "WebSocketClosed",
    "WebSocketError",
    "build_frame",
    "decode_frames",
    "default_profile_dir",
    "discover_page_ws_url",
    "parse_frame",
    "repo_root",
]

WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"

OP_CONT = 0x0
OP_TEXT = 0x1
OP_BINARY = 0x2
OP_CLOSE = 0x8
OP_PING = 0x9
OP_PONG = 0xA

DEFAULT_PROFILE_DIR = "~/.cache/hackathon303/browser-profile"
WINDOW_SIZE = "1440,1080"


# --------------------------------------------------------------------------- #
# errors
# --------------------------------------------------------------------------- #


class WebSocketError(RuntimeError):
    """Handshake or transport-level failure."""


class WebSocketClosed(WebSocketError):
    """The peer sent (or we sent) a CLOSE frame."""


class IncompleteFrame(WebSocketError):
    """Not enough bytes yet to parse a complete frame."""


class CdpError(RuntimeError):
    """The browser answered an RPC with a CDP `error` object."""

    def __init__(
        self,
        message: str,
        *,
        code: int = 0,
        data: str = "",
        method: str = "",
    ) -> None:
        super().__init__(message)
        self.code = code
        self.data = data
        self.method = method

    def __str__(self) -> str:  # keep the browser's own wording visible
        base = super().__str__()
        bits = [f"method={self.method}"] if self.method else []
        if self.code:
            bits.append(f"code={self.code}")
        if self.data:
            bits.append(f"data={self.data}")
        return f"{base} ({', '.join(bits)})" if bits else base


# --------------------------------------------------------------------------- #
# RFC 6455 framing
# --------------------------------------------------------------------------- #


class Frame(NamedTuple):
    fin: bool
    opcode: int
    payload: bytes
    consumed: int

    @property
    def is_control(self) -> bool:
        return self.opcode >= 0x8


def build_frame(
    opcode: int,
    payload: bytes = b"",
    *,
    mask: bool = True,
    fin: bool = True,
) -> bytes:
    """Encode one RFC 6455 frame. Clients MUST mask, servers MUST NOT."""
    if isinstance(payload, str):
        payload = payload.encode("utf-8")
    length = len(payload)
    header = bytearray()
    header.append((0x80 if fin else 0x00) | (opcode & 0x0F))
    mask_bit = 0x80 if mask else 0x00
    if length < 126:
        header.append(mask_bit | length)
    elif length < 65536:
        header.append(mask_bit | 126)
        header += struct.pack("!H", length)
    else:
        header.append(mask_bit | 127)
        header += struct.pack("!Q", length)

    if not mask:
        return bytes(header) + payload

    key = os.urandom(4)
    masked = bytes(b ^ key[i % 4] for i, b in enumerate(payload))
    return bytes(header) + key + masked


def parse_frame(data: bytes) -> Frame:
    """Parse the first frame in `data`.

    Raises IncompleteFrame when more bytes are needed, so a socket reader can
    simply keep appending and retry.
    """
    if len(data) < 2:
        raise IncompleteFrame("need at least 2 header bytes")

    b0, b1 = data[0], data[1]
    fin = bool(b0 & 0x80)
    if b0 & 0x70:
        raise WebSocketError(f"reserved bits set (rsv=0x{b0 & 0x70:02x})")
    opcode = b0 & 0x0F
    masked = bool(b1 & 0x80)
    length = b1 & 0x7F
    offset = 2

    if length == 126:
        if len(data) < 4:
            raise IncompleteFrame("need 2 extended-length bytes")
        (length,) = struct.unpack("!H", data[2:4])
        offset = 4
    elif length == 127:
        if len(data) < 10:
            raise IncompleteFrame("need 8 extended-length bytes")
        (length,) = struct.unpack("!Q", data[2:10])
        offset = 10

    key = b""
    if masked:
        if len(data) < offset + 4:
            raise IncompleteFrame("need 4 mask bytes")
        key = data[offset : offset + 4]
        offset += 4

    if len(data) < offset + length:
        raise IncompleteFrame(f"need {length} payload bytes, have {len(data) - offset}")

    payload = data[offset : offset + length]
    if masked:
        payload = bytes(b ^ key[i % 4] for i, b in enumerate(payload))

    return Frame(fin=fin, opcode=opcode, payload=payload, consumed=offset + length)


def decode_frames(data: bytes) -> tuple[list[Frame], bytes]:
    """Parse every complete frame in `data`, returning the trailing remainder."""
    frames: list[Frame] = []
    while data:
        try:
            frame = parse_frame(data)
        except IncompleteFrame:
            break
        frames.append(frame)
        data = data[frame.consumed :]
    return frames, data


def _expected_accept(key: str) -> str:
    digest = hashlib.sha1((key + WS_GUID).encode("ascii")).digest()
    return base64.b64encode(digest).decode("ascii")


# --------------------------------------------------------------------------- #
# WebSocket client
# --------------------------------------------------------------------------- #


class WebSocketClient:
    """Minimal client-side RFC 6455 connection.

    Text payloads are returned as `str`, binary as `bytes`. PING is answered with
    PONG transparently; CLOSE ends the connection with WebSocketClosed.
    """

    def __init__(self, url: str | None = None, timeout: float = 15.0) -> None:
        self.url = url or ""
        self.timeout = timeout
        self._sock: socket.socket | None = None
        self._buf = b""
        self._closed = False
        self._pending: deque[Frame] = deque()

    # -- connection -------------------------------------------------------- #

    def connect(self, url: str | None = None, timeout: float | None = None) -> "WebSocketClient":
        if url:
            self.url = url
        if timeout is not None:
            self.timeout = timeout
        host, port, path = _split_ws_url(self.url)

        sock = socket.create_connection((host, port), timeout=self.timeout)
        try:
            self._handshake(sock, host, port, path)
        except Exception:
            sock.close()
            raise
        self._sock = sock
        self._closed = False
        return self

    def _handshake(self, sock: socket.socket, host: str, port: int, path: str) -> None:
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        host_header = host if port in (80, 443) else f"{host}:{port}"
        request = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host_header}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n"
            "Pragma: no-cache\r\n"
            "Cache-Control: no-cache\r\n"
            "\r\n"
        )
        sock.sendall(request.encode("ascii"))

        raw = b""
        deadline = time.monotonic() + self.timeout
        while b"\r\n\r\n" not in raw:
            if time.monotonic() > deadline:
                raise WebSocketError("handshake timed out waiting for response headers")
            chunk = sock.recv(4096)
            if not chunk:
                raise WebSocketError("connection closed during websocket handshake")
            raw += chunk

        head, _, rest = raw.partition(b"\r\n\r\n")
        lines = head.decode("iso-8859-1").split("\r\n")
        status = lines[0] if lines else ""
        if "101" not in status.split(" ")[1:2]:
            raise WebSocketError(f"expected 101 Switching Protocols, got: {status!r}")

        headers: dict[str, str] = {}
        for line in lines[1:]:
            name, _, value = line.partition(":")
            headers[name.strip().lower()] = value.strip()

        accept = headers.get("sec-websocket-accept", "")
        if accept != _expected_accept(key):
            raise WebSocketError(
                "Sec-WebSocket-Accept mismatch: the peer did not prove it read our key"
            )

        self._buf = rest

    # -- sending ----------------------------------------------------------- #

    def send_frame(self, opcode: int, payload: bytes | str = b"", *, fin: bool = True) -> None:
        if isinstance(payload, str):
            payload = payload.encode("utf-8")
        self._write(build_frame(opcode, payload, mask=True, fin=fin))

    def send_text(self, text: str) -> None:
        self.send_frame(OP_TEXT, text)

    def send_binary(self, data: bytes) -> None:
        self.send_frame(OP_BINARY, data)

    def send_json(self, obj: Any) -> None:
        self.send_text(json.dumps(obj, separators=(",", ":")))

    def _write(self, data: bytes) -> None:
        if self._closed or self._sock is None:
            raise WebSocketClosed("cannot write on a closed websocket")
        try:
            self._sock.sendall(data)
        except OSError as exc:
            raise WebSocketClosed(f"write failed: {exc}") from exc

    # -- receiving --------------------------------------------------------- #

    def _read_frame(self, timeout: float | None = None) -> Frame:
        if self._pending:
            return self._pending.popleft()
        if self._sock is None:
            raise WebSocketClosed("websocket is not connected")

        if timeout is not None:
            self._sock.settimeout(timeout)

        try:
            while True:
                try:
                    frame = parse_frame(self._buf)
                except IncompleteFrame:
                    chunk = self._sock.recv(65536)
                    if not chunk:
                        self._closed = True
                        raise WebSocketClosed("peer closed the TCP connection")
                    self._buf += chunk
                    continue
                self._buf = self._buf[frame.consumed :]
                return frame
        except socket.timeout as exc:
            raise TimeoutError("timed out waiting for a websocket frame") from exc
        finally:
            if timeout is not None and self._sock is not None:
                self._sock.settimeout(self.timeout)

    def recv_message(self, timeout: float | None = None) -> str | bytes:
        """Return one reassembled data message. Control frames are handled here."""
        chunks: list[bytes] = []
        opcode: int | None = None

        while True:
            frame = self._read_frame(timeout)

            if frame.opcode == OP_PING:
                try:
                    self.send_frame(OP_PONG, frame.payload)
                except WebSocketClosed:
                    pass
                continue
            if frame.opcode == OP_PONG:
                continue
            if frame.opcode == OP_CLOSE:
                # Answer the close handshake once, then release the socket so no
                # descriptor outlives the connection.
                code = _close_code(frame.payload)
                try:
                    self.send_frame(OP_CLOSE, struct.pack("!H", 1000))
                except (WebSocketClosed, OSError):
                    pass
                self._release_socket()
                raise WebSocketClosed(f"peer sent CLOSE (code={code})")
            if frame.opcode == OP_CONT:
                if opcode is None:
                    raise WebSocketError("continuation frame with no message started")
                chunks.append(frame.payload)
            elif frame.opcode in (OP_TEXT, OP_BINARY):
                if chunks:
                    raise WebSocketError("new data frame before continuation finished")
                opcode = frame.opcode
                chunks = [frame.payload]
            else:
                raise WebSocketError(f"unknown opcode 0x{frame.opcode:x}")

            if frame.fin:
                if opcode is None:
                    raise WebSocketError("incomplete fragmented message")
                payload = b"".join(chunks)
                return payload.decode("utf-8") if opcode == OP_TEXT else payload

    def recv_json(self, timeout: float | None = None) -> Any:
        message = self.recv_message(timeout)
        if isinstance(message, bytes):
            message = message.decode("utf-8")
        return json.loads(message)

    # -- teardown ---------------------------------------------------------- #

    @property
    def closed(self) -> bool:
        return self._closed or self._sock is None

    def close(self, code: int = 1000, reason: str = "") -> None:
        if self._sock is not None:
            try:
                self.send_frame(OP_CLOSE, struct.pack("!H", code) + reason.encode("utf-8"))
            except (WebSocketClosed, OSError):
                pass
        self._release_socket()
        self._closed = True

    def _release_socket(self) -> None:
        sock, self._sock = self._sock, None
        self._buf = b""
        self._closed = True
        if sock is None:
            return
        try:
            sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            sock.close()
        except OSError:
            pass

    def __enter__(self) -> "WebSocketClient":
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()


def _close_code(payload: bytes) -> int:
    return struct.unpack("!H", payload[:2])[0] if len(payload) >= 2 else 1005


def _split_ws_url(url: str) -> tuple[str, int, str]:
    if not url.startswith(("ws://", "wss://")):
        raise WebSocketError(f"not a websocket URL: {url!r}")
    rest = url.split("://", 1)[1]
    hostport, _, path = rest.partition("/")
    path = "/" + path
    host, _, port_text = hostport.partition(":")
    port = int(port_text) if port_text else (443 if url.startswith("wss://") else 80)
    if url.startswith("wss://"):
        raise WebSocketError("wss:// (TLS) is not supported by the stdlib client; CDP is loopback")
    return host, port, path


# --------------------------------------------------------------------------- #
# CDP RPC
# --------------------------------------------------------------------------- #


def discover_page_ws_url(host: str = "127.0.0.1", port: int = 9222, timeout: float = 5.0) -> str:
    """Return the websocket debugger URL of a page target.

    Uses `GET /json/list`; if the browser has no page target yet it creates one
    with `PUT /json/new` (the method Chrome and Brave accept).
    """
    base = f"http://{host}:{port}"
    targets = _http_json_list(f"{base}/json/list", timeout=timeout)
    for target in targets:
        if target.get("type") == "page" and target.get("webSocketDebuggerUrl"):
            return str(target["webSocketDebuggerUrl"])

    created = _http_json(f"{base}/json/new", method="PUT", timeout=timeout)
    url = created.get("webSocketDebuggerUrl") if isinstance(created, dict) else None
    if not url:
        raise CdpError(f"no page target on {base} and PUT /json/new returned none")
    return str(url)


def _http_json(url: str, *, method: str = "GET", timeout: float = 5.0) -> Any:
    request = urllib.request.Request(url, method=method)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def _http_json_list(url: str, *, timeout: float = 5.0) -> list[dict[str, Any]]:
    payload = _http_json(url, timeout=timeout)
    return payload if isinstance(payload, list) else []


class CdpClient:
    """JSON-RPC over a CDP websocket, with async events buffered out of the way."""

    def __init__(
        self,
        ws_url: str | None = None,
        *,
        ws: WebSocketClient | None = None,
        timeout: float = 15.0,
    ) -> None:
        self.ws_url = ws_url or ""
        self.timeout = timeout
        self._ws = ws
        self._next_id = 0
        self.events: deque[dict[str, Any]] = deque(maxlen=1000)

    # -- lifecycle --------------------------------------------------------- #

    @classmethod
    def connect(cls, ws_url: str | None = None, *, host: str = "127.0.0.1", port: int = 9222,
                timeout: float = 15.0) -> "CdpClient":
        url = ws_url or discover_page_ws_url(host, port, timeout=min(timeout, 5.0))
        ws = WebSocketClient(url, timeout=timeout).connect()
        return cls(url, ws=ws, timeout=timeout)

    def close(self) -> None:
        if self._ws is not None:
            self._ws.close()
            self._ws = None

    def __enter__(self) -> "CdpClient":
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    @property
    def connected(self) -> bool:
        return self._ws is not None and not self._ws.closed

    # -- RPC --------------------------------------------------------------- #

    def call(self, method: str, params: dict[str, Any] | None = None,
             timeout: float | None = None) -> dict[str, Any]:
        """Send one CDP command and return its `result`.

        Events that arrive while the command is in flight are appended to
        `self.events` and never mistaken for the reply.
        """
        if self._ws is None:
            raise CdpError("CDP client is not connected", method=method)

        self._next_id += 1
        message_id = self._next_id
        self._ws.send_json({"id": message_id, "method": method, "params": params or {}})

        wait = self.timeout if timeout is None else timeout
        deadline = time.monotonic() + wait

        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise CdpError(
                    f"timed out after {wait:g}s waiting for {method}", method=method
                )
            try:
                message = self._ws.recv_json(timeout=remaining)
            except TimeoutError as exc:
                raise CdpError(
                    f"timed out after {wait:g}s waiting for {method}", method=method
                ) from exc

            if not isinstance(message, dict):
                continue

            message_id_got = message.get("id")
            if message_id_got is None:
                if "method" in message:
                    self.events.append(message)
                continue
            if int(message_id_got) != message_id:  # late reply to an abandoned call
                self.events.append(message)
                continue

            if "error" in message:
                error = message.get("error") or {}
                raise CdpError(
                    str(error.get("message", "CDP error")),
                    code=int(error.get("code", 0) or 0),
                    data=str(error.get("data", "") or ""),
                    method=method,
                )
            result = message.get("result")
            return result if isinstance(result, dict) else {}

    def take_events(self, method: str | None = None) -> list[dict[str, Any]]:
        """Drain buffered events, optionally only those for one method."""
        if method is None:
            drained = list(self.events)
            self.events.clear()
            return drained
        keep: deque[dict[str, Any]] = deque(maxlen=self.events.maxlen)
        drained = []
        while self.events:
            event = self.events.popleft()
            if event.get("method") == method:
                drained.append(event)
            else:
                keep.append(event)
        self.events = keep
        return drained

    # -- convenience ------------------------------------------------------- #

    def enable_domains(self) -> None:
        for domain in ("Page", "Runtime", "DOM"):
            self.call(f"{domain}.enable")

    def navigate(self, url: str, *, timeout: float = 30.0) -> dict[str, Any]:
        return self.call("Page.navigate", {"url": url}, timeout=timeout)

    def eval_js(self, expression: str, await_promise: bool = True,
                *, timeout: float | None = None) -> Any:
        """Evaluate `expression` in the page and return its value by value."""
        params = {
            "expression": expression,
            "returnByValue": True,
            "awaitPromise": await_promise,
            "userGesture": False,
        }
        result = self.call("Runtime.evaluate", params, timeout=timeout)
        if result.get("exceptionDetails"):
            details = result["exceptionDetails"]
            text = details.get("text", "JS exception")
            exception = details.get("exception") or {}
            description = exception.get("description") or exception.get("value")
            raise CdpError(f"{text}: {description}" if description else text, method="Runtime.evaluate")
        return (result.get("result") or {}).get("value")

    def current_url(self, *, timeout: float | None = None) -> str:
        value = self.eval_js("window.location.href", False, timeout=timeout)
        return str(value or "")

    def query_selector_node_id(self, selector: str, *, timeout: float | None = None) -> int:
        """Return the CDP nodeId for `selector`, or 0 when nothing matches."""
        document = self.call("DOM.getDocument", {"depth": -1, "pierce": True}, timeout=timeout)
        root_id = int((document.get("root") or {}).get("nodeId", 0))
        if not root_id:
            return 0
        found = self.call(
            "DOM.querySelector", {"nodeId": root_id, "selector": selector}, timeout=timeout
        )
        return int(found.get("nodeId", 0) or 0)

    def set_file_input_files(self, selector: str, files: Iterable[str | Path], *,
                             timeout: float | None = None) -> int:
        """Point a `<input type=file>` at local paths (DOM.setFileInputFiles)."""
        paths = [str(Path(f).expanduser().resolve()) for f in files]
        node_id = self.query_selector_node_id(selector, timeout=timeout)
        if not node_id:
            raise CdpError(f"file input not found for selector {selector!r}",
                           method="DOM.setFileInputFiles")
        self.call("DOM.setFileInputFiles", {"files": paths, "nodeId": node_id}, timeout=timeout)
        return node_id

    def matching_selector(self, candidates: Iterable[str], *,
                          timeout: float | None = None) -> str | None:
        """First candidate selector that currently resolves to an element."""
        for selector in candidates:
            try:
                if self.query_selector_node_id(selector, timeout=timeout):
                    return selector
            except CdpError:
                continue
        return None


# --------------------------------------------------------------------------- #
# browser launcher (Gate G6: profile lives outside the repository)
# --------------------------------------------------------------------------- #


def repo_root() -> Path:
    """The repository this module ships inside (`scripts/submit/cdp_client.py`)."""
    return Path(__file__).resolve().parents[2]


def default_profile_dir() -> Path:
    """Persistent headed-browser profile, always outside the repository.

    `SUBMIT_BROWSER_PROFILE` overrides it; the default is
    `~/.cache/hackathon303/browser-profile` so no cookie, token, or logged-in
    session can ever land in a tracked directory (Gate G6).
    """
    override = os.environ.get("SUBMIT_BROWSER_PROFILE", "").strip()
    return Path(override).expanduser() if override else Path(DEFAULT_PROFILE_DIR).expanduser()


def resolve_browser_bin(browser_bin: str | None = None) -> str:
    """First browser that exists, in documented order."""
    candidates = [
        browser_bin,
        os.environ.get("CHROME"),
        shutil.which("brave-browser"),
        shutil.which("google-chrome"),
        os.path.expanduser("~/.cache/ms-playwright/chromium-1254/chrome-linux64/chrome"),
    ]
    for candidate in candidates:
        if candidate and Path(candidate).exists():
            return str(candidate)
    raise FileNotFoundError(
        "no browser found; set $CHROME or pass browser_bin "
        "(tried brave-browser, google-chrome, the playwright chromium cache)"
    )


def find_free_port(host: str = "127.0.0.1") -> int:
    """An unused ephemeral TCP port, chosen by binding port 0."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        probe.bind((host, 0))
        return int(probe.getsockname()[1])


def _port_responds(host: str, port: int, timeout: float = 0.5) -> bool:
    try:
        _http_json(f"http://{host}:{port}/json/version", timeout=timeout)
        return True
    except (urllib.error.URLError, OSError, ValueError):
        return False


class BrowserLauncher:
    """Spawn (or attach to) a headed browser with a debugging port."""

    def __init__(
        self,
        *,
        profile_dir: str | os.PathLike[str] | None = None,
        browser_bin: str | None = None,
        cdp_port: int | None = None,
        host: str = "127.0.0.1",
        startup_timeout_s: float = 30.0,
        extra_args: Iterable[str] = (),
    ) -> None:
        self.host = host
        self.profile_dir = Path(profile_dir).expanduser() if profile_dir else default_profile_dir()
        self.browser_bin = browser_bin
        self.requested_port = cdp_port
        self.port: int | None = cdp_port
        self.startup_timeout_s = startup_timeout_s
        self.extra_args = tuple(extra_args)
        self.process: subprocess.Popen[bytes] | None = None
        self.spawned = False
        self._client: CdpClient | None = None

    # -- startup ----------------------------------------------------------- #

    def start(self) -> "BrowserLauncher":
        if self.requested_port and _port_responds(self.host, self.requested_port):
            # Someone (a previous run, or the operator) is already serving CDP.
            self.port = self.requested_port
            self.spawned = False
            return self

        if not self.requested_port:
            self.port = find_free_port(self.host)
        else:
            self.port = self.requested_port

        self.profile_dir.mkdir(parents=True, exist_ok=True)
        if _is_inside(self.profile_dir, repo_root()):
            print(
                f"WARNING: browser profile {self.profile_dir} is inside the repository; "
                "Gate G6 wants it outside (use ~/.cache/hackathon303/browser-profile).",
                file=sys.stderr,
            )

        binary = resolve_browser_bin(self.browser_bin)
        argv = [
            binary,
            f"--remote-debugging-port={self.port}",
            f"--user-data-dir={self.profile_dir}",
            "--no-first-run",
            "--no-default-browser-check",
            f"--window-size={WINDOW_SIZE}",
            *self.extra_args,
            "about:blank",
        ]
        self.process = subprocess.Popen(
            argv,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
            start_new_session=True,
        )
        self.spawned = True
        self._wait_until_ready()
        return self

    def _wait_until_ready(self) -> None:
        deadline = time.monotonic() + self.startup_timeout_s
        assert self.port is not None
        while time.monotonic() < deadline:
            if self.process is not None and self.process.poll() is not None:
                raise WebSocketError(
                    f"browser exited during startup (rc={self.process.returncode})"
                )
            if _port_responds(self.host, self.port):
                return
            time.sleep(0.1)
        raise WebSocketError(
            f"browser did not expose CDP on port {self.port} within "
            f"{self.startup_timeout_s:g}s"
        )

    # -- client ------------------------------------------------------------ #

    @property
    def ws_url(self) -> str:
        assert self.port is not None, "launcher has not been started"
        return discover_page_ws_url(self.host, self.port)

    def client(self) -> CdpClient:
        if self._client is None:
            port = self.port
            if port is None:
                raise WebSocketError("launcher has not been started; call start() first")
            self._client = CdpClient.connect(host=self.host, port=port)
        return self._client

    # -- teardown ---------------------------------------------------------- #

    def close(self) -> None:
        if self._client is not None:
            try:
                self._client.close()
            finally:
                self._client = None
        # Only ever stop a browser this launcher started.
        if self.spawned and self.process is not None and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=5)
        self.process = None
        self.spawned = False

    def __enter__(self) -> "BrowserLauncher":
        return self.start()

    def __exit__(self, *exc_info: object) -> None:
        self.close()


def _is_inside(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


if __name__ == "__main__":  # tiny smoke check: `python3 scripts/submit/cdp_client.py 9222`
    target = int(sys.argv[1]) if len(sys.argv) > 1 else 9222
    try:
        print(discover_page_ws_url("127.0.0.1", target))
    except (CdpError, OSError, urllib.error.URLError) as exc:
        print(f"no CDP endpoint on 127.0.0.1:{target}: {exc}", file=sys.stderr)
        raise SystemExit(1)
