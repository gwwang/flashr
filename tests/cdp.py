#!/usr/bin/env python3
"""Minimal Chrome DevTools Protocol driver for viewport-sensitive checks.

Why this exists: headless Chrome clamps --window-size to a 500px
minimum (verified on Chrome 132 and 158, both headless modes), so a
true 375px phone-width viewport cannot be reached with launch flags.
Viewport size can only be set through the DevTools protocol:

    Emulation.setDeviceMetricsOverride {width, height, ...}

This module implements just enough of the protocol to do that, with
the Python standard library only (the whole suite is stdlib-only; see
tests/README.md). The scope is deliberately tiny:

  1. launch a headless Chrome with a remote debugging port,
  2. attach to its page target over a hand-rolled RFC 6455 WebSocket,
  3. override the device metrics (viewport width/height),
  4. navigate to a file:// page and wait for it to settle,
  5. evaluate one expression and return its value as text.

Usage:

    from cdp import run_page

    text = run_page("/path/to/page.html", width=375, height=667,
                    profile_dir="/tmp/fresh-profile", chrome=CHROME,
                    expression="document.getElementById('test-results').textContent",
                    wait_for="document.getElementById('test-results') !== null")

run_page() blocks until the evaluated value is back (or raises), and
the Chrome process is always terminated before it returns. Events
arriving on the wire (no matching command id) are buffered on the
session but otherwise ignored — this helper does not subscribe to any
CDP domains of its own.
"""
import base64
import json
import os
import re
import socket
import struct
import subprocess
import time
import urllib.request


def _free_port():
    """A port nobody is listening on right now (tiny race, fine locally)."""
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class _WebSocket:
    """Bare RFC 6455 client: text messages both ways, client frames
    masked (as the spec requires), fragmentation reassembled, pings
    answered. No extensions are negotiated, so there is no compression
    framing to worry about."""

    def __init__(self, host, port, path, timeout=30):
        self.sock = socket.create_connection((host, port), timeout=timeout)
        self.buf = b""
        self._frag = b""
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall((
            "GET " + path + " HTTP/1.1\r\n"
            "Host: " + host + ":" + str(port) + "\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            "Sec-WebSocket-Key: " + key + "\r\n"
            "Sec-WebSocket-Version: 13\r\n"
            "\r\n").encode())
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise ConnectionError("WebSocket handshake: connection closed")
            head += chunk
        header_blob, _, rest = head.partition(b"\r\n\r\n")
        status_line = header_blob.split(b"\r\n", 1)[0]
        if not status_line.startswith(b"HTTP/1.1 101"):
            raise ConnectionError("WebSocket handshake failed: " + repr(status_line))
        self.buf = rest  # bytes after the header are already frame data

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass

    def _recv_exact(self, n):
        while len(self.buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise ConnectionError("connection closed mid-frame")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def _send_frame(self, opcode, payload):
        n = len(payload)
        header = bytearray([0x80 | opcode])
        if n < 126:
            header.append(0x80 | n)
        elif n < 1 << 16:
            header.append(0x80 | 126)
            header += struct.pack(">H", n)
        else:
            header.append(0x80 | 127)
            header += struct.pack(">Q", n)
        mask = os.urandom(4)
        header += mask
        masked = bytes(b ^ mask[i & 3] for i, b in enumerate(payload))
        self.sock.sendall(bytes(header) + masked)

    def send_text(self, text):
        self._send_frame(0x1, text.encode("utf-8"))

    def recv_text(self):
        """Next complete text message. Server frames are unmasked;
        control frames (ping/pong) are handled and skipped."""
        while True:
            b1, b2 = self._recv_exact(2)
            fin, opcode = b1 & 0x80, b1 & 0x0F
            length = b2 & 0x7F
            if length == 126:
                length = struct.unpack(">H", self._recv_exact(2))[0]
            elif length == 127:
                length = struct.unpack(">Q", self._recv_exact(8))[0]
            mask_key = self._recv_exact(4) if (b2 & 0x80) else None
            payload = self._recv_exact(length) if length else b""
            if mask_key:
                payload = bytes(b ^ mask_key[i & 3] for i, b in enumerate(payload))
            if opcode == 0x8:  # close
                raise ConnectionError("server closed the WebSocket")
            if opcode == 0x9:  # ping -> pong
                self._send_frame(0xA, payload)
                continue
            if opcode == 0xA:  # pong — nothing to do
                continue
            if opcode in (0x0, 0x1):  # continuation / text
                self._frag += payload
                if fin:
                    msg, self._frag = self._frag, b""
                    return msg.decode("utf-8")


class _Session:
    """Synchronous request/response over the WebSocket. Messages whose
    id doesn't match the pending command are events; they are buffered
    (never subscribed to, but kept for future use) and skipped."""

    def __init__(self, ws):
        self.ws = ws
        self.events = []
        self._next_id = 0

    def command(self, method, params=None, timeout=30):
        self._next_id += 1
        mid = self._next_id
        self.ws.send_text(json.dumps(
            {"id": mid, "method": method, "params": params or {}}))
        deadline = time.time() + timeout
        while time.time() < deadline:
            msg = json.loads(self.ws.recv_text())
            if msg.get("id") == mid:
                if "error" in msg:
                    raise RuntimeError(method + " failed: " + json.dumps(msg["error"]))
                return msg.get("result", {})
            self.events.append(msg)
        raise TimeoutError(method + ": no response within " + str(timeout) + "s")


def _split_ws_url(url):
    m = re.match(r"ws://([^:/]+):(\d+)(/\S*)", url)
    if not m:
        raise ValueError("bad webSocketDebuggerUrl: " + url)
    return m.group(1), int(m.group(2)), m.group(3)


def _wait_for_debugger(port, timeout):
    """Poll the DevTools HTTP endpoint until a page target exists;
    return its webSocketDebuggerUrl."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(
                    "http://127.0.0.1:" + str(port) + "/json", timeout=2) as resp:
                targets = json.loads(resp.read().decode())
            pages = [t for t in targets if t.get("type") == "page"]
            if pages and pages[0].get("webSocketDebuggerUrl"):
                return pages[0]["webSocketDebuggerUrl"]
        except Exception:
            pass  # Chrome not up yet (or a transient HTTP error) — keep polling
        time.sleep(0.2)
    raise TimeoutError("DevTools endpoint never came up on port " + str(port))


def run_page(page_path, width, height, profile_dir, chrome,
             expression="document.body.innerText",
             wait_for="document.readyState === 'complete'",
             settle_timeout=60, extra_chrome_args=()):
    """Drive headless Chrome at a (width x height) CSS-pixel viewport:
    override device metrics, navigate to page_path (a local file), poll
    until wait_for evaluates truthy, then evaluate expression and
    return its value as text. The Chrome process is terminated before
    returning, even on failure."""
    port = _free_port()
    args = [chrome, "--headless", "--disable-gpu", "--no-first-run",
            "--no-default-browser-check",
            "--user-data-dir=" + profile_dir,
            "--remote-debugging-port=" + str(port),
            "about:blank"]
    args.extend(extra_chrome_args)
    proc = subprocess.Popen(args, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL)
    try:
        ws_url = _wait_for_debugger(port, timeout=20)
        ws = _WebSocket(*_split_ws_url(ws_url))
        try:
            sess = _Session(ws)
            sess.command("Emulation.setDeviceMetricsOverride", {
                "width": width, "height": height,
                "deviceScaleFactor": 1, "mobile": False})
            sess.command("Page.navigate", {"url": "file://" + page_path})
            deadline = time.time() + settle_timeout
            while time.time() < deadline:
                result = sess.command("Runtime.evaluate", {
                    "expression": wait_for, "returnByValue": True})
                if result.get("result", {}).get("value"):
                    break
                time.sleep(0.1)
            else:
                raise TimeoutError("wait_for never became truthy: " + wait_for)
            result = sess.command("Runtime.evaluate", {
                "expression": expression, "returnByValue": True})
            if "exceptionDetails" in result:
                raise RuntimeError("evaluation threw: " +
                                   json.dumps(result["exceptionDetails"])[:400])
            value = result.get("result", {}).get("value")
            if value is None:
                raise RuntimeError("evaluation returned no value: " + json.dumps(result)[:400])
            return str(value)
        finally:
            ws.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()