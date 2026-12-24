"""Fingerprint of the code that carries out an adapter's calls, to bind receipts to it.

It covers this library only: a consumer's own translation code and the target app's version
(see ``installs``/``interfaces``) are bound separately.
"""

from __future__ import annotations

import hashlib
import sys
from functools import lru_cache
from pathlib import Path

from .core import Adapter

_ROOT = Path(__file__).parent
# Every call passes through these.
_COMMON = ("core.py", "transport.py")
# Files a module needs besides its own source.
_NEEDS = {
    "adapters/apple_events.py": ("adapters/apple_driver.js", "sdef.py"),
    "adapters/macos.py": ("sdef.py",),
    "adapters/photos.py": ("photos_helper/main.swift", "photos_helper/Info.plist",
                           "photos_helper/helper.entitlements"),
    "adapters/system.py": ("installs.py", "interfaces.py", "sdef.py"),
}


@lru_cache(maxsize=None)
def _digest(relative: str) -> str:
    # The same checkout must give the same value on Windows.
    data = (_ROOT / relative).read_bytes().replace(b"\r\n", b"\n")
    return hashlib.sha256(data).hexdigest()


def execution_fingerprint(adapter: Adapter) -> dict:
    """``{"fingerprint", "version", "files"}`` for one adapter instance."""
    from . import __version__

    files = set(_COMMON)
    for cls in type(adapter).__mro__:
        source = getattr(sys.modules.get(cls.__module__), "__file__", None)
        if source and Path(source).is_relative_to(_ROOT):
            relative = Path(source).relative_to(_ROOT).as_posix()
            files.add(relative)
            files.update(_NEEDS.get(relative, ()))
    digests = {name: _digest(name) for name in sorted(files)}
    combined = hashlib.sha256(
        "".join(f"{name}:{digest}\n" for name, digest in digests.items()).encode()).hexdigest()
    return {"fingerprint": combined, "version": __version__, "files": digests}
