"""Every kind of System Events route an App Atlas card uses, on files in a temporary folder.

Needs Automation consent for System Events. Nothing outside the temporary folder is named.
Run: uv run python tests/native/macos/system_events_routes.py
"""

import os
import plistlib
import shutil
import subprocess
import tempfile
from pathlib import Path
from xml.etree import ElementTree

from kirabridge_app_adapters import invoke, permission
from kirabridge_app_adapters.adapters.apple_events import (
    SYSTEM_EVENTS,
    AppleEventsAdapter,
    automation_consent,
    from_atlas_route,
)

BUNDLE = "/System/Library/CoreServices/System Events.app"
SECONDS = 1577934245  # 2020-01-02T03:04:05Z
XML = ('<?xml version="1.0" encoding="UTF-8"?>\n<wurzel art="test">'
       '<kind nr="47">Nordlicht 47</kind></wurzel>\n')
COMMON = ("POSIX path", "URL", "busy status", "container", "creation date", "displayed name",
          "id", "modification date", "name", "name extension", "package folder", "path",
          "physical size", "size", "visible", "volume")
TYPED = ("file type", "creator type")
DISK = {
    "disk item": COMMON,
    "file": (*COMMON, *TYPED, "stationery", "type identifier"),
    "folder": COMMON,
    "alias": (*COMMON, "stationery", "type identifier"),
    "file package": (*COMMON, "stationery", "type identifier"),
    "property list file": (*COMMON, *TYPED, "stationery", "type identifier"),
    "XML file": (*COMMON, *TYPED, "stationery", "type identifier"),
}


# Not certified by any card; System Events answers without effect or with an error.
KNOWN_LIMITS = {("duplicate", "file"), ("delete", "property list item"), ("set", "XML element"),
                ("set", "XML attribute"), ("make", "XML element")}


class Run:
    def __init__(self, root: Path):
        self.root, self.count, self.failed, self.calls = root, 0, [], 0
        self.adapter = AppleEventsAdapter.for_app(BUNDLE)

    def folder(self) -> Path:
        self.count += 1
        path = self.root / str(self.count)
        path.mkdir()
        return path

    def item(self, cls: str) -> Path:
        suffix = {"folder": "", "file package": ".rtfd", "property list file": ".plist",
                  "XML file": ".xml"}.get(cls, ".txt")
        path = self.folder() / f"Probe-47{suffix}"
        if cls in ("folder", "file package"):
            path.mkdir()
            (path / "TXT.rtf").write_text("{\\rtf1 Nordlicht 47}")
        elif cls == "alias":
            target = path.parent / "Ziel-47.txt"
            target.write_text("Nordlicht 47\n")
            path.symlink_to(target)
        elif cls == "property list file":
            path.write_bytes(plistlib.dumps({"text": "Nordlicht 47", "zahl": 47}))
        elif cls == "XML file":
            path.write_text(XML)
        else:
            path.write_text("Nordlicht 47\n")
        return path

    def route(self, command, cls, values, prop=None, check=None, expect="ok"):
        self.calls += 1
        route = {"command": command, "class": cls, **({"property": prop} if prop else {})}
        operation, params = from_atlas_route(route, values, SYSTEM_EVENTS)
        grants = {permission(self.adapter, self.adapter.operations[operation])}
        result = invoke(self.adapter, operation, params, grants=grants, timeout=60)
        good = result.status == expect and (check is None or check(result.data))
        if not good:
            self.failed.append((command, cls, prop, result.status, result.detail[:90],
                                str(result.data)[:60]))


def disk(run: Run):
    for cls, props in DISK.items():
        path = run.item(cls)
        ref = {"object": str(path)}
        run.route("exists", cls, ref, check=lambda d: d["value"] is True)
        for prop in props:
            run.route("get", cls, ref, prop)
        run.route("set", cls, {**ref, "value": "2020-01-02T03:04:05.000Z"}, "modification date",
                  check=lambda d, p=path: abs(p.lstat().st_mtime - SECONDS) <= 2)
        if "file type" in props:
            for prop in TYPED:
                run.route("set", cls, {**ref, "value": "At47"}, prop)
        renamed = path.with_name(f"Neu-47{path.suffix}")
        run.route("set", cls, {**ref, "value": renamed.name}, "name",
                  check=lambda d, a=path, b=renamed: os.path.lexists(b) and not os.path.lexists(a))
    for cls in ("disk item", "file", "folder"):
        source, target = run.item(cls), run.folder()
        run.route("move", cls, {"object": str(source), "container": str(target)},
                  check=lambda d, a=source, b=target: (b / a.name).exists() and not a.exists())
        doomed = run.item(cls)
        run.route("delete", cls, {"object": str(doomed)},
                  check=lambda d, p=doomed: not os.path.lexists(p))
    source = run.item("file")
    run.route("duplicate", "file", {"object": str(source)},
              check=lambda d, p=source: len(list(p.parent.iterdir())) >= 2)
    for cls, made in (("folder", Path.is_dir), ("file", Path.is_file)):
        parent = run.folder()
        run.route("make", cls, {"container": str(parent), "name": "Angelegt.txt"},
                  check=lambda d, p=parent / "Angelegt.txt", f=made: f(p))


def nested(run: Run):
    def plist(path):
        return plistlib.loads(path.read_bytes())

    def xml(path):
        return ElementTree.parse(path).getroot()

    path = run.item("property list file")
    item = {"object": str(path), "item": "text"}
    run.route("exists", "property list item", item, check=lambda d: d["value"] is True)
    for prop in ("kind", "name", "text", "value"):
        run.route("get", "property list item", item, prop)
    run.route("set", "property list item", {**item, "value": "Atlas-1"}, "value",
              check=lambda d: plist(path)["text"] == "Atlas-1")
    text = plistlib.dumps("Atlas-2").decode()
    run.route("set", "property list item", {**item, "value": text}, "text",
              check=lambda d: plist(path)["text"] == "Atlas-2")
    run.route("make", "property list item",
              {"container": str(path), "name": "neu", "value": "Wert"},
              check=lambda d: plist(path)["neu"] == "Wert")
    run.route("delete", "property list item", item, check=lambda d: "text" not in plist(path))

    path = run.item("XML file")
    element = {"object": str(path), "element": "kind"}
    attribute = {**element, "attribute": "nr"}
    for cls, ref in (("XML element", element), ("XML attribute", attribute)):
        run.route("exists", cls, ref, check=lambda d: d["value"] is True)
        for prop in ("name", "value"):
            run.route("get", cls, ref, prop)
    run.route("set", "XML element", {**element, "value": "Atlas-3"}, "value",
              check=lambda d: xml(path).findtext("kind") == "Atlas-3")
    run.route("set", "XML attribute", {**attribute, "value": "Atlas-4"}, "value",
              check=lambda d: xml(path).find("kind").get("nr") == "Atlas-4")
    run.route("make", "XML element", {"container": str(path), "name": "neu", "value": "Wert"},
              check=lambda d: xml(path).findtext("neu") == "Wert")


def main():
    subprocess.run(["/usr/bin/open", "-g", BUNDLE], check=True)  # it quits when idle
    if (state := automation_consent(SYSTEM_EVENTS)) != "granted":
        print(f"skipped: {state}")
        return
    root = Path(tempfile.mkdtemp(prefix="kbaa-se-")).resolve()
    try:
        run = Run(root)
        disk(run)
        nested(run)
    finally:
        shutil.rmtree(root)
    new = [f for f in run.failed if (f[0], f[1]) not in KNOWN_LIMITS]
    for failure in run.failed:
        print("FAIL" if failure in new else "known limit", failure[:5])
    print(f"{run.calls - len(run.failed)} of {run.calls} routes passed")
    raise SystemExit(bool(new))


if __name__ == "__main__":
    main()
