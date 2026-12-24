"""Shared process, HTTP and WebSocket plumbing. No shell, loopback only, no proxies."""

from __future__ import annotations

import atexit
import json
import os
import queue
import subprocess
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Mapping, Sequence
from contextlib import contextmanager
from typing import Any
from urllib.parse import urlsplit

from websockets.exceptions import WebSocketException
from websockets.sync.client import connect

from .core import HostError, NotDispatched

MAX_OUTPUT = 4 * 1024 * 1024
LOOPBACK = ("127.0.0.1", "::1", "localhost")


def run(
    argv: Sequence[str],
    timeout: float,
    *,
    stdin: str | None = None,
    env: Mapping[str, str] | None = None,
) -> str:
    try:
        proc = subprocess.run(
            list(argv),
            input=stdin,
            stdin=subprocess.DEVNULL if stdin is None else None,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env={**os.environ, **env} if env else None,
        )
    except (FileNotFoundError, PermissionError) as exc:
        raise NotDispatched("executable_unavailable", str(argv[0])) from exc
    except subprocess.TimeoutExpired as exc:
        raise HostError("timeout") from exc
    if proc.returncode != 0:
        raise HostError("exit_status", f"{proc.returncode}: {proc.stderr.strip()}")
    if len(proc.stdout) > MAX_OUTPUT:
        raise HostError("output_too_large")
    return proc.stdout


def parse_json(text: str) -> Any:
    try:
        return json.loads(text)
    except ValueError as exc:
        raise HostError("invalid_response", text[:200]) from exc


def require_loopback(url: str, schemes: tuple[str, ...]) -> str:
    parts = urlsplit(url)
    if parts.scheme not in schemes or parts.hostname not in LOOPBACK or parts.username:
        raise ValueError(f"only {'/'.join(schemes)} loopback endpoints are allowed: {url!r}")
    return url


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect)


def http_json(method: str, url: str, timeout: float, body: Any = None) -> Any:
    request = urllib.request.Request(
        url,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
        method=method,
    )
    try:
        with _OPENER.open(request, timeout=timeout) as response:
            raw = response.read(MAX_OUTPUT + 1)
    except urllib.error.HTTPError as exc:
        raise HostError("http_status", str(exc.code)) from exc
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, ConnectionRefusedError):
            raise NotDispatched("endpoint_unavailable") from exc
        raise HostError("connection", str(exc.reason)) from exc
    except (TimeoutError, OSError) as exc:
        raise HostError("connection", type(exc).__name__) from exc
    if len(raw) > MAX_OUTPUT:
        raise HostError("output_too_large")
    return parse_json(raw.decode("utf-8", "replace")) if raw else None


@contextmanager
def websocket(url: str, timeout: float):
    # Newer websockets connect on __enter__, version 15 inside connect(); cover both.
    try:
        connection = connect(url, open_timeout=timeout, proxy=None, max_size=MAX_OUTPUT)
        socket = connection.__enter__()
    except (OSError, WebSocketException, TimeoutError) as exc:
        raise NotDispatched("endpoint_unavailable", type(exc).__name__) from exc
    try:
        yield socket
    except (OSError, WebSocketException, TimeoutError) as exc:
        raise HostError("connection", type(exc).__name__) from exc
    finally:
        connection.__exit__(None, None, None)


def recv_until(socket, match, timeout: float) -> dict:
    """Skip events until ``match(message)`` is true."""
    for _ in range(1000):
        message = parse_json(socket.recv(timeout=timeout))
        if isinstance(message, dict) and match(message):
            return message
    raise HostError("invalid_response", "no matching reply")


class Worker:
    """A long-lived helper process: one ASCII JSON line in, one line out.

    A request is written at most once. If the helper dies or times out afterwards the
    outcome is unclear and the caller decides; only a helper found dead *before* writing is
    replaced silently.
    """

    MAX_REQUESTS = 500  # restart now and then so the helper cannot grow without bound

    def __init__(self, argv: Sequence[str]):
        self.argv = list(argv)
        self._lock = threading.Lock()
        self._process: subprocess.Popen | None = None
        self._lines: queue.Queue = queue.Queue()
        self._served = 0

    def _start(self) -> None:
        try:
            process = subprocess.Popen(self.argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                       stderr=subprocess.DEVNULL)
        except OSError as exc:
            raise NotDispatched("executable_unavailable", self.argv[0]) from exc
        lines: queue.Queue = queue.Queue()

        def read() -> None:
            while line := process.stdout.readline(MAX_OUTPUT + 1):
                lines.put(line)
                if len(line) > MAX_OUTPUT:
                    break
            lines.put(None)
            process.stdout.close()

        threading.Thread(target=read, daemon=True).start()
        self._process, self._lines, self._served = process, lines, 0

    def request(self, payload: object, timeout: float) -> str:
        deadline = time.monotonic() + timeout
        if not self._lock.acquire(timeout=timeout):
            raise NotDispatched("busy")
        try:
            dead = self._process is None or self._process.poll() is not None
            if dead or self._served >= self.MAX_REQUESTS:
                self._stop()
                self._start()
            data = json.dumps(payload).encode("ascii") + b"\n"
            try:
                self._process.stdin.write(data)
                self._process.stdin.flush()
            except OSError as exc:
                self._stop()
                raise HostError("worker_exited") from exc
            self._served += 1
            try:
                line = self._lines.get(timeout=max(deadline - time.monotonic(), 0.001))
            except queue.Empty:
                self._stop()
                raise HostError("timeout") from None
            if line is None or len(line) > MAX_OUTPUT:
                self._stop()
                raise HostError("worker_exited" if line is None else "output_too_large")
            return line.decode("utf-8", "replace")
        finally:
            self._lock.release()

    def _stop(self) -> None:
        process, self._process = self._process, None
        if process is None:
            return
        try:
            process.stdin.close()
            process.wait(0.5)
        except (OSError, subprocess.TimeoutExpired):
            process.kill()
            process.wait()

    def close(self) -> None:
        with self._lock:
            self._stop()


_WORKERS: dict[tuple, Worker] = {}
_WORKERS_LOCK = threading.Lock()


def worker(key: str, argv: Sequence[str]) -> Worker:
    """One shared helper per key, so a slow app does not block the others."""
    with _WORKERS_LOCK:
        found = _WORKERS.get((key, *argv))
        if found is None:
            found = _WORKERS[(key, *argv)] = Worker(argv)
        return found


@atexit.register
def close_workers() -> None:
    with _WORKERS_LOCK:
        for found in _WORKERS.values():
            found.close()
        _WORKERS.clear()
