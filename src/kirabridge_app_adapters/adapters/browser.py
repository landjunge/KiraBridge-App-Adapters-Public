"""WebDriver (classic), WebDriver BiDi and the Chrome DevTools Protocol."""

from __future__ import annotations

import re
from urllib.parse import urlsplit

from ..core import Adapter, HostError, NotDispatched, Param
from ..transport import http_json, recv_until, require_loopback, websocket

_ID = re.compile(r"[A-Za-z0-9._-]+")


def _web_url(value: str) -> str:
    if urlsplit(value).scheme not in ("http", "https"):
        raise NotDispatched("invalid_parameter", "only http(s) URLs")
    return value


class WebDriverAdapter(Adapter):
    """Attaches to sessions the host created; it never starts a browser or driver."""

    id = "browser.webdriver"
    interface = "W3C WebDriver"

    def __init__(self, endpoint: str):
        super().__init__()
        self.endpoint = require_loopback(endpoint, ("http",)).rstrip("/")
        session = {"session_id": Param(max_length=128)}
        self.add("status", "read", lambda p, t: self._request("GET", "/status", t))
        self.add("url", "read",
                 lambda p, t: self._request("GET", self._session(p) + "/url", t), session)
        self.add("navigate", "execute", self._navigate, {**session, "url": Param()})

    def _session(self, params) -> str:
        if not _ID.fullmatch(params["session_id"]):
            raise NotDispatched("invalid_parameter", "session_id")
        return f"/session/{params['session_id']}"

    def _request(self, method, path, timeout, body=None):
        reply = http_json(method, self.endpoint + path, timeout, body)
        if not isinstance(reply, dict) or "value" not in reply:
            raise HostError("invalid_response")
        return {"value": reply["value"]}

    def _navigate(self, params, timeout):
        body = {"url": _web_url(params["url"])}
        return self._request("POST", self._session(params) + "/url", timeout, body)


class _RpcSocketAdapter(Adapter):
    """One command per connection: send ``{id, method, params}``, await the same id."""

    def __init__(self, endpoint: str):
        super().__init__()
        self.endpoint = require_loopback(endpoint, ("ws",))

    def command(self, method: str, params: dict, timeout: float) -> dict:
        import json

        with websocket(self.endpoint, timeout) as socket:
            socket.send(json.dumps({"id": 1, "method": method, "params": params}))
            reply = recv_until(socket, lambda m: m.get("id") == 1, timeout)
        if "error" in reply or reply.get("type") == "error":
            raise HostError("protocol_error", str(reply.get("error")))
        return reply.get("result", {})


class BiDiAdapter(_RpcSocketAdapter):
    """Endpoint is the session's ``webSocketUrl``."""

    id = "browser.bidi"
    interface = "WebDriver BiDi"

    def __init__(self, endpoint: str):
        super().__init__(endpoint)
        self.add("tree", "read",
                 lambda p, t: self.command("browsingContext.getTree", {}, t))
        self.add("navigate", "execute", self._navigate,
                 {"context": Param(max_length=128), "url": Param()})

    def _navigate(self, params, timeout):
        args = {"context": params["context"], "url": _web_url(params["url"]), "wait": "complete"}
        return self.command("browsingContext.navigate", args, timeout)


class CDPAdapter(_RpcSocketAdapter):
    """Endpoint is a page target's ``webSocketDebuggerUrl``. Protocol varies by Chromium."""

    id = "browser.cdp"
    interface = "Chrome DevTools Protocol"

    def __init__(self, endpoint: str):
        super().__init__(endpoint)
        self.add("version", "read", lambda p, t: self.command("Browser.getVersion", {}, t))
        self.add("navigate", "execute", self._navigate, {"url": Param()})

    def _navigate(self, params, timeout):
        result = self.command("Page.navigate", {"url": _web_url(params["url"])}, timeout)
        if result.get("errorText"):
            raise HostError("navigation_failed", result["errorText"])
        return result
