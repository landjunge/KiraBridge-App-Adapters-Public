"""Versioned app interface adapters shared by KiraBridge and App Atlas."""

from .core import (
    Adapter,
    AdapterError,
    Availability,
    HostError,
    NotDispatched,
    Operation,
    Param,
    Result,
    invoke,
    permission,
)

__all__ = [
    "Adapter",
    "AdapterError",
    "Availability",
    "HostError",
    "NotDispatched",
    "Operation",
    "Param",
    "Result",
    "invoke",
    "permission",
]
__version__ = "0.5.0"
