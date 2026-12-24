"""Apple Events via JXA, SDEF introspection, Accessibility and Shortcuts."""

from __future__ import annotations

import json
import os
import shutil

from .. import sdef
from ..core import Adapter, Availability, HostError, NotDispatched, Param
from ..transport import parse_json, run

# Fixed scripts. Values arrive as one JSON argument and are never pasted into source.
_JXA = {
    "probe": "return {jxa: true}",
    "app_info": (
        "const a = Application(p.bundle_id);"
        "if (!a.running()) return {running: false};"
        "return {running: true, name: a.name(), version: a.version()}"
    ),
}
_BUNDLE = {"bundle_id": Param(max_length=255)}


class AppleScriptAdapter(Adapter):
    """Passive checks only. Acting on an app goes through ``macos.apple-events.<app>``,
    where the grant names that app."""

    id = "macos.osa"
    interface = "Apple Events / OSA (JXA)"
    platforms = ("darwin",)

    def __init__(self, osascript: str = "/usr/bin/osascript"):
        super().__init__()
        self.osascript = osascript
        self.add("probe", "read", self._handler("probe"), summary="App-free JXA check")
        self.add("app_info", "read", self._handler("app_info"), _BUNDLE)

    def _handler(self, name: str):
        script = (
            "function run(argv) { const p = JSON.parse(argv[0]);"
            f"return JSON.stringify((() => {{ {_JXA[name]} }})()) }}"
        )

        def handle(params, timeout):
            argv = [self.osascript, "-l", "JavaScript", "-e", script, json.dumps(params)]
            return parse_json(run(argv, timeout))

        return handle

    def _probe(self):
        ok = os.path.exists(self.osascript)
        return Availability("available" if ok else "unavailable", "automation consent not checked")


class SdefAdapter(Adapter):
    """Static inventory read from the app bundle. Starts nothing."""

    id = "macos.sdef"
    interface = "SDEF introspection"
    platforms = ("darwin",)

    def __init__(self):
        super().__init__()
        self.add("inspect", "read", self._inspect, {"app_path": Param("path")})

    def _inspect(self, params, timeout):
        info = sdef.app_info(params["app_path"])
        data = sdef.load(params["app_path"])
        out = {"bundle_id": info.get("CFBundleIdentifier"),
               "version": info.get("CFBundleShortVersionString"),
               "scriptable_sdef": data is not None}
        return out if data is None else {**out, **sdef.parse(data)}

    def _probe(self):
        return Availability("available", "reads bundle files")


class ShortcutsAdapter(Adapter):
    id = "macos.shortcuts"
    interface = "Shortcuts command line"
    platforms = ("darwin",)

    def __init__(self, executable: str = "/usr/bin/shortcuts"):
        super().__init__()
        self.executable = executable
        self.add("list", "read", self._list)
        self.add(
            "run",
            "execute",
            self._run,
            {"name": Param(max_length=255), "input_path": Param("path", required=False)},
            tier="code",  # a shortcut can do anything, including shell scripts
        )

    def _list(self, params, timeout):
        return {"shortcuts": run([self.executable, "list"], timeout).splitlines()}

    def _run(self, params, timeout):
        if params["name"].startswith("-"):
            raise NotDispatched("invalid_parameter", "name must not start with '-'")
        argv = [self.executable, "run", params["name"]]
        if "input_path" in params:
            argv += ["--input-path", params["input_path"]]
        return {"output": run(argv, timeout)}

    def _probe(self):
        found = shutil.which(self.executable)
        return Availability("available" if found else "unavailable")


class AccessibilityAdapter(Adapter):
    """AXUIElement through PyObjC (extra ``macos-ax``). Needs Accessibility consent."""

    id = "macos.ax"
    interface = "Accessibility AXUIElement"
    platforms = ("darwin",)

    def __init__(self, api=None):
        super().__init__()
        self._api = api
        pid = {"pid": Param("integer")}
        self.add("windows", "read", self._windows, pid)
        optional = Param(required=False)
        self.add(
            "press",
            "execute",
            self._press,
            {**pid, "window_title": optional, "window_identifier": optional,
             "role": Param(), "title": Param()},
        )

    def _load(self):
        if self._api is None:
            try:
                import ApplicationServices  # type: ignore[import-not-found]
            except ImportError as exc:
                raise NotDispatched("dependency_missing", "install extra macos-ax") from exc
            self._api = ApplicationServices
        if not self._api.AXIsProcessTrusted():
            raise NotDispatched("permission_missing", "Accessibility consent")
        return self._api

    def _attr(self, element, name):
        error, value = self._load().AXUIElementCopyAttributeValue(element, name, None)
        return value if error == 0 else None

    def _window_list(self, pid):
        app = self._load().AXUIElementCreateApplication(pid)
        return list(self._attr(app, "AXWindows") or [])

    def _windows(self, params, timeout):
        return {
            "windows": [
                {"title": self._attr(w, "AXTitle"), "role": self._attr(w, "AXRole"),
                 "identifier": self._attr(w, "AXIdentifier")}
                for w in self._window_list(params["pid"])
            ]
        }

    def _press(self, params, timeout):
        wanted = {attr: params[key] for key, attr in
                  (("window_title", "AXTitle"), ("window_identifier", "AXIdentifier"))
                  if key in params}
        if not wanted:
            raise NotDispatched("invalid_parameter", "window_title or window_identifier needed")
        windows = [w for w in self._window_list(params["pid"])
                   if all(self._attr(w, a) == v for a, v in wanted.items())]
        if len(windows) != 1:
            raise NotDispatched("target_not_unique", f"{len(windows)} windows")
        found, pending, seen = [], [windows[0]], 0
        while pending:
            element = pending.pop()
            seen += 1
            if seen > 5000:
                raise NotDispatched("tree_too_large")
            if (self._attr(element, "AXRole"), self._attr(element, "AXTitle")) == (
                params["role"],
                params["title"],
            ):
                found.append(element)
            pending.extend(self._attr(element, "AXChildren") or [])
        if len(found) != 1:
            raise NotDispatched("target_not_unique", f"{len(found)} elements")
        error = self._load().AXUIElementPerformAction(found[0], "AXPress")
        if error != 0:
            raise HostError("ax_error", str(error))
        return {"requested": True}

    def _probe(self):
        try:
            self._load()
        except NotDispatched as exc:
            return Availability("unavailable", exc.code)
        return Availability("available")
