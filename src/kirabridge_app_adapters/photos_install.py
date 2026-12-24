"""Put the PhotoKit helper of ``macos.photos`` on a Mac, and say what is still missing.

Every Mac builds and signs its own copy with an identity of its own. Nothing here touches the
Photos permission: no database edits, no removed quarantine flags, no prompt. ``check`` only
reports; ``install`` only builds; the user answers macOS after ``request_access``.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from . import __version__
from .adapters.photos import APP_NAME, PhotosAdapter, build_helper, source_hash
from .core import invoke, permission

DEFAULT_DIR = Path.home() / "Library/Application Support/KiraBridge App Adapters"
MIN_MACOS = 13
# Certificates whose signature stays the same from one build to the next.
_KINDS = ("Developer ID Application", "Apple Development")
_IDENTITY = re.compile(r'^\s*\d+\) ([0-9A-F]{40}) "(.*)"\s*$')


class Refused(Exception):
    def __init__(self, reason: str, detail: str = ""):
        super().__init__(f"{reason}: {detail}" if detail else reason)
        self.reason, self.detail = reason, detail


def _cmd(*argv: str) -> tuple[int, str]:
    try:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return 127, ""
    return done.returncode, done.stdout + done.stderr


def identities() -> list[dict]:
    """Usable signing identities. Certificate names carry a person's address: left out."""
    code, out = _cmd("/usr/bin/security", "find-identity", "-v", "-p", "codesigning")
    found = {}
    for line in out.splitlines() if code == 0 else []:
        match = _IDENTITY.match(line)
        kind = match and next((k for k in _KINDS if match[2].startswith(k + ":")), None)
        if kind:
            found[match[1]] = kind
    return [{"sha1": sha1, "kind": kind} for sha1, kind in found.items()]


def has_swift() -> bool:
    # ``xcode-select -p`` first: ``xcrun`` without tools would open an install dialog.
    return (_cmd("/usr/bin/xcode-select", "-p")[0] == 0
            and _cmd("/usr/bin/xcrun", "--find", "swiftc")[0] == 0)


def macos_major() -> int:
    return int(platform.mac_ver()[0].split(".")[0] or 0)


def requirement(app: Path) -> str:
    """The designated requirement: what macOS ties the Photos permission to."""
    code, out = _cmd("/usr/bin/codesign", "-d", "-r-", str(app))
    line = next((x for x in out.splitlines() if x.startswith("designated =>")), "")
    return line if code == 0 else ""


def helper_state(app: Path) -> str:
    """missing | invalid (broken or ad hoc signature) | outdated | current"""
    if not app.exists():
        return "missing"
    try:
        info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
    except (OSError, ValueError):
        return "invalid"
    if _cmd("/usr/bin/codesign", "--verify", "--strict", str(app))[0] != 0:
        return "invalid"
    if "Signature=adhoc" in _cmd("/usr/bin/codesign", "-dvv", str(app))[1]:
        return "invalid"
    return "current" if info.get("KBAASourceSHA") == source_hash() else "outdated"


def authorization(app: Path) -> str:
    """Ask the installed helper; macOS shows nothing for this."""
    adapter = PhotosAdapter(app)
    grant = permission(adapter, adapter.operations["status"])
    result = invoke(adapter, "status", grants={grant}, timeout=30)
    return result.data["authorization"] if result.status == "ok" else "unknown"


def _next_step(report: dict) -> str:
    if report["helper"]["state"] == "current":
        return {"authorized": "none", "notDetermined": "request_access", "not_checked": "none",
                "denied": "allow_in_privacy_settings",
                "restricted": "restricted_by_this_mac"}.get(report["permission"], "check_again")
    if not report["swift_tools"]:
        return "install_command_line_tools"
    if not report["identities"]:
        return "create_signing_identity"
    return "install"


def check(directory: Path = DEFAULT_DIR, ask_permission: bool = False) -> dict:
    """Read only. The helper is started only with ``ask_permission``, and only if current."""
    if sys.platform != "darwin" or macos_major() < MIN_MACOS:
        return {"supported": False, "ready": False, "next": "unsupported_system"}
    app = Path(directory) / APP_NAME
    state = helper_state(app)
    report = {
        "supported": True,
        "library": __version__,
        "arch": platform.machine(),
        "swift_tools": has_swift(),
        "identities": identities(),
        "helper": {"path": str(app), "state": state},
        "permission": (authorization(app) if ask_permission and state == "current"
                       else "not_checked"),
    }
    report["ready"] = state == "current" and report["permission"] == "authorized"
    report["next"] = _next_step(report)
    return report


def _choose(identity: str | None) -> str:
    usable = [i["sha1"] for i in identities()]
    if identity:
        if identity.upper() not in usable:
            raise Refused("identity_unusable", "give the SHA-1 of an identity listed by check")
        return identity.upper()
    if not usable:
        raise Refused("no_identity", "an ad hoc signature is not installed")
    if len(usable) > 1:
        raise Refused("identity_ambiguous", "choose one with --identity and keep using it")
    return usable[0]


def _running(app: Path) -> bool:
    return _cmd("/usr/bin/pgrep", "-f", re.escape(str(app / "Contents/MacOS/helper")))[0] == 0


def install(directory: Path = DEFAULT_DIR, identity: str | None = None,
            replace_identity: bool = False) -> dict:
    """Build, sign, verify, then swap in. An existing helper stays untouched on any refusal."""
    if sys.platform != "darwin" or macos_major() < MIN_MACOS:
        raise Refused("unsupported_system", f"macOS {MIN_MACOS} or later")
    directory = Path(directory)
    app = directory / APP_NAME
    if identity is None and helper_state(app) == "current":
        return {"result": "unchanged", "path": str(app)}
    if not has_swift():
        raise Refused("no_swift_tools", "xcode-select --install")
    sha1 = _choose(identity)
    directory.mkdir(parents=True, exist_ok=True)
    lock = directory / ".install.lock"
    try:
        lock.mkdir()
    except FileExistsError as exc:
        raise Refused("install_running", str(lock)) from exc
    try:
        with tempfile.TemporaryDirectory(prefix=".staging-", dir=directory) as staging:
            old = requirement(app) if app.exists() else ""
            try:
                built = build_helper(staging, sha1)
            except (OSError, subprocess.CalledProcessError) as exc:
                raise Refused("build_failed", type(exc).__name__) from exc
            new = requirement(built)
            if not new or helper_state(built) != "current":
                raise Refused("build_failed", "the new helper does not verify")
            if old and old != new and not replace_identity:
                raise Refused("identity_would_change",
                              "macOS would ask again; repeat with --replace-identity")
            if _running(app):
                raise Refused("helper_running", "a request or a system dialog is still open")
            if app.exists():
                os.rename(app, Path(staging, "old.app"))
            try:
                os.rename(built, app)
            except OSError:
                if Path(staging, "old.app").exists():
                    os.rename(Path(staging, "old.app"), app)
                raise
        record = {"result": "installed", "path": str(app), "library": __version__,
                  "source_hash": source_hash(), "arch": platform.machine(),
                  "same_identity_as_before": bool(old) and old == new,
                  "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        (directory / "install.json").write_text(json.dumps(record, indent=1) + "\n",
                                                encoding="utf-8")
        return record
    finally:
        shutil.rmtree(lock, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m kirabridge_app_adapters.photos_install")
    parser.add_argument("command", choices=("check", "install"))
    parser.add_argument("--dir", type=Path, default=DEFAULT_DIR)
    parser.add_argument("--identity", help="SHA-1 of a signing identity")
    parser.add_argument("--replace-identity", action="store_true")
    parser.add_argument("--permission", action="store_true",
                        help="check: start the helper to read the Photos permission")
    args = parser.parse_args(argv)
    try:
        if args.command == "check":
            out = check(args.dir, args.permission)
            code = 0 if out["supported"] else 2
        else:
            out, code = install(args.dir, args.identity, args.replace_identity), 0
    except Refused as exc:
        out, code = {"result": "refused", "reason": exc.reason, "detail": exc.detail}, 2
    print(json.dumps(out, indent=2))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
