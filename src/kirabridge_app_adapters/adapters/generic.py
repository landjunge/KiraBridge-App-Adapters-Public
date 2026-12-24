"""Command lines, JSON-RPC over local HTTP and OSC. The host declares what is callable."""

from __future__ import annotations

import shutil
import socket
import struct
from collections.abc import Mapping
from dataclasses import dataclass

from ..core import Adapter, Availability, HostError, NotDispatched, Param
from ..transport import LOOPBACK, http_json, require_loopback, run


@dataclass(frozen=True)
class Command:
    """``argv`` items are literals, or ``{name}`` which one parameter fills entirely."""

    argv: tuple[str, ...]
    effect: str
    params: Mapping[str, Param] | None = None


class CommandLineAdapter(Adapter):
    interface = "documented command line"

    def __init__(self, adapter_id: str, executable: str, commands: Mapping[str, Command]):
        super().__init__()
        self.id = adapter_id
        self.executable = executable
        for op_id, command in commands.items():
            self.add(op_id, command.effect, self._handler(command), command.params)

    def _handler(self, command: Command):
        slots = {a[1:-1] for a in command.argv if a.startswith("{") and a.endswith("}")}
        declared = command.params or {}
        if slots != set(declared) or not all(p.required for p in declared.values()):
            raise ValueError("every placeholder needs exactly one required parameter")

        def handle(params, timeout):
            argv = [self.executable]
            for item in command.argv:
                if item[1:-1] in slots and item == f"{{{item[1:-1]}}}":
                    value = str(params[item[1:-1]])
                    if value.startswith("-"):
                        raise NotDispatched("invalid_parameter", "value must not start with '-'")
                    argv.append(value)
                else:
                    argv.append(item)
            return {"output": run(argv, timeout)}

        return handle

    def _probe(self):
        return Availability("available" if shutil.which(self.executable) else "unavailable")


@dataclass(frozen=True)
class RpcMethod:
    method: str
    effect: str
    params: Mapping[str, Param] | None = None


class JsonRpcAdapter(Adapter):
    interface = "JSON-RPC 2.0 over local HTTP"

    def __init__(self, adapter_id: str, endpoint: str, methods: Mapping[str, RpcMethod]):
        super().__init__()
        self.id = adapter_id
        self.endpoint = require_loopback(endpoint, ("http",))
        for op_id, method in methods.items():
            self.add(op_id, method.effect, self._handler(method.method), method.params)

    def _handler(self, method: str):
        def handle(params, timeout):
            body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
            reply = http_json("POST", self.endpoint, timeout, body)
            if not isinstance(reply, dict) or reply.get("id") != 1 or "result" not in reply:
                raise HostError("protocol_error", str(reply))
            return {"result": reply["result"]}

        return handle


def osc_message(address: str, args: list) -> bytes:
    def pad(raw: bytes) -> bytes:
        return raw + b"\0" * (4 - len(raw) % 4)

    tags, payload = ",", b""
    for value in args:
        if isinstance(value, bool):
            tags += "T" if value else "F"
        elif isinstance(value, int) and -(2**31) <= value < 2**31:
            tags += "i"
            payload += struct.pack(">i", value)
        elif isinstance(value, float):
            tags += "f"
            payload += struct.pack(">f", value)
        elif isinstance(value, str) and "\0" not in value:
            tags += "s"
            payload += pad(value.encode())
        else:
            raise NotDispatched("invalid_parameter", "unsupported OSC argument")
    return pad(address.encode()) + pad(tags.encode()) + payload


class OscAdapter(Adapter):
    """UDP has no reply: ``ok`` only means the datagram was sent."""

    interface = "Open Sound Control (UDP)"

    def __init__(self, adapter_id: str, host: str, port: int, addresses: Mapping[str, str]):
        super().__init__()
        if host not in LOOPBACK:
            raise ValueError("loopback only")
        self.id = adapter_id
        self.target = (host, port)
        for op_id, address in addresses.items():
            if not address.startswith("/"):
                raise ValueError("OSC address must start with '/'")
            self.add(op_id, "write", self._handler(address), {"args": Param("array")})

    def _handler(self, address: str):
        def handle(params, timeout):
            message = osc_message(address, params["args"])
            family = socket.AF_INET6 if self.target[0] == "::1" else socket.AF_INET
            with socket.socket(family, socket.SOCK_DGRAM) as sock:
                sock.settimeout(timeout)
                sock.sendto(message, self.target)
            return {"sent_bytes": len(message), "acknowledged": False}

        return handle
