"""The scriptable Apple apps on this Mac: discovery, dictionary coverage and a live check."""

from __future__ import annotations

from pathlib import Path

from . import sdef
from .adapters.apple_events import AppleEventsAdapter, automation_consent
from .core import AdapterError, invoke

FOLDERS = ("/Applications", "/System/Applications", "/System/Applications/Utilities")


def discover(folders=FOLDERS) -> list[Path]:
    """Apple apps in the user-visible folders that declare a scripting dictionary."""
    found = {}
    for folder in folders:
        for app in sorted(Path(folder).glob("*.app")):
            try:
                info = sdef.app_info(app)
            except AdapterError:
                continue
            identifier = info.get("CFBundleIdentifier", "")
            if identifier.startswith("com.apple.") and info.get("OSAScriptingDefinition"):
                found.setdefault(identifier, app)
    return [found[k] for k in sorted(found)]


def _live(adapter: AppleEventsAdapter, info: dict, launch: bool, timeout: float) -> str:
    """Read the app's version by Apple event and compare it with its Info.plist."""
    grants = {f"app-adapters:{adapter.id}:{tier}" for tier in ("read", "execute")}
    if automation_consent(adapter.bundle_id) == "not_running":
        if not launch:
            return "skipped: not_running"
        invoke(adapter, "launch", grants=grants, timeout=timeout)
    consent = automation_consent(adapter.bundle_id)
    # Without --launch nothing may prompt the user.
    if consent != "granted" and not (launch and consent == "consent_required"):
        return f"skipped: {consent}"
    result = invoke(adapter, "get", {"object": [], "property": "version"},
                    grants=grants, timeout=timeout)
    if result.status != "ok":
        return f"{result.status}: {result.detail or result.error}"
    wanted = info.get("CFBundleShortVersionString")
    got = str(result.data["value"])
    return "verified" if got.split()[0] == wanted else f"mismatch: {got!r} != {wanted!r}"


def report(live: bool = False, launch: bool = False, timeout: float = 60) -> list[dict]:
    rows = []
    for app in discover():
        info = sdef.app_info(app)
        row = {"bundle_id": info["CFBundleIdentifier"], "path": str(app),
               "version": info.get("CFBundleShortVersionString"),
               "build": info.get("CFBundleVersion")}
        try:
            adapter = AppleEventsAdapter.for_app(app)
        except AdapterError as exc:
            rows.append({**row, "error": str(exc)})
            continue
        classes = adapter.dictionary["classes"]
        properties = [p for c in classes.values() for p in c["properties"].values()]
        tiers: dict = {}
        for op in adapter.operations.values():
            if op.id.startswith("command."):
                tiers[op.tier] = tiers.get(op.tier, 0) + 1
        row.update(classes=len(classes), properties=len(properties),
                   writable=sum(p["writable"] for p in properties), commands=tiers,
                   consent=automation_consent(adapter.bundle_id))
        if live:
            row["live_read"] = _live(adapter, info, launch, timeout)
        rows.append(row)
    return rows
