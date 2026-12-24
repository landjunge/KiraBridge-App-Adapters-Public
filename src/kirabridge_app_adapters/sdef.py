"""Scripting dictionaries: locate, load and parse. Reads files, starts no app."""

from __future__ import annotations

import functools
import plistlib
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path

from .core import HostError, NotDispatched
from .transport import run

_INCLUDE = "{http://www.w3.org/2003/XInclude}include"
_SHARED = Path("/System/Library/ScriptingDefinitions")


def app_info(app_path: str | Path) -> dict:
    try:
        return plistlib.loads((Path(app_path) / "Contents/Info.plist").read_bytes())
    except (OSError, plistlib.InvalidFileException) as exc:
        raise NotDispatched("not_an_app_bundle") from exc


def sdef_file(app_path: str | Path) -> Path | None:
    name = app_info(app_path).get("OSAScriptingDefinition")
    if not name:
        return None
    resources = Path(app_path) / "Contents/Resources"
    file = resources / Path(name).name
    # Messages declares its definition without the extension.
    return file if file.is_file() else file.with_name(file.name + ".sdef")


def load(app_path: str | Path) -> bytes | None:
    """The definition file in the bundle. Included standard suites are resolved by ``parse``,
    which gives the same result as Apple's ``sdef`` tool without starting it.

    Older apps (TextEdit) only ship a ``.scriptSuite``; only the tool can translate that.
    """
    file = sdef_file(app_path)
    if file is None:
        if not app_info(app_path).get("NSAppleScriptEnabled") or not shutil.which("sdef"):
            return None
        return _generated(str(app_path), Path(app_path, "Contents/Info.plist").stat().st_mtime_ns)
    try:
        return file.read_bytes()
    except OSError as exc:
        raise HostError("unreadable_sdef") from exc


@functools.lru_cache(maxsize=64)
def _generated(app_path: str, _mtime: int) -> bytes | None:
    try:
        return run(["sdef", app_path], 30).encode("utf-8")
    except HostError:
        return None


def _roots(data: bytes) -> list[ET.Element]:
    try:
        root = ET.fromstring(data)
        roots = [root]
        # Only Apple's shared definitions may be pulled in.
        for include in root.iter(_INCLUDE):
            path = Path(include.get("href", "").removeprefix("file://localhost").removeprefix(
                "file://"))
            if path.parent == _SHARED and path.is_file():
                roots.append(ET.fromstring(path.read_bytes()))
    except ET.ParseError as exc:
        raise HostError("unreadable_sdef") from exc
    return roots


def _type(node: ET.Element) -> str:
    if node.get("type"):
        return node.get("type")
    return "/".join(t.get("type", "?") for t in node.findall("type"))


@functools.lru_cache(maxsize=256)
def parse(data: bytes) -> dict:
    """Cached per content: callers must not change the result."""
    classes: dict = {}
    commands: dict = {}
    enumerations: dict = {}
    for root in _roots(data):
        for node in root.iter("command"):
            if node.get("hidden") == "yes":
                continue
            entry = commands.setdefault(node.get("name"), {"direct": None, "params": {}})
            direct = node.find("direct-parameter")
            if direct is not None:
                entry["direct"] = _type(direct)
            for param in node.findall("parameter"):
                entry["params"][param.get("name")] = {
                    "type": _type(param), "optional": param.get("optional") == "yes"}
        for node in [*root.iter("class"), *root.iter("class-extension")]:
            name = node.get("name") or node.get("extends")
            entry = classes.setdefault(
                name, {"plural": None, "inherits": None, "properties": {}, "elements": []})
            entry["inherits"] = node.get("inherits") or entry["inherits"]
            entry["plural"] = node.get("plural") or entry["plural"]
            for prop in node.findall("property"):
                if prop.get("hidden") != "yes":
                    entry["properties"][prop.get("name")] = {
                        "type": _type(prop), "writable": prop.get("access") != "r"}
            for element in node.findall("element"):
                if element.get("type") not in entry["elements"]:
                    entry["elements"].append(element.get("type"))
        for node in root.iter("enumeration"):
            enumerations[node.get("name")] = [e.get("name") for e in node.findall("enumerator")]
    for name, entry in classes.items():
        entry["plural"] = entry["plural"] or f"{name}s"
    return {"classes": classes, "commands": commands, "enumerations": enumerations}


def inherited(dictionary: dict, class_name: str, key: str):
    """Own and inherited ``properties`` (dict) or ``elements`` (list) of a class."""
    found: dict = {}
    seen = set()
    while class_name and class_name not in seen:
        seen.add(class_name)
        entry = dictionary["classes"].get(class_name)
        if not entry:
            break
        items = entry[key]
        for name in items:
            found.setdefault(name, items[name] if key == "properties" else None)
        class_name = entry["inherits"]
    return found if key == "properties" else list(found)
