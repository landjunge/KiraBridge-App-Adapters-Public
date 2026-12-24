"""D-Bus through gdbus and AT-SPI2 through GObject introspection. No desktop binding."""

from __future__ import annotations

import os
import re
import shutil
from collections.abc import Mapping
from dataclasses import dataclass

from ..core import Adapter, Availability, HostError, NotDispatched, Param
from ..transport import run

_NAME = re.compile(r"[A-Za-z_][\w-]*(\.[A-Za-z_][\w-]*)+")
_PATH = re.compile(r"/|(/[A-Za-z0-9_]+)+")


@dataclass(frozen=True)
class DBusMethod:
    """A method the host allows. ``args`` names string parameters, passed in order."""

    destination: str
    object_path: str
    method: str  # interface.Member
    effect: str
    args: tuple[str, ...] = ()


def _gvariant_string(value: str) -> str:
    return "'" + value.replace("\\", "\\\\").replace("'", "\\'").replace("\n", "\\n") + "'"


class DBusAdapter(Adapter):
    id = "linux.dbus"
    interface = "D-Bus (gdbus)"
    platforms = ("linux",)

    def __init__(self, methods: Mapping[str, DBusMethod] | None = None, gdbus: str = "gdbus"):
        super().__init__()
        self.gdbus = gdbus
        self.add("introspect", "read", self._introspect, {"destination": Param(max_length=255),
                                                         "object_path": Param()})
        for op_id, method in (methods or {}).items():
            self.add(op_id, method.effect, self._call(method), {a: Param() for a in method.args})

    def _introspect(self, params, timeout):
        if not _NAME.fullmatch(params["destination"]) or not _PATH.fullmatch(params["object_path"]):
            raise NotDispatched("invalid_parameter", "not a bus name or object path")
        argv = [self.gdbus, "introspect", "--session", "--xml", "--dest", params["destination"],
                "--object-path", params["object_path"]]
        return {"xml": run(argv, timeout)}

    def _call(self, method: DBusMethod):
        def handle(params, timeout):
            argv = [self.gdbus, "call", "--session", "--dest", method.destination,
                    "--object-path", method.object_path, "--method", method.method]
            argv += [_gvariant_string(params[a]) for a in method.args]
            return {"reply": run(argv, timeout).strip()}

        return handle

    def _probe(self):
        if not shutil.which(self.gdbus) or not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
            return Availability("unavailable", "gdbus or session bus missing")
        return Availability("available")


class AtSpiAdapter(Adapter):
    """Needs the distribution packages python3-gi and gir1.2-atspi-2.0."""

    id = "linux.atspi"
    interface = "AT-SPI2"
    platforms = ("linux",)

    def __init__(self, api=None):
        super().__init__()
        self._api = api
        self.add("applications", "read", self._applications)
        self.add("windows", "read", self._windows, {"pid": Param("integer")})
        self.add("activate", "execute", self._activate,
                 {"pid": Param("integer"), "role": Param(), "name": Param(),
                  "window_name": Param(required=False)})

    def _load(self):
        if self._api is None:
            try:
                import gi  # type: ignore[import-not-found]

                gi.require_version("Atspi", "2.0")
                from gi.repository import Atspi  # type: ignore[import-not-found]
            except (ImportError, ValueError) as exc:
                raise NotDispatched("dependency_missing", "python3-gi, Atspi 2.0") from exc
            self._api = Atspi
        return self._api

    def _apps(self):
        desktop = self._load().get_desktop(0)
        apps = (desktop.get_child_at_index(i) for i in range(desktop.get_child_count()))
        return [a for a in apps if a is not None]

    def _applications(self, params, timeout):
        return {"applications": [{"name": a.get_name(), "pid": a.get_process_id()}
                                 for a in self._apps()]}

    @staticmethod
    def _children(node):
        children = (node.get_child_at_index(i) for i in range(node.get_child_count()))
        return [c for c in children if c is not None]

    def _toplevels(self, pid: int):
        apps = [a for a in self._apps() if a.get_process_id() == pid]
        return [w for app in apps for w in self._children(app)]

    def _windows(self, params, timeout):
        return {"windows": [{"index": i, "name": w.get_name(), "role": w.get_role_name()}
                            for i, w in enumerate(self._toplevels(params["pid"]))]}

    def _activate(self, params, timeout):
        found, seen = [], 0
        if "window_name" in params:
            pending = [w for w in self._toplevels(params["pid"])
                       if w.get_name() == params["window_name"]]
            if len(pending) != 1:
                raise NotDispatched("target_not_unique", f"{len(pending)} windows")
        else:
            pending = [a for a in self._apps() if a.get_process_id() == params["pid"]]
        while pending:
            node = pending.pop()
            seen += 1
            if seen > 5000:
                raise NotDispatched("tree_too_large")
            if (node.get_role_name(), node.get_name()) == (params["role"], params["name"]):
                found.append(node)
            pending.extend(self._children(node))
        if len(found) != 1:
            raise NotDispatched("target_not_unique", f"{len(found)} elements")
        action = found[0].get_action_iface()
        if action is None or action.get_n_actions() < 1:
            raise NotDispatched("no_action")
        if not action.do_action(0):
            raise HostError("atspi_refused")
        return {"requested": True}

    def _probe(self):
        try:
            self._load()
        except NotDispatched as exc:
            return Availability("unavailable", exc.code)
        return Availability("unknown", "accessibility bus not checked")
