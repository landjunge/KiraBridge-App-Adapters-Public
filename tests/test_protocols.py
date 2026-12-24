"""Against local fake peers: proves our side of the protocol, not any real app."""

import base64
import hashlib
import json
import os
import socket
import sys
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from websockets.sync.server import serve

from kirabridge_app_adapters import invoke, permission
from kirabridge_app_adapters.adapters.browser import BiDiAdapter, CDPAdapter, WebDriverAdapter
from kirabridge_app_adapters.adapters.generic import JsonRpcAdapter, OscAdapter, RpcMethod
from kirabridge_app_adapters.adapters.media import AudacityAdapter, OBSAdapter


def call(adapter, op, params=None, timeout=3):
    grants = {permission(adapter, adapter.operations[op])}
    return invoke(adapter, op, params, grants=grants, timeout=timeout)


@contextmanager
def http_server(reply, seen):
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length", 0))
            seen.append((self.command, self.path, json.loads(self.rfile.read(length) or b"null")))
            body = json.dumps(reply).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        do_GET = do_POST

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()


@contextmanager
def ws_server(handler):
    with serve(handler, "127.0.0.1", 0) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        yield f"ws://127.0.0.1:{server.socket.getsockname()[1]}"
        server.shutdown()


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.mark.parametrize(
    "factory",
    [lambda: WebDriverAdapter("http://example.com:4444"),
     lambda: CDPAdapter("ws://10.0.0.1/x"),
     lambda: OBSAdapter("ws://user@127.0.0.1:4455")],
)
def test_only_loopback_endpoints(factory):
    with pytest.raises(ValueError):
        factory()


def test_webdriver_navigate():
    seen = []
    with http_server({"value": None}, seen) as url:
        adapter = WebDriverAdapter(url)
        params = {"session_id": "abc", "url": "https://example.org/"}
        assert call(adapter, "navigate", params).status == "ok"
        assert call(adapter, "navigate", {**params, "url": "file:///etc/passwd"}).status == (
            "rejected")
        assert call(adapter, "navigate", {**params, "session_id": "../x"}).status == "rejected"
    assert seen == [("POST", "/session/abc/url", {"url": "https://example.org/"})]


def test_refused_connection_allows_alternative():
    adapter = WebDriverAdapter(f"http://127.0.0.1:{free_port()}")
    result = call(adapter, "navigate", {"session_id": "a", "url": "https://example.org/"})
    assert result.status == "unavailable"


def test_json_rpc():
    seen = []
    with http_server({"jsonrpc": "2.0", "id": 1, "result": 7}, seen) as url:
        adapter = JsonRpcAdapter("test.rpc", url, {"ping": RpcMethod("ping", "read")})
        assert call(adapter, "ping").data == {"result": 7}
    assert seen[0][2]["method"] == "ping"


@pytest.mark.parametrize("cls", [BiDiAdapter, CDPAdapter])
def test_rpc_over_websocket_skips_events(cls):
    def handler(ws):
        request = json.loads(ws.recv())
        ws.send(json.dumps({"method": "some.event"}))
        ws.send(json.dumps({"id": request["id"], "result": {"method": request["method"]}}))

    with ws_server(handler) as url:
        op = "tree" if cls is BiDiAdapter else "version"
        assert call(cls(url), op).status == "ok"


def test_lost_reply_after_send_is_unknown_and_sent_once():
    received = []

    def handler(ws):
        received.append(ws.recv())
        ws.close()

    with ws_server(handler) as url:
        result = call(CDPAdapter(url), "navigate", {"url": "https://example.org/"})
    assert (result.status, len(received)) == ("unknown", 1)


@pytest.mark.parametrize(("password", "status"), [("secret", "ok"), ("wrong", "unavailable")])
def test_obs_authentication(password, status):
    def digest(text):
        return base64.b64encode(hashlib.sha256(text.encode()).digest()).decode()

    def handler(ws):
        ws.send(json.dumps({"op": 0, "d": {"authentication": {"challenge": "c", "salt": "s"}}}))
        identify = json.loads(ws.recv())
        if identify["d"]["authentication"] != digest(digest("secret" + "s") + "c"):
            return ws.close(4009)
        ws.send(json.dumps({"op": 2, "d": {}}))
        request = json.loads(ws.recv())["d"]
        ws.send(json.dumps({"op": 7, "d": {"requestId": request["requestId"],
                                           "requestStatus": {"result": True},
                                           "responseData": {"obsVersion": "31"}}}))

    with ws_server(handler) as url:
        assert call(OBSAdapter(url, password), "version").status == status


def test_osc_datagram():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(("127.0.0.1", 0))
        sock.settimeout(2)
        adapter = OscAdapter("test.osc", "127.0.0.1", sock.getsockname()[1], {"fader": "/fader"})
        assert call(adapter, "fader", {"args": [1, 0.5, "a"]}).data["acknowledged"] is False
        assert sock.recv(1024) == (b"/fader\0\0,ifs\0\0\0\0\0\0\0\x01?\0\0\0a\0\0\0")


posix = pytest.mark.skipif(sys.platform == "win32", reason="FIFO test")


@posix
@pytest.mark.parametrize(("finished", "status"), [("OK", "ok"), ("Failed!", "unknown")])
def test_audacity_pipe(tmp_path, finished, status):
    to_pipe, from_pipe = str(tmp_path / "to"), str(tmp_path / "from")
    os.mkfifo(to_pipe)
    os.mkfifo(from_pipe)
    # The peer holds its read end open before the adapter connects, like Audacity does.
    read_fd = os.open(to_pipe, os.O_RDONLY | os.O_NONBLOCK)
    os.set_blocking(read_fd, True)
    seen = []

    def peer():
        with open(from_pipe, "w") as out:
            with os.fdopen(read_fd) as inp:
                seen.append(inp.readline())
                out.write(f"BatchCommand finished: {finished}\n\n")

    thread = threading.Thread(target=peer, daemon=True)
    thread.start()
    result = call(AudacityAdapter(to_pipe, from_pipe), "import_audio", {"path": "/tmp/a b.wav"})
    thread.join(2)
    assert result.status == status
    assert seen == ['Import2: Filename="/tmp/a b.wav"\n']


@posix
def test_audacity_absent_and_injection(tmp_path):
    adapter = AudacityAdapter(str(tmp_path / "no"), str(tmp_path / "no2"))
    assert call(adapter, "tracks").status == "unavailable"
    assert call(adapter, "import_audio", {"path": '/a" Evil="1'}).status == "rejected"
