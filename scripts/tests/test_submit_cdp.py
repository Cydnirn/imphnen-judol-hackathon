#!/usr/bin/env python3
"""Offline unit tests for the pure-stdlib CDP client and the portal driver.

Nothing here launches a browser or touches the network beyond a loopback socket
that this file opens itself. The RFC 6455 peer is a hand-written `socketserver`
handler, and the portal tests drive an injected fake CdpClient, so the suite runs
in a sandbox with no display.

  python3 -m unittest scripts/tests/test_submit_cdp.py -v
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import socket
import socketserver
import struct
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = REPO_ROOT / "scripts"
for _path in (str(REPO_ROOT), str(REPO_ROOT / "scripts")):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from scripts.submit import cdp_client as cdp  # noqa: E402
from scripts.submit import portal  # noqa: E402
from scripts.submit.contract import (  # noqa: E402
    FillResult,
    SubmissionPayload,
    SubmitOutcome,
)

WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


# --------------------------------------------------------------------------- #
# a loopback RFC 6455 peer
# --------------------------------------------------------------------------- #


def _accept_for(key: str) -> str:
    return base64.b64encode(hashlib.sha1((key + WS_GUID).encode()).digest()).decode()


class _WsHandler(socketserver.BaseRequestHandler):
    """Server side of one CDP websocket: handshake, then a scripted conversation."""

    def setup(self) -> None:
        super().setup()
        server: "_WsServer" = self.server  # type: ignore[assignment]
        server.register_socket(self.request)

    def handle(self) -> None:  # noqa: C901 - a protocol handler reads better flat
        sock: socket.socket = self.request
        server: "_WsServer" = self.server  # type: ignore[assignment]
        sock.settimeout(5.0)

        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = sock.recv(4096)
            if not chunk:
                return
            buf += chunk
        head = buf.split(b"\r\n\r\n", 1)[0].decode("iso-8859-1")
        key = ""
        for line in head.split("\r\n")[1:]:
            name, _, value = line.partition(":")
            if name.strip().lower() == "sec-websocket-key":
                key = value.strip()
        server.handshake_request = head
        server.seen_key = key

        if server.force_bad_accept:
            response = (
                "HTTP/1.1 101 Switching Protocols\r\n"
                "Upgrade: websocket\r\nConnection: Upgrade\r\n"
                "Sec-WebSocket-Accept: bogus\r\n\r\n"
            ).encode()
            sock.sendall(response)
            return

        response = (
            "HTTP/1.1 101 Switching Protocols\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Accept: {_accept_for(key)}\r\n\r\n"
        ).encode()
        sock.sendall(response)

        for frame in list(server.push_frames):
            sock.sendall(frame)

        pending = b""
        while True:
            try:
                frame, pending = self._read_client_frame(sock, pending)
            except (TimeoutError, OSError):
                return
            except cdp.WebSocketError:
                return
            if frame is None:
                return
            if frame.opcode == cdp.OP_CLOSE:
                server.client_frames.append(("close", frame.payload))
                try:
                    sock.sendall(cdp.build_frame(cdp.OP_CLOSE, frame.payload[:2], mask=False))
                except OSError:
                    pass
                return
            if frame.opcode == cdp.OP_PING:
                server.client_frames.append(("ping", frame.payload))
                sock.sendall(cdp.build_frame(cdp.OP_PONG, frame.payload, mask=False))
                continue
            if frame.opcode == cdp.OP_PONG:
                server.client_frames.append(("pong", frame.payload))
                continue

            text = frame.payload.decode("utf-8")
            server.client_frames.append(("text", text))
            try:
                message = json.loads(text)
            except json.JSONDecodeError:
                continue
            for reply in server.replies_for(message):
                sock.sendall(reply)

    @staticmethod
    def _read_client_frame(
        sock: socket.socket, buf: bytes
    ) -> tuple[cdp.Frame | None, bytes]:
        while True:
            try:
                frame = cdp.parse_frame(buf)
            except cdp.IncompleteFrame:
                chunk = sock.recv(65536)
                if not chunk:
                    return None, b""
                buf += chunk
                continue
            return frame, buf[frame.consumed :]


class _WsServer(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address: tuple[str, int]) -> None:
        super().__init__(address, _WsHandler)
        self.force_bad_accept = False
        self.client_frames: list[tuple[str, object]] = []
        self.handshake_request = ""
        self.seen_key = ""
        self._lock = threading.Lock()
        self._replies: dict[str, list[list[object]]] = {}
        self._default_replies: list[list[object]] = []
        self.push_frames: list[bytes] = []
        self._sockets: list[socket.socket] = []

    # -- teardown ---------------------------------------------------------- #

    def register_socket(self, sock: socket.socket) -> None:
        with self._lock:
            self._sockets.append(sock)

    def close_sockets(self) -> None:
        """Close every handler socket, so no ResourceWarning survives the test."""
        with self._lock:
            sockets, self._sockets = list(self._sockets), []
        for sock in sockets:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                sock.close()
            except OSError:
                pass

    # -- scripting --------------------------------------------------------- #

    def push(self, *frames: bytes) -> "_WsServer":
        """Frames the server sends unprompted, right after the handshake."""
        with self._lock:
            self.push_frames.extend(frames)
        return self

    def on(self, method: str, *frames: object) -> "_WsServer":
        """Queue one reply *batch* (frames sent in order) for the next `method` call."""
        with self._lock:
            self._replies.setdefault(method, []).append(list(frames))
        return self

    def default(self, *frames: object) -> "_WsServer":
        """Reply batch used for any method without a queued batch (repeats)."""
        with self._lock:
            self._default_replies.append(list(frames))
        return self

    def replies_for(self, message: dict) -> list[bytes]:
        with self._lock:
            method = str(message.get("method", ""))
            queued = self._replies.get(method)
            batch: list[object] = []
            if queued:
                batch = queued.pop(0)
            elif self._default_replies:
                batch = list(self._default_replies[0])
        # A scripted frame may be a callable taking the request message.
        resolved: list[bytes] = []
        for frame in batch:
            if callable(frame):
                frame = frame(message)
            if frame:
                resolved.append(frame)
        return resolved

    def url(self) -> str:
        host, port = self.server_address[:2]
        return f"ws://{host}:{port}/devtools/page/TEST"


def text_frame(obj: object) -> bytes:
    return cdp.build_frame(cdp.OP_TEXT, json.dumps(obj), mask=False)


class LoopbackServerCase(unittest.TestCase):
    """Starts one loopback websocket server per test."""

    server: _WsServer

    def start_server(self) -> _WsServer:
        self.server = _WsServer(("127.0.0.1", 0))
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.server.shutdown)
        self.addCleanup(self.server.close_sockets)
        self.addCleanup(self.server.server_close)
        return self.server


# --------------------------------------------------------------------------- #
# 1. RFC 6455 framing
# --------------------------------------------------------------------------- #


class TestFrames(unittest.TestCase):
    def test_short_payload_masked_roundtrip(self) -> None:
        payload = json.dumps({"id": 1, "method": "Page.enable"}).encode()
        self.assertLess(len(payload), 126)
        frame = cdp.build_frame(cdp.OP_TEXT, payload)
        self.assertTrue(frame[1] & 0x80, "client frames must set the mask bit")
        self.assertEqual(frame[1] & 0x7F, len(payload))

        parsed = cdp.parse_frame(frame)
        self.assertEqual(parsed.opcode, cdp.OP_TEXT)
        self.assertTrue(parsed.fin)
        self.assertEqual(parsed.payload, payload)
        self.assertEqual(parsed.consumed, len(frame))

    def test_mask_key_is_not_the_payload(self) -> None:
        frame = cdp.build_frame(cdp.OP_TEXT, b"A" * 8)
        self.assertNotEqual(frame[2:10], b"A" * 8, "payload must be XOR-masked on the wire")

    def test_16bit_length(self) -> None:
        payload = b"x" * 300
        frame = cdp.build_frame(cdp.OP_BINARY, payload)
        self.assertEqual(frame[1] & 0x7F, 126)
        (declared,) = struct.unpack("!H", frame[2:4])
        self.assertEqual(declared, 300)
        parsed = cdp.parse_frame(frame)
        self.assertEqual(parsed.payload, payload)
        self.assertEqual(parsed.opcode, cdp.OP_BINARY)

    def test_64bit_length(self) -> None:
        payload = b"y" * 70000
        frame = cdp.build_frame(cdp.OP_BINARY, payload)
        self.assertEqual(frame[1] & 0x7F, 127)
        (declared,) = struct.unpack("!Q", frame[2:10])
        self.assertEqual(declared, 70000)
        parsed = cdp.parse_frame(frame)
        self.assertEqual(len(parsed.payload), 70000)
        self.assertEqual(parsed.payload[:1], b"y")

    def test_unmasked_server_frame_decodes(self) -> None:
        frame = cdp.build_frame(cdp.OP_TEXT, b"hello", mask=False)
        self.assertFalse(frame[1] & 0x80)
        self.assertEqual(cdp.parse_frame(frame).payload, b"hello")

    def test_incomplete_frame_raises(self) -> None:
        frame = cdp.build_frame(cdp.OP_TEXT, b"z" * 200)
        for cut in (1, 3, len(frame) - 1):
            with self.subTest(cut=cut):
                with self.assertRaises(cdp.IncompleteFrame):
                    cdp.parse_frame(frame[:cut])

    def test_decode_frames_splits_and_keeps_remainder(self) -> None:
        first = cdp.build_frame(cdp.OP_TEXT, b"one")
        second = cdp.build_frame(cdp.OP_TEXT, b"two")
        third = cdp.build_frame(cdp.OP_TEXT, b"three")
        frames, rest = cdp.decode_frames(first + second + third[:4])
        self.assertEqual([f.payload for f in frames], [b"one", b"two"])
        self.assertEqual(rest, third[:4])

    def test_parse_rejects_reserved_bits(self) -> None:
        with self.assertRaises(cdp.WebSocketError):
            cdp.parse_frame(bytes([0xC1, 0x00]))

    def test_expected_accept_matches_rfc_example(self) -> None:
        # The example key/accept pair from RFC 6455 section 1.3.
        self.assertEqual(
            cdp._expected_accept("dGhlIHNhbXBsZSBub25jZQ=="),
            "s3pPLMBiTxaQ9kYGzzhZRbK+xOo=",
        )


class TestParseFrameWire(unittest.TestCase):
    """Ping/pong/close framing, encoded by hand so the decoder is not self-tested."""

    def test_ping_and_pong_frames(self) -> None:
        ping = bytes([0x89, 0x00])
        frame = cdp.parse_frame(ping)
        self.assertEqual((frame.opcode, frame.payload), (cdp.OP_PING, b""))
        pong = bytes([0x8A, 0x02]) + b"hi"
        frame = cdp.parse_frame(pong)
        self.assertEqual((frame.opcode, frame.payload), (cdp.OP_PONG, b"hi"))

    def test_masked_frame_decodes_with_known_key(self) -> None:
        key = b"\x01\x02\x03\x04"
        payload = b"ok"
        masked = bytes(b ^ key[i % 4] for i, b in enumerate(payload))
        wire = bytes([0x81, 0x80 | len(payload)]) + key + masked
        self.assertEqual(cdp.parse_frame(wire).payload, payload)


# --------------------------------------------------------------------------- #
# 2. loopback socket: WebSocketClient + CdpClient.call
# --------------------------------------------------------------------------- #


class TestWebSocketClient(LoopbackServerCase):
    def test_handshake_and_text_roundtrip(self) -> None:
        server = self.start_server()
        server.default(text_frame({"ok": True}))

        ws = cdp.WebSocketClient(server.url(), timeout=5.0).connect()
        self.addCleanup(ws.close)
        self.assertIn("Upgrade: websocket", server.handshake_request)
        self.assertIn("Sec-WebSocket-Version: 13", server.handshake_request)
        self.assertTrue(server.seen_key)

        ws.send_json({"hello": 1})
        self.assertEqual(ws.recv_json(timeout=5.0), {"ok": True})
        kinds = [kind for kind, _ in server.client_frames]
        self.assertEqual(kinds, ["text"])

    def test_ping_is_answered_with_pong(self) -> None:
        server = self.start_server()
        server.push(cdp.build_frame(cdp.OP_PING, b"hi", mask=False), text_frame({"after": 1}))

        ws = cdp.WebSocketClient(server.url(), timeout=5.0).connect()
        self.addCleanup(ws.close)
        self.assertEqual(ws.recv_json(timeout=5.0), {"after": 1})

        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            if any(kind == "pong" for kind, _ in server.client_frames):
                break
            time.sleep(0.01)
        kinds = [kind for kind, _ in server.client_frames]
        self.assertIn("pong", kinds, "a PING from the peer must be answered with PONG")
        pongs = [payload for kind, payload in server.client_frames if kind == "pong"]
        self.assertEqual(pongs, [b"hi"], "PONG must echo the PING payload")

    def test_fragmented_message_is_reassembled(self) -> None:
        server = self.start_server()
        server.push(
            cdp.build_frame(cdp.OP_TEXT, b'{"id":', mask=False, fin=False),
            cdp.build_frame(cdp.OP_CONT, b" 7", mask=False, fin=False),
            cdp.build_frame(cdp.OP_CONT, b"}", mask=False, fin=True),
        )
        ws = cdp.WebSocketClient(server.url(), timeout=5.0).connect()
        self.addCleanup(ws.close)
        self.assertEqual(ws.recv_json(timeout=5.0), {"id": 7})

    def test_peer_close_raises_websocket_closed(self) -> None:
        server = self.start_server()
        server.push(cdp.build_frame(cdp.OP_CLOSE, struct.pack("!H", 1000), mask=False))
        ws = cdp.WebSocketClient(server.url(), timeout=5.0).connect()
        self.addCleanup(ws.close)
        with self.assertRaises(cdp.WebSocketClosed):
            ws.recv_message(timeout=5.0)

    def test_bad_accept_header_is_rejected(self) -> None:
        server = self.start_server()
        server.force_bad_accept = True
        with self.assertRaises(cdp.WebSocketError):
            cdp.WebSocketClient(server.url(), timeout=5.0).connect()

    def test_non_websocket_url_is_rejected(self) -> None:
        with self.assertRaises(cdp.WebSocketError):
            cdp.WebSocketClient("http://127.0.0.1:1/x").connect()


class TestCdpClientCall(LoopbackServerCase):
    def test_rpc_reply_returned_and_events_buffered(self) -> None:
        server = self.start_server()

        def reply(message: dict) -> bytes:
            return text_frame({"id": message["id"], "result": {"frameId": "F1"}})

        # The server pushes an async event before the RPC reply arrives: it must
        # not be mistaken for the result of Page.navigate.
        server.push(text_frame({"method": "Page.loadEventFired", "params": {"ts": 1}}))
        server.on("Page.navigate", reply)
        client = cdp.CdpClient.connect(self.server.url(), timeout=5.0)
        self.addCleanup(client.close)

        result = client.call("Page.navigate", {"url": "about:blank"})
        self.assertEqual(result, {"frameId": "F1"})

        events = client.take_events()
        self.assertTrue(events, "the async event should have been buffered")
        self.assertEqual(events[0]["method"], "Page.loadEventFired")
        self.assertEqual(client.take_events(), [])

    def test_error_object_raises_cdp_error(self) -> None:
        server = self.start_server()

        def reply(message: dict) -> bytes:
            return text_frame(
                {
                    "id": message["id"],
                    "error": {"code": -32000, "message": "Could not find node", "data": "q"},
                }
            )

        server.on("DOM.querySelector", reply)
        client = cdp.CdpClient.connect(self.server.url(), timeout=5.0)
        self.addCleanup(client.close)

        with self.assertRaises(cdp.CdpError) as ctx:
            client.call("DOM.querySelector", {"nodeId": 1, "selector": "#nope"})
        self.assertIn("Could not find node", str(ctx.exception))
        self.assertEqual(ctx.exception.code, -32000)
        self.assertEqual(ctx.exception.method, "DOM.querySelector")

    def test_requests_are_numbered_and_masked(self) -> None:
        server = self.start_server()

        def reply(message: dict) -> bytes:
            return text_frame({"id": message["id"], "result": {"ok": True}})

        server.default(reply)
        client = cdp.CdpClient.connect(self.server.url(), timeout=5.0)
        self.addCleanup(client.close)
        client.call("Runtime.enable")
        client.call("DOM.enable")

        sent = [json.loads(payload) for kind, payload in server.client_frames if kind == "text"]
        self.assertEqual([m["id"] for m in sent], [1, 2])
        self.assertEqual([m["method"] for m in sent], ["Runtime.enable", "DOM.enable"])

    def test_timeout_raises_cdp_error(self) -> None:
        server = self.start_server()
        client = cdp.CdpClient.connect(self.server.url(), timeout=0.4)
        self.addCleanup(client.close)
        with self.assertRaises(cdp.CdpError) as ctx:
            client.call("Page.navigate", {"url": "about:blank"}, timeout=0.3)
        self.assertIn("timed out", str(ctx.exception))

    def test_set_file_input_files_resolves_node_and_sends_paths(self) -> None:
        server = self.start_server()
        captured: dict = {}

        def document_reply(message: dict) -> bytes:
            return text_frame({"id": message["id"], "result": {"root": {"nodeId": 1}}})

        def query_reply(message: dict) -> bytes:
            self.assertEqual(message["params"]["selector"], "input[type=file]")
            self.assertEqual(message["params"]["nodeId"], 1)
            return text_frame({"id": message["id"], "result": {"nodeId": 12}})

        def files_reply(message: dict) -> bytes:
            captured.update(message["params"])
            return text_frame({"id": message["id"], "result": {}})

        server.on("DOM.getDocument", document_reply)
        server.on("DOM.querySelector", query_reply)
        server.on("DOM.setFileInputFiles", files_reply)

        client = cdp.CdpClient.connect(self.server.url(), timeout=5.0)
        self.addCleanup(client.close)
        node_id = client.set_file_input_files("input[type=file]", ["/tmp/claims.json"])

        self.assertEqual(node_id, 12)
        self.assertEqual(captured["nodeId"], 12)
        self.assertEqual(captured["files"], [str(Path("/tmp/claims.json"))])
        self.assertEqual(captured["files"][0][:1], "/", "absolute paths only")

    def test_set_file_input_files_raises_when_selector_missing(self) -> None:
        server = self.start_server()

        def document_reply(message: dict) -> bytes:
            return text_frame({"id": message["id"], "result": {"root": {"nodeId": 1}}})

        def query_reply(message: dict) -> bytes:
            return text_frame({"id": message["id"], "result": {"nodeId": 0}})

        server.on("DOM.getDocument", document_reply)
        server.on("DOM.querySelector", query_reply)
        client = cdp.CdpClient.connect(self.server.url(), timeout=5.0)
        self.addCleanup(client.close)
        with self.assertRaises(cdp.CdpError) as ctx:
            client.set_file_input_files("input[type=file]", ["/tmp/x"])
        self.assertIn("file input not found", str(ctx.exception))

    def test_matching_selector_returns_first_hit(self) -> None:
        server = self.start_server()
        client = cdp.CdpClient.connect(self.server.url(), timeout=5.0)
        self.addCleanup(client.close)

        asked: list[str] = []

        def resolve(selector: str, **_kwargs: object) -> int:
            asked.append(selector)
            return 0 if selector.startswith("#missing") else 9

        with mock.patch.object(client, "query_selector_node_id", side_effect=resolve):
            found = client.matching_selector(["#missing-a", "#missing-b", "#hit", "#later"])
        self.assertEqual(found, "#hit")
        self.assertEqual(asked, ["#missing-a", "#missing-b", "#hit"],
                         "resolution stops at the first match")

    def test_matching_selector_returns_none_when_nothing_matches(self) -> None:
        server = self.start_server()
        client = cdp.CdpClient.connect(self.server.url(), timeout=5.0)
        self.addCleanup(client.close)
        with mock.patch.object(client, "query_selector_node_id", return_value=0):
            self.assertIsNone(client.matching_selector(["#a", "#b"]))


# --------------------------------------------------------------------------- #
# fake CDP client used by the portal tests
# --------------------------------------------------------------------------- #


class FakeCdpClient:
    """Scriptable stand-in for CdpClient: records calls, replays canned replies."""

    def __init__(
        self,
        *,
        page_url: str = "https://imphnen.dev/hackaton-anti-judol/submit",
        present: set[str] | None = None,
        js_results: dict[str, object] | None = None,
        navigate_url: str | None = None,
    ) -> None:
        self.page_url = page_url
        self.present = set(present or ())
        self.js_results = dict(js_results or {})
        self.navigate_url = navigate_url
        self.calls: list[tuple[str, dict]] = []
        self.eval_scripts: list[str] = []
        self.file_calls: list[tuple[str, list[str]]] = []
        self.closed = False

    # -- CdpClient surface used by portal.py ------------------------------- #

    def navigate(self, url: str, *, timeout: float = 30.0) -> dict:
        self.calls.append(("navigate", {"url": url}))
        if self.navigate_url is not None:
            self.page_url = self.navigate_url
        else:
            self.page_url = url
        return {"frameId": "FAKE"}

    def eval_js(self, expression: str, await_promise: bool = True, **_: object) -> object:
        self.eval_scripts.append(expression)
        # An explicit js_results entry wins, so a test can script any reply.
        for marker, value in self.js_results.items():
            if marker in expression:
                return value(expression, self) if callable(value) else value
        if "/*sc:url*/" in expression:
            return self.page_url
        if "/*sc:inspect*/" in expression:
            return {
                "page_url": self.page_url,
                "title": "Submit",
                "forms": [
                    {
                        "action": "/hackaton-anti-judol/submit",
                        "method": "post",
                        "enctype": "multipart/form-data",
                        "id": "submit-form",
                        "name": "submit",
                    }
                ],
                "fields": [
                    {
                        "tag": "input",
                        "type": "text",
                        "name": "seed_domain",
                        "id": "seed_domain",
                        "accept": "",
                        "placeholder": "contoh.xyz",
                        "aria_label": "Seed domain",
                        "required": True,
                    },
                    {
                        "tag": "input",
                        "type": "file",
                        "name": "claims",
                        "id": "claims",
                        "accept": ".json",
                        "required": True,
                    },
                    {
                        "tag": "input",
                        "type": "file",
                        "name": "dossier",
                        "id": "dossier",
                        "accept": "application/pdf",
                        "required": True,
                    },
                    {
                        "tag": "button",
                        "type": "submit",
                        "name": "",
                        "id": "submit-btn",
                        "required": False,
                    },
                ],
                "turnstile_detected": False,
            }
        if "/*sc:confirm_text*/" in expression:
            return ""
        if "/*sc:set_value*/" in expression:
            return "ok"
        return None

    def matching_selector(self, candidates) -> str | None:
        for selector in candidates:
            if selector in self.present:
                return selector
        return None

    def set_file_input_files(self, selector: str, files) -> int:
        paths = [str(Path(f)) for f in files]
        self.file_calls.append((selector, paths))
        if selector not in self.present:
            raise cdp.CdpError(f"file input not found for selector {selector!r}")
        return 7

    def close(self) -> None:
        self.closed = True

    # -- assertions used by the tests -------------------------------------- #

    def methods(self) -> list[str]:
        return [name for name, _ in self.calls]

    def clicked_submit(self) -> bool:
        """True if anything in this session looked like an activation of Submit."""
        banned = ("DOM.click", "Input.dispatchMouseEvent", "Runtime.evaluate")
        if any(name in banned for name in self.methods()):
            return True
        for script in self.eval_scripts:
            lowered = script.lower()
            if ".click(" in lowered or "submit(" in lowered.replace("submitform(", ""):
                return True
        return False


class PortalTestCase(unittest.TestCase):
    """Builds a driver over a FakeCdpClient plus a throwaway submission directory."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="submit-cdp-test-"))
        self.addCleanup(_rmtree, self.tmp)
        self.submission_dir = self.tmp / "SUB-000123"
        self.submission_dir.mkdir()
        self.claims_path = self.submission_dir / "claims.json"
        self.claims_path.write_text('{"seed_domain": "contoh.xyz"}\n', encoding="utf-8")
        self.dossier_path = self.submission_dir / "dossier.pdf"
        self.dossier_path.write_bytes(b"%PDF-1.4\n%fake\n")
        self.answers: list[str] = []
        self.output: list[str] = []

    def payload(self, **overrides: object) -> SubmissionPayload:
        kwargs: dict[str, object] = {
            "submission_dir": self.submission_dir,
            "submission_id": "SUB-000123",
            "seed_domain": "contoh-slot123.xyz",
            "claims_path": self.claims_path,
            "dossier_path": self.dossier_path,
        }
        kwargs.update(overrides)
        return SubmissionPayload(**kwargs)  # type: ignore[arg-type]

    def driver(self, fake: FakeCdpClient, **kwargs: object) -> portal.CdpPortalDriver:
        answers = self.answers

        def input_fn(_prompt: str = "") -> str:
            return answers.pop(0) if answers else "cancel"

        drv = portal.CdpPortalDriver(
            cdp_client=fake,
            input_fn=input_fn,
            output_fn=self.output.append,
            **kwargs,  # type: ignore[arg-type]
        )
        drv.form_wait_s = 0.05
        drv.poll_interval_s = 0.01
        drv.navigate_settle_s = 0.05
        drv.auth_timeout_s = 0.2
        return drv


def _rmtree(path: Path) -> None:
    import shutil

    shutil.rmtree(path, ignore_errors=True)


# --------------------------------------------------------------------------- #
# 3. prefill_submission
# --------------------------------------------------------------------------- #


class TestPrefillSubmission(PortalTestCase):
    def test_fills_seed_claims_and_dossier_and_never_clicks_submit(self) -> None:
        fake = FakeCdpClient(
            present={"input[name='seed_domain']", "input[type='file'][name='claims']",
                     "input[type='file'][name='dossier']"}
        )
        drv = self.driver(fake)
        result = drv.prefill_submission(self.payload())

        self.assertIsInstance(result, FillResult)
        self.assertTrue(result.ok, result.error)
        self.assertEqual(
            set(result.filled_fields),
            {"seed_domain", "claims_file", "dossier_file"},
        )
        self.assertEqual([sel for sel, _ in fake.file_calls], [
            "input[type='file'][name='claims']",
            "input[type='file'][name='dossier']",
        ])
        self.assertEqual(fake.file_calls[0][1], [str(self.claims_path)])
        self.assertEqual(fake.file_calls[1][1], [str(self.dossier_path)])

        # The seed domain goes in through the native setter + input/change events.
        seed_scripts = [s for s in fake.eval_scripts if "/*sc:set_value*/" in s]
        self.assertEqual(len(seed_scripts), 1)
        self.assertIn("contoh-slot123.xyz", seed_scripts[0])
        self.assertIn("HTMLInputElement.prototype", seed_scripts[0])
        self.assertIn('"input"', seed_scripts[0])
        self.assertIn('"change"', seed_scripts[0])

        self.assertFalse(fake.clicked_submit(), "prefill must never click Submit")
        self.assertEqual(
            fake.methods(), ["navigate"], "only navigation is allowed outside DOM/eval"
        )

    def test_textarea_fallback_when_no_json_file_input(self) -> None:
        fake = FakeCdpClient(
            present={"input[name='seed_domain']", "textarea[name='claims']",
                     "input[type='file'][name='dossier']"}
        )
        drv = self.driver(fake)
        result = drv.prefill_submission(self.payload())

        self.assertTrue(result.ok, result.error)
        self.assertIn("claims_textarea", result.filled_fields)
        self.assertNotIn("claims_file", result.filled_fields)
        self.assertEqual(len(fake.file_calls), 1)
        self.assertEqual(fake.file_calls[0][0], "input[type='file'][name='dossier']")

        paste = [
            script for script in fake.eval_scripts
            if "/*sc:set_value*/" in script and "textarea[name='claims']" in script
        ]
        self.assertEqual(len(paste), 1, fake.eval_scripts)
        self.assertIn("contoh.xyz", paste[0])
        self.assertNotIn("claims_file", result.filled_fields)

        self.assertTrue(
            any("pasted into textarea" in w for w in result.warnings),
            result.warnings,
        )
        self.assertFalse(fake.clicked_submit())

    def test_oversize_claims_rejected_before_any_cdp_call(self) -> None:
        self.claims_path.write_bytes(b"{" + b"a" * portal.MAX_CLAIMS_BYTES + b"}")
        fake = FakeCdpClient(present=set())
        drv = self.driver(fake)
        result = drv.prefill_submission(self.payload())

        self.assertFalse(result.ok)
        self.assertIn("over the", result.error)
        self.assertEqual(fake.calls, [], "guardrails must fail before the browser is touched")
        self.assertEqual(fake.eval_scripts, [])
        self.assertEqual(fake.file_calls, [])

    def test_oversize_dossier_rejected_before_any_cdp_call(self) -> None:
        self.dossier_path.write_bytes(b"%PDF-1.4\n" + b"\0" * (portal.MAX_DOSSIER_BYTES + 1))
        fake = FakeCdpClient(present=set())
        drv = self.driver(fake)
        result = drv.prefill_submission(self.payload())

        self.assertFalse(result.ok)
        self.assertIn("25 MB", result.error)
        self.assertEqual(fake.calls, [])
        self.assertEqual(fake.file_calls, [])

    def test_missing_files_rejected(self) -> None:
        fake = FakeCdpClient(present=set())
        drv = self.driver(fake)
        result = drv.prefill_submission(
            self.payload(claims_path=self.tmp / "nope.json")
        )
        self.assertFalse(result.ok)
        self.assertIn("not found", result.error)
        self.assertEqual(fake.calls, [])

    def test_turnstile_detected_sets_flag(self) -> None:
        fake = FakeCdpClient(
            present={
                "input[name='seed_domain']",
                "input[type='file'][name='claims']",
                "input[type='file'][name='dossier']",
                ".cf-turnstile",
            }
        )
        drv = self.driver(fake)
        result = drv.prefill_submission(self.payload())

        self.assertTrue(result.ok, result.error)
        self.assertTrue(result.turnstile_detected)
        self.assertTrue(
            any("Turnstile challenge detected" in w for w in result.warnings),
            result.warnings,
        )
        self.assertFalse(fake.clicked_submit())

    def test_update_payload_uses_update_url_template(self) -> None:
        fake = FakeCdpClient(present={"input[name='seed_domain']"})
        drv = self.driver(fake)
        self.payload()
        url = drv.resolve_target_url(
            self.payload(is_update=True, portal_submission_id="SUB-000999")
        )
        self.assertIn("update=SUB-000999", url)

    def test_explicit_submit_url_wins(self) -> None:
        fake = FakeCdpClient(present={"input[name='seed_domain']"})
        drv = self.driver(fake)
        self.assertEqual(
            drv.resolve_target_url(self.payload(), "https://example.test/x"),
            "https://example.test/x",
        )

    def test_login_page_times_out_without_filling(self) -> None:
        fake = FakeCdpClient(
            page_url="https://imphnen.dev/hackaton-anti-judol/masuk", present=set()
        )
        fake.navigate_url = "https://imphnen.dev/hackaton-anti-judol/masuk"
        drv = self.driver(fake)
        drv.poll_interval_s = 0.01

        with mock.patch.object(drv, "_current_url", return_value=fake.page_url):
            result = drv.prefill_submission(self.payload(), submit_url=fake.page_url)

        self.assertFalse(result.ok)
        self.assertIn("authentication required", result.error)
        self.assertEqual(fake.file_calls, [])
        self.assertTrue(any("log in by hand" in line for line in self.output), self.output)

    def test_login_redirect_returns_true(self) -> None:
        fake = FakeCdpClient(present=set())
        drv = self.driver(fake)
        fake.page_url = "https://imphnen.dev/hackaton-anti-judol/masuk"
        fake.navigate_url = "https://imphnen.dev/hackaton-anti-judol/masuk"

        calls = {"n": 0}

        def current_url() -> str:
            calls["n"] += 1
            return (
                "https://imphnen.dev/hackaton-anti-judol/masuk"
                if calls["n"] == 1
                else "https://imphnen.dev/hackaton-anti-judol/submit"
            )

        with mock.patch.object(drv, "_current_url", side_effect=current_url):
            self.assertTrue(drv.ensure_authenticated("https://imphnen.dev/x", auth_timeout_s=1))
        self.assertTrue(any("Logged in" in line for line in self.output), self.output)


# --------------------------------------------------------------------------- #
# 4. inspect_form
# --------------------------------------------------------------------------- #


class TestInspectForm(PortalTestCase):
    def test_sanitizes_values_cookies_and_tokens(self) -> None:
        leaky = {
            "page_url": "https://imphnen.dev/hackaton-anti-judol/submit",
            "title": "Submit",
            "forms": [{"action": "/submit", "method": "post", "enctype": "multipart/form-data"}],
            "fields": [
                {
                    "tag": "input",
                    "type": "text",
                    "name": "seed_domain",
                    "id": "seed_domain",
                    "value": "secret-seed.xyz",
                    "required": True,
                }
            ],
            "cookies": "session=abc123",
            "token": "eyJhbGciOi",
            "localStorage": {"jwt": "xxx"},
            "sessionStorage": {"jwt": "yyy"},
            "turnstile_detected": True,
        }
        fake = FakeCdpClient(present={"input[name='seed_domain']"})
        fake.js_results["/*sc:inspect*/"] = leaky
        drv = self.driver(fake)

        info = drv.inspect_form()

        blob = json.dumps(info)
        for secret in ("secret-seed.xyz", "session=abc123", "eyJhbGciOi", "xxx", "yyy"):
            self.assertNotIn(secret, blob, f"{secret!r} leaked into inspect_form output")
        self.assertNotIn("value", info["fields"][0])
        self.assertNotIn("cookies", info)
        self.assertNotIn("token", info)
        self.assertGreaterEqual(info["redacted_keys"], 5)
        self.assertTrue(info["turnstile_detected"])
        self.assertEqual(info["page_url"], leaky["page_url"])

    def test_suggests_selectors_from_observed_fields(self) -> None:
        fake = FakeCdpClient(present={"input[name='seed_domain']"})
        drv = self.driver(fake)
        info = drv.inspect_form()

        suggested = info["suggested_selectors"]
        self.assertIn("input[name='seed_domain']", suggested["seed_domain_input"])
        self.assertIn("#seed_domain", suggested["seed_domain_input"])
        self.assertIn("input[type='file'][name='claims']", suggested["claims_file_input"])
        self.assertIn("input[type='file'][name='dossier']", suggested["dossier_file_input"])
        self.assertEqual(info["matched_selectors"]["seed_domain_input"], "input[name='seed_domain']")
        self.assertEqual(info["primary_form"]["method"], "post")
        self.assertEqual(info["forms"][0]["enctype"], "multipart/form-data")

    def test_missing_form_produces_warning(self) -> None:
        fake = FakeCdpClient(present=set())
        fake.js_results["/*sc:inspect*/"] = {
            "page_url": "https://imphnen.dev/x",
            "title": "x",
            "forms": [],
            "fields": [],
            "turnstile_detected": False,
        }
        drv = self.driver(fake)
        info = drv.inspect_form("https://imphnen.dev/x")
        self.assertEqual(info["forms"], [])
        self.assertTrue(any("no <form>" in w for w in info["warnings"]), info["warnings"])

    def test_sanitizer_is_recursive(self) -> None:
        cleaned, removed = portal.sanitize_metadata(
            {"a": [{"value": "x", "keep": 1}], "cookies": {}, "nested": {"csrf_token": "y", "ok": True}}
        )
        self.assertEqual(cleaned, {"a": [{"keep": 1}], "nested": {"ok": True}})
        self.assertEqual(removed, 3)


# --------------------------------------------------------------------------- #
# 5. wait_for_confirmation
# --------------------------------------------------------------------------- #


class TestWaitForConfirmation(PortalTestCase):
    def test_extracts_submission_id_from_confirmation_dom(self) -> None:
        fake = FakeCdpClient(present=set())
        fake.js_results["/*sc:confirm_text*/"] = (
            "Terima kasih. Submission ID: SUB-123456 (status: menunggu audit)"
        )
        drv = self.driver(fake)
        drv.input_fn = lambda _prompt="": "ok"  # answers before the first poll

        outcome = drv.wait_for_confirmation(timeout_s=2.0)

        self.assertIsInstance(outcome, SubmitOutcome)
        self.assertTrue(outcome.confirmed)
        self.assertEqual(outcome.portal_submission_id, "SUB-123456")
        self.assertTrue(outcome.submitted_at.endswith("+07:00"), outcome.submitted_at)
        self.assertTrue(any("HUMAN HANDOFF" in line for line in self.output), self.output)

    def test_operator_cancel_is_not_confirmed(self) -> None:
        fake = FakeCdpClient(present=set())
        fake.js_results["/*sc:confirm_text*/"] = ""
        drv = self.driver(fake)
        drv.input_fn = lambda _prompt="": "cancel"

        outcome = drv.wait_for_confirmation(timeout_s=2.0)

        self.assertFalse(outcome.confirmed)
        self.assertEqual(outcome.portal_submission_id, "")
        self.assertIn("cancelled", outcome.notes)
        self.assertTrue(outcome.submitted_at.endswith("+07:00"))

    def test_operator_id_answer_is_recorded(self) -> None:
        fake = FakeCdpClient(present=set())
        drv = self.driver(fake)
        drv.input_fn = lambda _prompt="": "SUB-777888"

        outcome = drv.wait_for_confirmation(timeout_s=2.0)

        self.assertTrue(outcome.confirmed)
        self.assertEqual(outcome.portal_submission_id, "SUB-777888")

    def test_confirmation_url_alone_confirms(self) -> None:
        fake = FakeCdpClient(
            page_url="https://imphnen.dev/hackaton-anti-judol/submission/SUB-abc123",
            present=set(),
        )
        drv = self.driver(fake)
        drv.input_fn = lambda _prompt="": "cancel"

        outcome = drv.wait_for_confirmation(timeout_s=1.0)

        self.assertTrue(outcome.confirmed)
        self.assertIn("SUB-abc123", outcome.confirmation_url)
        self.assertTrue(outcome.portal_submission_id)

    def test_timeout_without_answer_is_not_confirmed(self) -> None:
        fake = FakeCdpClient(present=set())

        def never(_prompt: str = "") -> str:
            time.sleep(5.0)
            return "ok"

        drv = self.driver(fake)
        drv.input_fn = never
        outcome = drv.wait_for_confirmation(timeout_s=0.3)

        self.assertFalse(outcome.confirmed)
        self.assertIn("no confirmation within", outcome.notes)


class TestConfirmationPatterns(unittest.TestCase):
    def test_extracts_sub_prefix(self) -> None:
        patterns = [
            r"\bSUB-[A-Za-z0-9_-]{3,}\b",
            r"submission[_ -]?id[:\s#]+([A-Za-z0-9_-]{4,})",
        ]
        found, pattern = portal.extract_submission_id("Success! SUB-000123 accepted", patterns)
        self.assertEqual(found, "SUB-000123")
        self.assertEqual(pattern, patterns[0])

    def test_extracts_labelled_id_group(self) -> None:
        patterns = [r"submission[_ -]?id[:\s#]+([A-Za-z0-9_-]{4,})"]
        found, _ = portal.extract_submission_id("Submission ID: a1b2c3", patterns)
        self.assertEqual(found, "a1b2c3")

    def test_no_match_returns_empty(self) -> None:
        self.assertEqual(portal.extract_submission_id("nothing here", [r"SUB-\d+"]), ("", ""))

    def test_bad_regex_is_skipped(self) -> None:
        found, _ = portal.extract_submission_id("SUB-123", ["([unclosed", r"SUB-\d+"])
        self.assertEqual(found, "SUB-123")

    def test_confirmation_url_patterns(self) -> None:
        cfg = portal.load_selectors()
        patterns = cfg["confirmation_url_patterns"]
        self.assertTrue(
            portal.match_confirmation_url(
                "https://imphnen.dev/hackaton-anti-judol/submission/SUB-123456", patterns
            )
        )
        self.assertEqual(portal.match_confirmation_url("https://imphnen.dev/", patterns), "")

    def test_shipped_patterns_match_the_documented_examples(self) -> None:
        cfg = portal.load_selectors()
        id_patterns = cfg["confirmation_id_patterns"]
        self.assertEqual(portal.extract_submission_id("SUB-000123", id_patterns)[0], "SUB-000123")
        self.assertEqual(
            portal.extract_submission_id("submission_id: 9f3aB", id_patterns)[0], "9f3aB"
        )


# --------------------------------------------------------------------------- #
# 6. profile directory (Gate G6) and selector profile
# --------------------------------------------------------------------------- #


class TestProfileDirAndSelectors(unittest.TestCase):
    def test_default_profile_dir_is_outside_the_repository(self) -> None:
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("SUBMIT_BROWSER_PROFILE", None)
            profile = cdp.default_profile_dir()
            resolved = profile.resolve()
        self.assertFalse(
            str(resolved).startswith(str(REPO_ROOT.resolve()) + os.sep),
            f"default profile {resolved} is inside the repo {REPO_ROOT}",
        )
        self.assertEqual(resolved, Path("~/.cache/hackathon303/browser-profile").expanduser().resolve())

    def test_env_var_overrides_profile_dir(self) -> None:
        with mock.patch.dict(os.environ, {"SUBMIT_BROWSER_PROFILE": "/tmp/custom-profile"}):
            self.assertEqual(cdp.default_profile_dir(), Path("/tmp/custom-profile"))

    def test_driver_uses_outside_repo_profile_by_default(self) -> None:
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("SUBMIT_BROWSER_PROFILE", None)
            drv = portal.CdpPortalDriver(cdp_client=FakeCdpClient(), output_fn=lambda _m: None)
        self.assertFalse(str(drv.profile_dir.resolve()).startswith(str(REPO_ROOT.resolve()) + os.sep))

    def test_driver_accepts_profile_dir_override(self) -> None:
        drv = portal.CdpPortalDriver(
            profile_dir="/tmp/explicit-profile",
            cdp_client=FakeCdpClient(),
            output_fn=lambda _m: None,
        )
        self.assertEqual(drv.profile_dir, Path("/tmp/explicit-profile"))

    def test_shipped_selector_profile_is_valid(self) -> None:
        cfg = portal.load_selectors()
        self.assertEqual(
            cfg["submit_url"], "https://imphnen.dev/hackaton-anti-judol/submit"
        )
        self.assertEqual(
            cfg["update_url_template"],
            "https://imphnen.dev/hackaton-anti-judol/submit?update={portal_submission_id}",
        )
        self.assertEqual(cfg["login_path_fragment"], "/hackaton-anti-judol/masuk")
        for role in portal.ROLES:
            self.assertIn(role, cfg["selectors"])
            self.assertTrue(cfg["selectors"][role], f"{role} has no candidates")
            for candidate in cfg["selectors"][role]:
                self.assertIsInstance(candidate, str)

    def test_load_and_save_roundtrip(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="submit-selectors-"))
        self.addCleanup(_rmtree, tmp)
        target = tmp / "selectors.json"
        cfg = portal.load_selectors()
        portal.save_selectors(target, cfg)
        reloaded = portal.load_selectors(target)
        self.assertEqual(reloaded["submit_url"], cfg["submit_url"])
        self.assertEqual(
            reloaded["selectors"]["seed_domain_input"],
            cfg["selectors"]["seed_domain_input"],
        )

    def test_missing_role_gets_an_empty_list(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="submit-selectors-"))
        self.addCleanup(_rmtree, tmp)
        target = tmp / "selectors.json"
        target.write_text(json.dumps({"submit_url": "https://x.test", "selectors": {}}), encoding="utf-8")
        cfg = portal.load_selectors(target)
        self.assertEqual(cfg["selectors"]["dossier_file_input"], [])

    def test_string_candidate_is_normalised_to_a_list(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="submit-selectors-"))
        self.addCleanup(_rmtree, tmp)
        target = tmp / "selectors.json"
        target.write_text(
            json.dumps({"selectors": {"seed_domain_input": "input[name='x']"}}),
            encoding="utf-8",
        )
        cfg = portal.load_selectors(target)
        self.assertEqual(cfg["selectors"]["seed_domain_input"], ["input[name='x']"])

    def test_browser_resolution_order(self) -> None:
        with tempfile.NamedTemporaryFile() as handle:
            # 1. explicit browser_bin wins over everything else
            with mock.patch.dict(os.environ, {"CHROME": "/env/chrome"}), mock.patch.object(
                cdp.shutil, "which", return_value="/fake/brave-browser"
            ):
                self.assertEqual(cdp.resolve_browser_bin(handle.name), handle.name)

            # 2. $CHROME comes next
            with mock.patch.dict(os.environ, {"CHROME": handle.name}), mock.patch.object(
                cdp.shutil, "which", return_value="/fake/brave-browser"
            ):
                self.assertEqual(cdp.resolve_browser_bin(None), handle.name)

        with mock.patch.dict(os.environ, {}, clear=False), mock.patch.object(
            cdp.shutil, "which", side_effect=lambda name: f"/fake/{name}"
        ), mock.patch.object(cdp.Path, "exists", return_value=True):
            os.environ.pop("CHROME", None)
            self.assertEqual(cdp.resolve_browser_bin(None), "/fake/brave-browser")

        with mock.patch.dict(os.environ, {}, clear=False), mock.patch.object(
            cdp.shutil, "which", side_effect=lambda name: None if name == "brave-browser" else f"/fake/{name}"
        ), mock.patch.object(cdp.Path, "exists", return_value=True):
            os.environ.pop("CHROME", None)
            self.assertEqual(cdp.resolve_browser_bin(None), "/fake/google-chrome")

        playwright = Path("~/.cache/ms-playwright/chromium-1254/chrome-linux64/chrome").expanduser()

        def only_playwright(self: Path) -> bool:  # a plain function binds as a descriptor
            return str(self) == str(playwright)

        with mock.patch.dict(os.environ, {}, clear=False), mock.patch.object(
            cdp.shutil, "which", return_value=None
        ), mock.patch.object(cdp.Path, "exists", only_playwright):
            os.environ.pop("CHROME", None)
            self.assertEqual(cdp.resolve_browser_bin(None), str(playwright))

        with mock.patch.dict(os.environ, {}, clear=False), mock.patch.object(
            cdp.shutil, "which", return_value=None
        ), mock.patch.object(cdp.Path, "exists", return_value=False):
            os.environ.pop("CHROME", None)
            with self.assertRaises(FileNotFoundError):
                cdp.resolve_browser_bin(None)

    def test_find_free_port_is_usable(self) -> None:
        port = cdp.find_free_port()
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.bind(("127.0.0.1", port))  # must not raise


class TestLauncherAttachment(unittest.TestCase):
    def test_attaches_to_an_already_answering_port(self) -> None:
        launcher = cdp.BrowserLauncher(cdp_port=9333, profile_dir="/tmp/p")
        with mock.patch.object(cdp, "_port_responds", return_value=True), mock.patch.object(
            cdp.subprocess, "Popen"
        ) as popen:
            launcher.start()
        self.assertFalse(launcher.spawned)
        self.assertEqual(launcher.port, 9333)
        popen.assert_not_called()

    def test_close_never_kills_an_attached_browser(self) -> None:
        launcher = cdp.BrowserLauncher(cdp_port=9333, profile_dir="/tmp/p")
        with mock.patch.object(cdp, "_port_responds", return_value=True):
            launcher.start()
        fake_process = mock.MagicMock()
        launcher.process = fake_process
        launcher.close()
        fake_process.terminate.assert_not_called()
        fake_process.kill.assert_not_called()

    def test_close_terminates_a_spawned_browser(self) -> None:
        launcher = cdp.BrowserLauncher(profile_dir="/tmp/p")
        process = mock.MagicMock()
        process.poll.return_value = None
        launcher.spawned = True
        launcher.process = process

        launcher.close()

        process.terminate.assert_called_once()
        process.kill.assert_not_called()
        self.assertIsNone(launcher.process)

    def test_close_kills_when_terminate_times_out(self) -> None:
        launcher = cdp.BrowserLauncher(profile_dir="/tmp/p")
        process = mock.MagicMock()
        process.poll.return_value = None
        process.wait.side_effect = [cdp.subprocess.TimeoutExpired("chrome", 5), 0]
        launcher.spawned = True
        launcher.process = process

        launcher.close()

        process.terminate.assert_called_once()
        process.kill.assert_called_once()


if __name__ == "__main__":
    unittest.main(verbosity=2)
