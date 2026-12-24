"""Audacity mod-script-pipe, OBS WebSocket 5 and LibreOffice UNO."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import select
import sys
import threading
import time
import uuid

from ..core import Adapter, Availability, HostError, NotDispatched, Param
from ..transport import MAX_OUTPUT, recv_until, require_loopback, websocket


class AudacityAdapter(Adapter):
    """The user enables mod-script-pipe in Audacity. Local pipes only."""

    id = "audio.audacity"
    interface = "Audacity mod-script-pipe"

    def __init__(self, to_pipe: str | None = None, from_pipe: str | None = None):
        super().__init__()
        if sys.platform == "win32":
            self.to_pipe = to_pipe or r"\\.\pipe\ToSrvPipe"
            self.from_pipe = from_pipe or r"\\.\pipe\FromSrvPipe"
        else:
            base = "/tmp/audacity_script_pipe"
            self.to_pipe = to_pipe or f"{base}.to.{os.getuid()}"
            self.from_pipe = from_pipe or f"{base}.from.{os.getuid()}"
        self._lock = threading.Lock()
        self.add("tracks", "read", lambda p, t: self._command("GetInfo: Type=Tracks", t))
        self.add("import_audio", "write", self._file("Import2"), {"path": Param("path")})
        self.add("export_audio", "write", self._file("Export2"), {"path": Param("path")})

    def _file(self, command):
        def handle(params, timeout):
            path = params["path"]
            # A backslash separates directories only on Windows.
            forbidden = '"\r\n' if sys.platform == "win32" else '"\r\n\\'
            if any(c in path for c in forbidden):
                raise NotDispatched("invalid_parameter", "unsupported character in path")
            return self._command(f'{command}: Filename="{path.replace(chr(92), "/")}"', timeout)

        return handle

    def _exchange(self, line: str, timeout: float) -> str:
        if sys.platform == "win32":
            return self._exchange_windows(line, timeout)
        try:
            # Non-blocking open fails at once if Audacity is not reading.
            writer = os.open(self.to_pipe, os.O_WRONLY | os.O_NONBLOCK)
        except OSError as exc:
            raise NotDispatched("pipe_unavailable") from exc
        try:
            try:
                reader = os.open(self.from_pipe, os.O_RDONLY | os.O_NONBLOCK)
            except OSError as exc:
                raise NotDispatched("pipe_unavailable") from exc
            try:
                os.write(writer, (line + "\n").encode())
                data, deadline = b"", time.monotonic() + timeout
                # A reply ends with "BatchCommand finished: ..." and an empty line.
                while not (b"BatchCommand finished" in data and data.endswith(b"\n\n")):
                    left = deadline - time.monotonic()
                    if left <= 0 or len(data) > MAX_OUTPUT:
                        raise HostError("timeout" if left <= 0 else "output_too_large")
                    if select.select([reader], [], [], min(left, 0.1))[0]:
                        chunk = os.read(reader, 65536)
                        if not chunk:
                            time.sleep(0.01)
                        data += chunk
                return data.decode("utf-8", "replace")
            finally:
                os.close(reader)
        finally:
            os.close(writer)

    def _exchange_windows(self, line: str, timeout: float) -> str:
        box: dict = {}

        def work():
            try:
                with open(self.to_pipe, "w", encoding="utf-8") as to_pipe:
                    with open(self.from_pipe, encoding="utf-8") as from_pipe:
                        box["sent"] = True
                        to_pipe.write(line + "\r\n\0")
                        to_pipe.flush()
                        reply = ""
                        while not ("BatchCommand finished" in reply and reply.endswith("\n\n")):
                            part = from_pipe.readline()
                            if not part:
                                break
                            reply += part
                        box["reply"] = reply
            except OSError as exc:
                box["error"] = exc

        thread = threading.Thread(target=work, daemon=True)
        thread.start()
        thread.join(timeout)
        if "reply" in box:
            return box["reply"]
        if not box.get("sent") and "error" in box:
            raise NotDispatched("pipe_unavailable")
        raise HostError("timeout")

    def _command(self, line: str, timeout: float) -> dict:
        if not self._lock.acquire(timeout=timeout):
            raise NotDispatched("busy")
        try:
            reply = self._exchange(line, timeout)
        finally:
            self._lock.release()
        body, _, status = reply.rpartition("BatchCommand finished:")
        if status.strip() != "OK":
            raise HostError("command_failed", body.strip() or status.strip())
        return {"reply": body.strip()}

    def _probe(self):
        found = os.path.exists(self.to_pipe)
        return Availability("available" if found else "unavailable", "pipe presence only")


class OBSAdapter(Adapter):
    id = "video.obs"
    interface = "obs-websocket 5"

    def __init__(self, endpoint: str = "ws://127.0.0.1:4455", password: str = ""):
        super().__init__()
        self.endpoint = require_loopback(endpoint, ("ws",))
        self._password = password
        self.add("version", "read", lambda p, t: self._request("GetVersion", {}, t))
        self.add("scenes", "read", lambda p, t: self._request("GetSceneList", {}, t))
        self.add("set_scene", "write",
                 lambda p, t: self._request("SetCurrentProgramScene",
                                            {"sceneName": p["scene"]}, t),
                 {"scene": Param()})

    def _auth(self, challenge: str, salt: str) -> str:
        secret = base64.b64encode(hashlib.sha256((self._password + salt).encode()).digest())
        return base64.b64encode(hashlib.sha256(secret + challenge.encode()).digest()).decode()

    def _request(self, kind: str, data: dict, timeout: float) -> dict:
        request_id = uuid.uuid4().hex
        with websocket(self.endpoint, timeout) as socket:
            try:
                hello = recv_until(socket, lambda m: m.get("op") == 0, timeout)["d"]
                identify = {"rpcVersion": 1, "eventSubscriptions": 0}
                if auth := hello.get("authentication"):
                    identify["authentication"] = self._auth(auth["challenge"], auth["salt"])
                socket.send(json.dumps({"op": 1, "d": identify}))
                recv_until(socket, lambda m: m.get("op") == 2, timeout)
            except Exception as exc:  # Handshake failed: the request was never sent.
                raise NotDispatched("handshake_failed", type(exc).__name__) from exc
            socket.send(json.dumps(
                {"op": 6, "d": {"requestType": kind, "requestId": request_id,
                                "requestData": data}}))
            reply = recv_until(
                socket,
                lambda m: m.get("op") == 7 and m["d"].get("requestId") == request_id,
                timeout,
            )["d"]
        if not reply.get("requestStatus", {}).get("result"):
            raise HostError("request_failed", str(reply.get("requestStatus")))
        return reply.get("responseData") or {}


class LibreOfficeAdapter(Adapter):
    """Attaches to a soffice the host started with a local pipe ``--accept`` option."""

    id = "office.libreoffice"
    interface = "LibreOffice UNO"

    def __init__(self, pipe_name: str = "kirabridge", uno=None):
        super().__init__()
        if not pipe_name.isalnum():
            raise ValueError("pipe_name must be alphanumeric")
        self.pipe_name = pipe_name
        self._uno = uno
        self.add("documents", "read", self._documents)

    def _load(self):
        if self._uno is None:
            try:
                import uno  # type: ignore[import-not-found]
            except ImportError as exc:
                raise NotDispatched("dependency_missing", "Python with the uno module") from exc
            self._uno = uno
        return self._uno

    def _documents(self, params, timeout):
        local = self._load().getComponentContext()
        resolver = local.ServiceManager.createInstanceWithContext(
            "com.sun.star.bridge.UnoUrlResolver", local)
        try:
            context = resolver.resolve(
                f"uno:pipe,name={self.pipe_name};urp;StarOffice.ComponentContext")
        except Exception as exc:
            raise NotDispatched("endpoint_unavailable", type(exc).__name__) from exc
        desktop = context.ServiceManager.createInstanceWithContext(
            "com.sun.star.frame.Desktop", context)
        components = desktop.getComponents().createEnumeration()
        urls = []
        while components.hasMoreElements():
            urls.append(getattr(components.nextElement(), "URL", ""))
        return {"documents": urls}

    def _probe(self):
        try:
            self._load()
        except NotDispatched as exc:
            return Availability("unavailable", exc.code)
        return Availability("unknown", "running instance not checked")
