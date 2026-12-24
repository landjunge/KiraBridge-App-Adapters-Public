"""What exists, what is usable here, and the KiraBridge module descriptor."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timezone

from . import __version__
from .adapters import browser, generic, hosts, linux, macos, media, photos, system, windows
from .core import Adapter, permission
from .fingerprint import execution_fingerprint

# Left out of the distribution for licence reasons (audit B2); do not add back without review.
EXCLUDED = {
    "3d.blender": "bpy scripts must be GPL, which conflicts with the delivery licence",
}

# Researched interfaces that need code running inside the app, or are not written yet.
NOT_IMPLEMENTED = {
    "macos.scripting-bridge": "covered functionally by macos.osa; no native bridge",
    "office.js-addin": "needs an Office add-in running inside the app",
    "image.photoshop-uxp": "needs a UXP plugin running inside Photoshop",
    "generic.rest-openapi": "not written",
    "generic.mcp": "not written",
    "generic.midi": "not written",
    "generic.local-socket": "only Audacity pipes so far",
    "generic.hotkeys": "not written",
    "generic.visual-layer": "not written",
}


def default_adapters() -> list[Adapter]:
    """Adapters that need no host configuration beyond defaults."""
    return [
        system.AppVersionsAdapter(),
        macos.AppleScriptAdapter(),
        macos.SdefAdapter(),
        macos.ShortcutsAdapter(),
        macos.AccessibilityAdapter(),
        windows.UIAutomationAdapter(),
        windows.OfficeComAdapter(),
        windows.Win32Adapter(),
        linux.DBusAdapter(),
        linux.AtSpiAdapter(),
        hosts.HoudiniAdapter(),
        hosts.FreeCADAdapter(),
        hosts.GimpAdapter(),
        hosts.ReaperAdapter(),
        media.AudacityAdapter(),
        media.OBSAdapter(),
        media.LibreOfficeAdapter(),
    ]


# Need an endpoint or a host declaration before they can be constructed.
CONFIGURED = (
    browser.WebDriverAdapter,
    browser.BiDiAdapter,
    browser.CDPAdapter,
    generic.CommandLineAdapter,
    generic.JsonRpcAdapter,
    generic.OscAdapter,
    photos.PhotosAdapter,
)


def catalog(adapters: Iterable[Adapter]) -> list[dict]:
    return [
        {
            "id": a.id,
            "interface": a.interface,
            "version": a.version,
            "platforms": list(a.platforms),
            "operations": [
                {
                    "id": op.id,
                    "effect": op.effect,
                    "permission": permission(a, op),
                    "request_schema": op.request_schema(),
                }
                for op in a.operations.values()
            ],
        }
        for a in adapters
    ]


def module_descriptor(adapter: Adapter, instance_ref: str = "local", probe: bool = True) -> dict:
    """KiraBridge module descriptor V1. Discovery claims only; grants nothing."""
    health = {"state": "unknown"}
    if probe:
        found = adapter.probe()
        if found.state != "unknown":
            health = {
                "state": found.state,
                "observed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "valid_for_seconds": 60,
            }
    capabilities = []
    for op in adapter.operations.values():
        name = f"{adapter.id}.{op.id}".replace("_", "-")
        capabilities.append(
            {
                "id": name,
                "protocol": {"id": "kirabridge.app-adapters", "version": "1"},
                "request_schema": {"id": f"{name}.request", "version": adapter.version},
                "result_schema": {"id": "kirabridge.app-adapters.result", "version": "1"},
                "effect": op.effect,
                "required_permissions": [permission(adapter, op)],
            }
        )
    return {
        "extensions": {"kirabridge.app-adapters": {
            "execution_fingerprint": execution_fingerprint(adapter)["fingerprint"]}},
        "descriptor_version": "1",
        "revision": __version__,
        "module": {"id": f"app-adapters.{adapter.id}", "instance_ref": instance_ref},
        "protocols": [{"id": "kirabridge.app-adapters", "versions": ["1"]}],
        "schemas": [{"id": "kirabridge.app-adapters.result", "versions": ["1"]}]
        + [{"id": c["request_schema"]["id"], "versions": [adapter.version]} for c in capabilities],
        "capabilities": capabilities,
        "binding": {"state": "unbound"},
        "health": health,
    }
