#!/usr/bin/env python3
"""Run headless Speedometer 3.1, JetStream 2.2, and MotionMark 1.3 via CDP WebSocket."""

import argparse
import base64
import functools
import hashlib
import http.server
import json
import os
import pathlib
import socket
import socketserver
import statistics
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):  # noqa: A002
        pass


class ThreadingHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class CdpClient:
    """Minimal stdlib RFC 6455 WebSocket client for Chrome DevTools Protocol."""

    def __init__(self, ws_url: str, timeout: float = 30.0) -> None:
        assert ws_url.startswith("ws://")
        rest = ws_url[5:]
        host_port, path = rest.split("/", 1)
        host, port_s = host_port.split(":")
        self.sock = socket.create_connection((host, int(port_s)), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        req = (
            f"GET /{path} HTTP/1.1\r\n"
            f"Host: {host_port}\r\n"
            f"Upgrade: websocket\r\n"
            f"Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            f"Sec-WebSocket-Version: 13\r\n\r\n"
        )
        self.sock.sendall(req.encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise RuntimeError("WebSocket handshake closed")
            buf += chunk
        if b"101" not in buf.split(b"\r\n", 1)[0]:
            raise RuntimeError(f"WebSocket handshake failed: {buf[:200]!r}")
        self._msg_id = 0

    def _send_frame(self, payload: bytes, opcode: int = 0x1) -> None:
        mask = os.urandom(4)
        header = bytearray([0x80 | opcode])
        n = len(payload)
        if n < 126:
            header.append(0x80 | n)
        elif n < 65536:
            header.append(0x80 | 126)
            header.extend(struct.pack("!H", n))
        else:
            header.append(0x80 | 127)
            header.extend(struct.pack("!Q", n))
        header.extend(mask)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self.sock.sendall(bytes(header) + masked)

    def _recv_exact(self, n: int) -> bytes:
        out = bytearray()
        while len(out) < n:
            chunk = self.sock.recv(n - len(out))
            if not chunk:
                raise EOFError("WebSocket closed")
            out.extend(chunk)
        return bytes(out)

    def _recv_frame(self) -> tuple[int, bytes]:
        b1, b2 = self._recv_exact(2)
        opcode = b1 & 0x0F
        masked = (b2 & 0x80) != 0
        length = b2 & 0x7F
        if length == 126:
            length = struct.unpack("!H", self._recv_exact(2))[0]
        elif length == 127:
            length = struct.unpack("!Q", self._recv_exact(8))[0]
        mask = self._recv_exact(4) if masked else b""
        data = self._recv_exact(length)
        if masked:
            data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
        return opcode, data

    def call(self, method: str, params: dict | None = None) -> dict:
        self._msg_id += 1
        cid = self._msg_id
        self._send_frame(json.dumps({"id": cid, "method": method, "params": params or {}}).encode())
        while True:
            opcode, data = self._recv_frame()
            if opcode == 0x8:
                raise EOFError("WebSocket close frame")
            if opcode == 0x9:
                self._send_frame(data, opcode=0xA)
                continue
            if opcode != 0x1:
                continue
            msg = json.loads(data.decode("utf-8"))
            if msg.get("id") == cid:
                if "error" in msg:
                    raise RuntimeError(f"CDP error for {method}: {msg['error']}")
                return msg.get("result", {})

    def eval_js(self, expr: str) -> object:
        res = self.call(
            "Runtime.evaluate",
            {"expression": expr, "returnByValue": True, "awaitPromise": True},
        )
        if "exceptionDetails" in res:
            raise RuntimeError(f"JS exception: {res['exceptionDetails']}")
        return res.get("result", {}).get("value")

    def close(self) -> None:
        try:
            self.sock.close()
        except Exception:
            pass


def launch_browser(binary: str, port: int, profile_dir: str) -> subprocess.Popen:
    cmd = [
        binary,
        "--headless=new",
        "--no-sandbox",
        "--disable-gpu-sandbox",
        "--use-gl=angle",
        "--use-angle=swiftshader-webgl",
        "--enable-unsafe-swiftshader",
        "--disable-background-networking",
        "--no-first-run",
        f"--remote-debugging-port={port}",
        f"--user-data-dir={profile_dir}",
        "about:blank",
    ]
    return subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def wait_for_cdp(port: int, timeout: float = 25.0) -> str:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=2) as r:
                pages = json.loads(r.read())
                for p in pages:
                    if p.get("type") == "page" and "webSocketDebuggerUrl" in p:
                        return p["webSocketDebuggerUrl"]
        except Exception:
            time.sleep(0.25)
    raise RuntimeError(f"Timed out waiting for CDP on port {port}")


def run_suite_once(binary: str, url: str, suite: str, timeout_s: int = 360) -> float:
    port = free_port()
    with tempfile.TemporaryDirectory(prefix="spaceship-bench-") as tmp:
        proc = launch_browser(binary, port, tmp)
        cdp = None
        try:
            ws = wait_for_cdp(port)
            cdp = CdpClient(ws, timeout=30.0)
            cdp.call("Page.enable")
            cdp.call("Runtime.enable")
            cdp.call("Page.navigate", {"url": url})
            time.sleep(2.5)

            if suite == "speedometer":
                # Works on Speedometer 3.x UI
                cdp.eval_js(
                    """(() => {
                      const btn = document.querySelector('button.start-tests-button, .start-tests-button, #start-tests-button')
                        || [...document.querySelectorAll('button')].find(b => /start/i.test(b.textContent));
                      if (btn) btn.click();
                      else if (window.benchmarkClient && window.benchmarkClient.start) window.benchmarkClient.start();
                    })()"""
                )
                deadline = time.time() + timeout_s
                while time.time() < deadline:
                    val = cdp.eval_js(
                        """(() => {
                          const el = document.querySelector('#result-number, .result-number');
                          if (el && el.textContent && parseFloat(el.textContent) > 0) return parseFloat(el.textContent);
                          return null;
                        })()"""
                    )
                    if isinstance(val, (int, float)) and val > 0:
                        return float(val)
                    time.sleep(1.5)
                raise TimeoutError("Speedometer timed out")

            if suite == "jetstream":
                cdp.eval_js(
                    """(() => {
                      if (typeof JetStream !== 'undefined' && JetStream.start) { JetStream.start(); return; }
                      const btn = document.querySelector('#start-button, a.button, button');
                      if (btn) btn.click();
                    })()"""
                )
                deadline = time.time() + timeout_s
                while time.time() < deadline:
                    val = cdp.eval_js(
                        """(() => {
                          const el = document.querySelector('#result-summary .score, .score');
                          if (el && el.textContent && /\\d/.test(el.textContent)) {
                            const m = el.textContent.match(/([0-9]+(?:\\.[0-9]+)?)/);
                            if (m && document.body.innerText.includes('Restart Test')) return parseFloat(m[1]);
                          }
                          return null;
                        })()"""
                    )
                    if isinstance(val, (int, float)) and val > 0:
                        return float(val)
                    time.sleep(2.0)
                raise TimeoutError("JetStream timed out")

            if suite == "motionmark":
                cdp.eval_js(
                    """(() => {
                      if (window.benchmarkController && window.benchmarkController.startBenchmark) {
                        window.benchmarkController.startBenchmark();
                        return;
                      }
                      const btn = [...document.querySelectorAll('button')].find(b => /run/i.test(b.textContent));
                      if (btn) btn.click();
                    })()"""
                )
                deadline = time.time() + timeout_s
                while time.time() < deadline:
                    val = cdp.eval_js(
                        """(() => {
                          const el = document.querySelector('#results .score, .score-container .score, .results .score');
                          if (el && el.textContent) {
                            const v = parseFloat(el.textContent);
                            if (!Number.isNaN(v) && v > 0) return v;
                          }
                          return null;
                        })()"""
                    )
                    if isinstance(val, (int, float)) and val > 0:
                        return float(val)
                    time.sleep(2.0)
                raise TimeoutError("MotionMark timed out")

            raise ValueError(f"Unknown suite {suite}")
        finally:
            if cdp:
                cdp.close()
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--suites-dir", type=pathlib.Path, required=True, help="Directory with speedometer/, jetstream/, motionmark/")
    ap.add_argument("--target", action="append", required=True, help="name=/path/to/chrome")
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--out-json", type=pathlib.Path, required=True)
    ap.add_argument("--out-md", type=pathlib.Path, required=True)
    args = ap.parse_args()

    targets = []
    for t in args.target:
        name, path = t.split("=", 1)
        targets.append((name, path))

    handler = functools.partial(QuietHandler, directory=str(args.suites_dir))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    suites = [
        ("speedometer", f"http://127.0.0.1:{port}/speedometer/index.html"),
        ("jetstream", f"http://127.0.0.1:{port}/jetstream/index.html"),
        ("motionmark", f"http://127.0.0.1:{port}/motionmark/index.html"),
    ]

    results: dict[str, dict] = {"runs": args.runs, "targets": {}, "suites": {}}
    for suite_name, url in suites:
        suite_dir = args.suites_dir / suite_name
        if not suite_dir.is_dir():
            results["suites"][suite_name] = {"status": "skipped", "reason": f"missing {suite_dir}"}
            continue
        results["suites"][suite_name] = {"status": "ok", "results": {}}
        for name, bin_path in targets:
            scores = []
            errors = []
            for i in range(args.runs):
                try:
                    score = run_suite_once(bin_path, url, suite_name)
                    scores.append(score)
                    print(f"[{suite_name}] {name} run {i + 1}/{args.runs}: {score:.2f}")
                except Exception as exc:
                    errors.append(str(exc))
                    print(f"[{suite_name}] {name} run {i + 1}/{args.runs} FAILED: {exc}", file=sys.stderr)
            results["suites"][suite_name]["results"][name] = {
                "scores": scores,
                "median": statistics.median(scores) if scores else None,
                "errors": errors,
            }

    server.shutdown()
    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_json.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")

    lines = [
        "# Benchmark Results",
        "",
        f"Runs per suite: `{args.runs}` (headless SwiftShader GL where GPU is unavailable on GitHub-hosted runners).",
        "",
        "| Suite | Target | Median Score | All Runs | Status |",
        "|---|---|---:|---|---|",
    ]
    for suite_name, info in results["suites"].items():
        if info["status"] != "ok":
            lines.append(f"| {suite_name} | - | - | - | Skipped ({info['reason']}) |")
            continue
        for tname, tdata in info["results"].items():
            med = f"{tdata['median']:.2f}" if tdata["median"] is not None else "N/A"
            runs_s = ", ".join(f"{x:.2f}" for x in tdata["scores"]) or "-"
            status = "OK" if tdata["scores"] else f"Failed ({'; '.join(tdata['errors'][:1])})"
            lines.append(f"| {suite_name} | {tname} | {med} | {runs_s} | {status} |")
    args.out_md.parent.mkdir(parents=True, exist_ok=True)
    args.out_md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {args.out_json} and {args.out_md}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
