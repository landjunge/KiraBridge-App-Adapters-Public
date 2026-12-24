"""The contract every adapter follows.

Rules enforced here, not per adapter:

* A caller (card) supplies parameters only. Executables, endpoints and scripts come from
  the host or from this library.
* Every operation needs a permission the host grants explicitly.
* ``unavailable`` means nothing was sent, so another route may be tried. A write or execute
  that may have reached the app and did not clearly succeed is ``unknown``: do not retry.
* ``ok`` is the adapter's receipt, not independent proof of the result.
"""

from __future__ import annotations

import os
import sys
import time
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass, field
from typing import Any

EFFECTS = ("read", "write", "execute")
PLATFORMS = ("darwin", "win32", "linux")
DEFAULT_TIMEOUT = 30.0
_TYPES: dict[str, tuple[type, ...]] = {
    "string": (str,),
    "path": (str,),
    "integer": (int,),
    "number": (int, float),
    "boolean": (bool,),
    "array": (list,),
    "object": (dict,),
    "any": (str, int, float, bool, list, dict),
}


class AdapterError(Exception):
    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail[:500]


class NotDispatched(AdapterError):
    """Certainly nothing reached the app."""


class HostError(AdapterError):
    """The app or its interface reported an error, or the outcome is unclear."""


@dataclass(frozen=True)
class Param:
    type: str = "string"
    required: bool = True
    max_length: int = 4096
    choices: tuple[Any, ...] | None = None

    def schema(self) -> dict[str, Any]:
        out: dict[str, Any] = {"type": "string" if self.type == "path" else self.type}
        if self.type == "any":
            del out["type"]
        if self.type in ("string", "path"):
            out["maxLength"] = self.max_length
        if self.type == "path":
            out["description"] = "absolute local path"
        if self.choices:
            out["enum"] = list(self.choices)
        return out

    def check(self, name: str, value: Any) -> None:
        # bool is an int subclass; do not let True pass as a number.
        if not isinstance(value, _TYPES[self.type]) or (
            isinstance(value, bool) and self.type not in ("boolean", "any")
        ):
            raise NotDispatched("invalid_parameter", f"{name}: expected {self.type}")
        if isinstance(value, str):
            if len(value) > self.max_length or "\x00" in value:
                raise NotDispatched("invalid_parameter", f"{name}: too long or contains NUL")
            if self.type == "path" and not os.path.isabs(value):
                raise NotDispatched("invalid_parameter", f"{name}: path must be absolute")
        if self.choices and value not in self.choices:
            raise NotDispatched("invalid_parameter", f"{name}: not an allowed value")


Handler = Callable[[dict[str, Any], float], Any]


@dataclass(frozen=True)
class Operation:
    id: str
    effect: str
    handler: Handler
    params: Mapping[str, Param] = field(default_factory=dict)
    summary: str = ""
    # A separate grant for operations that ``write``/``execute`` must not cover.
    tier: str = ""

    def __post_init__(self) -> None:
        if self.effect not in EFFECTS:
            raise ValueError(f"unknown effect {self.effect!r}")

    def request_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "additionalProperties": False,
            "properties": {k: p.schema() for k, p in self.params.items()},
            "required": [k for k, p in self.params.items() if p.required],
        }

    def validate(self, params: Mapping[str, Any]) -> dict[str, Any]:
        extra = set(params) - set(self.params)
        if extra:
            raise NotDispatched("invalid_parameter", f"unexpected: {sorted(extra)}")
        for name, spec in self.params.items():
            if name in params:
                spec.check(name, params[name])
            elif spec.required:
                raise NotDispatched("invalid_parameter", f"missing: {name}")
        return dict(params)


@dataclass(frozen=True)
class Availability:
    """Whether the interface looks usable here. Not a claim that any app function works."""

    state: str  # available | unavailable | unknown
    detail: str = ""


class Adapter:
    """Subclasses set ``id``, ``interface``, ``platforms`` and register operations."""

    id: str
    interface: str
    version = "1"
    platforms: tuple[str, ...] = PLATFORMS

    def __init__(self) -> None:
        self.operations: dict[str, Operation] = {}

    def add(
        self,
        op_id: str,
        effect: str,
        handler: Handler,
        params: Mapping[str, Param] | None = None,
        summary: str = "",
        tier: str = "",
    ) -> None:
        self.operations[op_id] = Operation(op_id, effect, handler, params or {}, summary, tier)

    def probe(self) -> Availability:
        if sys.platform not in self.platforms:
            return Availability("unavailable", "platform")
        return self._probe()

    def _probe(self) -> Availability:
        return Availability("unknown", "no passive check for this interface")


@dataclass(frozen=True)
class Result:
    status: str  # ok | rejected | unavailable | failed | unknown
    adapter: str
    adapter_version: str
    operation: str
    data: Any = None
    error: str = ""
    detail: str = ""
    duration_ms: int = 0

    @property
    def may_try_alternative(self) -> bool:
        return self.status == "unavailable"


def permission(adapter: Adapter, operation: Operation) -> str:
    return f"app-adapters:{adapter.id}:{operation.tier or operation.effect}"


def invoke(
    adapter: Adapter,
    operation_id: str,
    params: Mapping[str, Any] | None = None,
    *,
    grants: Collection[str],
    timeout: float = DEFAULT_TIMEOUT,
) -> Result:
    """Run one operation once. Never retries."""
    started = time.monotonic()

    def done(status: str, data: Any = None, error: str = "", detail: str = "") -> Result:
        ms = int((time.monotonic() - started) * 1000)
        return Result(
            status, adapter.id, adapter.version, operation_id, data, error, detail, ms
        )

    op = adapter.operations.get(operation_id)
    if op is None:
        return done("rejected", error="unknown_operation")
    if permission(adapter, op) not in grants:
        return done("rejected", error="permission_not_granted", detail=permission(adapter, op))
    try:
        checked = op.validate(params or {})
    except NotDispatched as exc:
        return done("rejected", error=exc.code, detail=exc.detail)
    if sys.platform not in adapter.platforms:
        return done("unavailable", error="platform")

    unclear = "failed" if op.effect == "read" else "unknown"
    try:
        return done("ok", op.handler(checked, timeout))
    except NotDispatched as exc:
        # A wrong or ambiguous target is a stop, not a reason to try another route.
        stop = exc.code in ("invalid_parameter", "target_not_unique", "target_missing")
        status = "rejected" if stop else "unavailable"
        return done(status, error=exc.code, detail=exc.detail)
    except AdapterError as exc:
        return done(unclear, error=exc.code, detail=exc.detail)
    except Exception as exc:  # A bug or library error must not look retry-safe.
        return done(unclear, error="adapter_exception", detail=type(exc).__name__)
