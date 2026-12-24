"""Interfaces an installed app version offers, and what is actually proven for it.

States: ``declared`` (the installed files say so), ``possible`` (the app family supports it,
this copy was not checked), ``incompatible`` (version too old), ``excluded`` (not shipped),
``unknown`` (only a running app can tell). ``verified`` is set only for exact versions this
library was run against; it never carries over to another version.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from pathlib import Path

from . import sdef
from .core import AdapterError
from .installs import Install, desktop_entry, version_tuple


@dataclass(frozen=True)
class Interface:
    kind: str
    adapter: str | None
    state: str
    detail: str = ""
    verified: str | None = None  # "read" or "read_write"


# App families across platforms: bundle id, desktop file stem or executable name (lower case).
FAMILIES = {
    "gimp": ("org.gimp.gimp", "org.gimp.gimp-2.10", "gimp", "gimp-console-3.exe",
             "gimp-console-3.0.exe", "gimp-console-2.10.exe", "gimp-3.exe", "gimp-2.10.exe"),
    "freecad": ("org.freecad.freecad", "org.freecadweb.freecad", "freecad", "freecad.exe"),
    "houdini": ("com.sidefx.houdini", "hython.exe", "houdinifx.exe"),
    "reaper": ("com.cockos.reaper", "cockos-reaper", "reaper", "reaper.exe"),
    "audacity": ("org.audacityteam.audacity", "org.audacityteam.audacity4", "audacity",
                 "audacity.exe"),
    "obs": ("com.obsproject.obs-studio", "com.obsproject.studio", "obs", "obs64.exe"),
    "libreoffice": ("org.libreoffice.script", "libreoffice-writer", "libreoffice-startcenter",
                    "org.libreoffice.libreoffice", "soffice.exe"),
    "chromium": ("com.google.chrome", "com.brave.browser", "com.microsoft.edgemac",
                 "org.chromium.chromium", "chromium", "google-chrome", "brave-browser",
                 "microsoft-edge", "chrome.exe", "msedge.exe", "brave.exe"),
    "firefox": ("org.mozilla.firefox", "firefox", "firefox-esr", "firefox.exe"),
    "safari": ("com.apple.safari",),
    "blender": ("org.blenderfoundation.blender", "org.blender.blender", "blender",
                "blender.exe"),
    "office": ("com.microsoft.word", "com.microsoft.excel", "com.microsoft.powerpoint",
               "winword.exe", "excel.exe", "powerpnt.exe"),
}

# family: (interface kind, adapter, minimum version, note)
_FAMILY_INTERFACES = {
    "gimp": [("python_batch", "image.gimp", (3,), "needs GIMP 3")],
    "freecad": [("python", "cad.freecad", None, "")],
    "houdini": [("hom", "3d.houdini", None, "")],
    "reaper": [("reascript", "audio.reaper", None, "")],
    "audacity": [("script_pipe", "audio.audacity", None, "user must enable mod-script-pipe")],
    "obs": [("obs_websocket", "video.obs", (28,), "built in from OBS 28; must be enabled")],
    "libreoffice": [("uno", "office.libreoffice", None, "needs an --accept pipe")],
    "chromium": [("cdp", "browser.cdp", None, "needs a remote debugging port"),
                 ("webdriver_bidi", "browser.bidi", None, "needs a matching driver")],
    "firefox": [("webdriver_bidi", "browser.bidi", None, "needs geckodriver")],
    "safari": [("webdriver", "browser.webdriver", None, "needs safaridriver to be enabled")],
    "blender": [("python", None, None, "licence conflict, see registry.EXCLUDED")],
}

# (platform, app id or family, exact version) -> {interface kind: what was proven}
VERIFIED = {
    ("darwin", "com.apple.notes", "4.12.7"): {"apple_events": "read_write"},
    ("darwin", "com.apple.terminal", "2.14"): {"apple_events": "read"},
    ("darwin", "com.apple.addressbook", "14.0"): {"apple_events": "read"},
    ("darwin", "com.apple.ical", "15.0"): {"apple_events": "read"},
    ("darwin", "com.apple.photos", "10.0"): {"apple_events": "read"},
    ("darwin", "com.apple.reminders", "7.0"): {"apple_events": "read"},
    ("darwin", "com.apple.systempreferences", "15.0"): {"apple_events": "read"},
    ("linux", "gimp", "3.0.4"): {"python_batch": "read"},
    ("linux", "freecad", "1.0.0"): {"python": "read"},
    ("linux", "libreoffice", "26.8.3.1"): {"uno": "read"},
    ("linux", "chromium", "156.0.8078.159"): {"cdp": "read_write", "webdriver_bidi": "read_write"},
}


def family(app_id: str) -> str:
    key = app_id.lower()
    return next((name for name, ids in FAMILIES.items() if key in ids), "")


def _mac(install: Install) -> list[Interface]:
    bundle = Path(install.path)
    contents = bundle / "Contents"
    info = sdef.app_info(bundle)
    found = []
    try:
        data = sdef.load(bundle)
    except AdapterError as exc:
        data = None
        found.append(Interface("apple_events", None, "unknown", exc.code))
    if data is not None:
        parsed = sdef.parse(data)
        found.append(Interface(
            "apple_events", f"macos.apple-events.{install.app_id.lower()}", "declared",
            f"classes={len(parsed['classes'])} commands={len(parsed['commands'])} "
            f"sha256={hashlib.sha256(data).hexdigest()[:16]}"))
    elif str(info.get("NSAppleScriptEnabled", "")).lower() in ("true", "yes", "1"):
        found.append(Interface("apple_events", None, "declared", "no dictionary file"))
    intents = contents / "Resources/Metadata.appintents/extract.actionsdata"
    if intents.is_file():
        try:
            names = sorted(json.loads(intents.read_bytes()).get("actions", {}))
        except (ValueError, AttributeError, OSError):
            names = []
        digest = hashlib.sha256("\n".join(names).encode()).hexdigest()[:16]
        found.append(Interface("app_intents", None, "declared",
                               f"actions={len(names)} sha256={digest}"))
    schemes = sorted(s for t in info.get("CFBundleURLTypes", [])
                     for s in t.get("CFBundleURLSchemes", []))
    if schemes:
        found.append(Interface("url_scheme", None, "declared", " ".join(schemes)))
    found.append(Interface("accessibility", "macos.ax", "unknown", "needs the running app"))
    return found


def _linux(install: Install, service_dirs=("/usr/share/dbus-1/services",
                                           "/usr/local/share/dbus-1/services")):
    entry = desktop_entry(Path(install.path))
    found = []
    activatable = entry is not None and entry.get("DBusActivatable") == "true"
    if activatable or any((Path(d) / f"{install.app_id}.service").is_file() for d in service_dirs):
        found.append(Interface("dbus", "linux.dbus", "declared", install.app_id))
    if entry is not None and entry.get("Actions"):
        found.append(Interface("desktop_actions", None, "declared", entry["Actions"].strip(";")))
    found.append(Interface("accessibility", "linux.atspi", "unknown", "needs the running app"))
    return found


def _windows(install: Install) -> list[Interface]:
    return [Interface("accessibility", "windows.uia", "unknown", "needs the running app")]


def interfaces(install: Install) -> list[Interface]:
    native = {"darwin": _mac, "linux": _linux, "win32": _windows}[install.platform](install)
    kin = family(install.app_id)
    number = version_tuple(install.version)
    for kind, adapter, minimum, note in _FAMILY_INTERFACES.get(kin, []):
        state = "possible"
        if kin == "blender":
            state = "excluded"
        elif minimum and not number:
            state, note = "unknown", f"version unknown; {note}"
        elif minimum and number < minimum:
            state = "incompatible"
        if kind == "script_pipe" and number >= (4,):
            state, note = "unknown", "no mod-script-pipe module found in Audacity 4.0.2 (macOS)"
        # Chrome 136 stopped honouring the debugging port for the default profile.
        if kind == "cdp" and install.app_id.lower() in ("com.google.chrome", "google-chrome",
                                                        "chrome.exe") and number >= (136,):
            note = "needs a remote debugging port and a non-default --user-data-dir"
        native.append(Interface(kind, adapter, state, note))
    if kin == "office" and install.platform == "win32":
        native.append(Interface("com", "windows.office-com", "possible", "licensed, running app"))
    proven: dict = {}
    for key in (install.app_id.lower(), kin):
        proven.update(VERIFIED.get((install.platform, key, install.version), {}))
    return [Interface(**{**asdict(i), "verified": proven.get(i.kind)}) for i in native]


def describe(install: Install) -> dict:
    """One record per installed copy, with a fingerprint that changes when a recheck is due."""
    found = [asdict(i) for i in interfaces(install)]
    basis = [install.app_id, install.version, install.build,
             [[i["kind"], i["state"], i["detail"]] for i in found]]
    return {**asdict(install), "architectures": list(install.architectures),
            "family": family(install.app_id), "interfaces": found,
            "fingerprint": hashlib.sha256(json.dumps(basis).encode()).hexdigest()}


def compare(old: dict, new: dict) -> dict:
    """What changed between two ``describe`` records of one app."""
    before = {i["kind"]: (i["state"], i["detail"]) for i in old["interfaces"]}
    after = {i["kind"]: (i["state"], i["detail"]) for i in new["interfaces"]}
    return {
        "same_app": old["app_id"] == new["app_id"],
        "version_changed": old["version"] != new["version"],
        "build_changed": old["build"] != new["build"],
        "added": sorted(set(after) - set(before)),
        "removed": sorted(set(before) - set(after)),
        "changed": sorted(k for k in set(before) & set(after) if before[k] != after[k]),
        "recheck": old["fingerprint"] != new["fingerprint"],
    }
