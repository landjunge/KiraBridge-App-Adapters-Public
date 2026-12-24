"""One adapter per scriptable app, generated from that app's scripting dictionary.

The host picks the app; a card only names dictionary terms and objects. Permissions are
therefore per app. Objects are addressed from the application downwards:
``[{"class": "folder", "name": "Test"}, {"class": "note", "id": "..."}]``; ``[]`` is the app.
"""

from __future__ import annotations

import ctypes
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

from .. import sdef
from ..core import Adapter, Availability, HostError, NotDispatched, Param
from ..transport import parse_json, worker

DRIVER = Path(__file__).with_name("apple_driver.js")
# Nothing was executed: not permitted, consent needed, app not running.
_NOT_EXECUTED = {-1743: "permission_missing", -1744: "permission_missing",
                 -600: "app_not_running",
                 # The app has no handler for this event.
                 -1708: "not_supported", -1717: "not_supported",
                 100001: "target_not_unique"}
_CONSENT = {0: "granted", -1743: "denied", -1744: "consent_required", -600: "not_running"}
# Every command of these apps can run code.
_CODE_APPS = ("com.apple.Terminal", "com.apple.ScriptEditor2", "com.apple.shortcuts",
              "com.apple.shortcuts.events", "com.apple.dt.Xcode", "com.apple.Automator")
_CODE_COMMANDS = ("do script", "do JavaScript", "do shell script", "run")
_SEND_COMMANDS = ("send", "email contents", "submit")
_DESTRUCTIVE = re.compile(r"delete|remove|empty|erase|quit|close|log out|restart|shut down")
_UNSAFE_URL = re.compile(r"^\s*(javascript|data):", re.I)
REF_PREFIX = "kbref:"
# Which container a class is made in or moved to; anything else lives in a folder.
_CONTAINER = {"event": "calendar", "reminder": "list", "list": "account"}
# Classes the application does not list itself: an id alone does not address them.
_NESTED = ("event",)
SYSTEM_EVENTS = "com.apple.systemevents"
CONTACTS = "com.apple.AddressBook"
# Contact details hang below a person.
_DETAILS = ("email", "phone", "url", "address", "custom date", "related name", "social profile")
_UNDELETABLE = ("address", "custom date", "social profile")
_CONTACT_DATES = {("person", "birth date"), ("custom date", "value")}
# Images and documents have no id there: cards give the file name.
_NAMED_APPS = {"com.apple.imageevents": "image", "com.apple.QuickTimePlayerX": "document"}
# Calendar does not let a calendar's identifier be read: cards name calendars.
_BY_NAME = ("calendar",)
# Short card parameters for properties that ``make`` sets.
_ALIASES = {"event": {"start": "start date", "end": "end date"}, "reminder": {"due": "due date"}}


def encode_ref(chain: list) -> str:
    """An object path as one string, for callers that pass objects as strings."""
    return REF_PREFIX + json.dumps(chain, separators=(",", ":"), ensure_ascii=False)


def decode_ref(text: str) -> list:
    try:
        chain = json.loads(text.removeprefix(REF_PREFIX))
    except ValueError as exc:
        raise NotDispatched("invalid_parameter", "broken object reference") from exc
    if not text.startswith(REF_PREFIX) or not isinstance(chain, list):
        raise NotDispatched("invalid_parameter", "not an object reference")
    return chain


def _date(value: str) -> dict:
    try:
        parsed = datetime.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise NotDispatched("invalid_parameter", "date must be ISO 8601") from exc
    if parsed.tzinfo is None:
        raise NotDispatched("invalid_parameter", "date needs a time zone offset")
    return {"$date": parsed.isoformat()}


def jxa_name(term: str) -> str:
    """``current tab`` -> ``currentTab``; a leading acronym such as ``URL`` -> ``url``."""
    words = term.split()
    return "".join(
        (w[0].upper() + w[1:]) if i else (w.lower() if w.isupper() else w[0].lower() + w[1:])
        for i, w in enumerate(words)
    )


def command_tier(bundle_id: str, command: str) -> str:
    # "open" on these can start programs and scripts.
    opens = command == "open" and bundle_id in ("com.apple.finder", "com.apple.systemevents")
    if bundle_id in _CODE_APPS or command in _CODE_COMMANDS or opens:
        return "code"
    if command in _SEND_COMMANDS:
        return "send"
    if _DESTRUCTIVE.search(command):
        return "destructive"
    return "execute"


def automation_consent(bundle_id: str) -> str:
    """Ask macOS whether Apple events to the app are allowed, without prompting or launching."""
    if sys.platform != "darwin":
        raise NotDispatched("platform")

    class AEDesc(ctypes.Structure):
        _pack_ = 2
        _fields_ = [("kind", ctypes.c_uint32), ("data", ctypes.c_void_p)]

    lib = ctypes.CDLL("/System/Library/Frameworks/CoreServices.framework/CoreServices")
    lib.AECreateDesc.argtypes = [ctypes.c_uint32, ctypes.c_char_p, ctypes.c_long,
                                 ctypes.POINTER(AEDesc)]
    lib.AEDeterminePermissionToAutomateTarget.argtypes = [
        ctypes.POINTER(AEDesc), ctypes.c_uint32, ctypes.c_uint32, ctypes.c_ubyte]
    lib.AEDeterminePermissionToAutomateTarget.restype = ctypes.c_int32
    lib.AEDisposeDesc.argtypes = [ctypes.POINTER(AEDesc)]
    fourcc = lambda s: int.from_bytes(s.encode("ascii"), "big")  # noqa: E731
    encoded, target = bundle_id.encode(), AEDesc()
    if lib.AECreateDesc(fourcc("bund"), encoded, len(encoded), ctypes.byref(target)):
        raise HostError("apple_event_error")
    try:
        status = lib.AEDeterminePermissionToAutomateTarget(
            ctypes.byref(target), fourcc("****"), fourcc("****"), 0)
    finally:
        lib.AEDisposeDesc(ctypes.byref(target))
    return _CONSENT.get(status, f"error_{status}")


class AppleEventsAdapter(Adapter):
    interface = "Apple events (scripting dictionary)"
    platforms = ("darwin",)

    def __init__(self, bundle_id: str, dictionary: dict, osascript: str = "/usr/bin/osascript"):
        super().__init__()
        self.bundle_id = bundle_id
        self.dictionary = dictionary
        self.osascript = osascript
        self.id = f"macos.apple-events.{bundle_id.lower()}"
        where = {"object": Param("array")}
        prop = {**where, "property": Param(max_length=80)}
        element = {**where, "element": Param(max_length=80)}
        to = Param("array", required=False)
        self.add("consent", "read", lambda p, t: {"consent": automation_consent(bundle_id)})
        self.add("get", "read", self._get, prop)
        self.add("count", "read", self._elements("count"), element)
        self.add("list", "read", self._elements("list"),
                 {**element, "limit": Param("integer", required=False)})
        self.add("exists", "read", self._exists, where)
        self.add("launch", "execute", lambda p, t: self._send({"verb": "launch"}, t))
        self.add("set", "write", self._set, {**prop, "value": Param("any")})
        self.add("make", "write", self._make,
                 {"class": Param(max_length=80), "at": to,
                  "properties": Param("object", required=False)})
        self.add("duplicate", "write", self._relocate("duplicate"), {**where, "to": to})
        self.add("move", "write", self._relocate("move"), {**where, "to": Param("array")})
        self.add("delete", "write", self._relocate("delete"), where, tier="destructive")
        for name in sorted(dictionary["commands"]):
            # These verbs have their own checked operations above.
            if name in ("count", "exists", "make", "delete", "duplicate", "move", "get", "set"):
                continue
            slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
            self.add(f"command.{slug}", "execute", self._command(name),
                     {"direct": Param("any", required=False),
                      "arguments": Param("object", required=False)},
                     tier=command_tier(bundle_id, name))

    @classmethod
    def for_app(cls, app_path: str | Path, **kwargs) -> AppleEventsAdapter:
        data = sdef.load(app_path)
        if data is None:
            raise NotDispatched("no_scripting_dictionary", str(app_path))
        return cls(sdef.app_info(app_path)["CFBundleIdentifier"], sdef.parse(data), **kwargs)

    # Translation of dictionary terms into driver steps. Unknown terms never reach the app.

    def _class(self, name: str) -> dict:
        entry = self.dictionary["classes"].get(name)
        if entry is None:
            raise NotDispatched("invalid_parameter", f"unknown class: {name}")
        return entry

    def _steps(self, chain: list, change: bool = False) -> tuple[list, str]:
        """Returns driver steps and the class of the addressed object.

        ``change`` forbids positions: which object is first follows focus and sorting.
        """
        steps, current = [], "application"
        if len(chain) > 12:
            raise NotDispatched("invalid_parameter", "object path too deep")
        for step in chain:
            if not isinstance(step, dict):
                raise NotDispatched("invalid_parameter", "object step must be a mapping")
            if set(step) == {"property"}:
                spec = sdef.inherited(self.dictionary, current, "properties").get(step["property"])
                if not spec:
                    raise NotDispatched("invalid_parameter",
                                        f"{current} has no property {step['property']}")
                steps.append({"property": jxa_name(step["property"])})
                current = spec["type"]
                continue
            if set(step) == {"path"} and self.bundle_id == "com.apple.finder":
                if not str(step["path"]).startswith("/"):
                    raise NotDispatched("invalid_parameter", "path must be absolute")
                steps, current = [{"path": step["path"]}], "item"
                continue
            selector = set(step) - {"class"}
            allowed = {"id", "name", "index", "uid"}
            if "class" not in step or len(selector) != 1 or not selector <= allowed:
                raise NotDispatched("invalid_parameter",
                                    "step needs class and one of id, uid, name, index")
            key = selector.pop()
            # An XML file has exactly one root element: position 0 cannot mean another one.
            xml_root = (self.bundle_id == SYSTEM_EVENTS and current == "XML file"
                        and step["class"] == "XML element" and step.get("index") == 0)
            if key == "index" and change and not xml_root:
                raise NotDispatched("invalid_parameter",
                                    "address by id or unique name for anything but reading")
            value = step[key]
            if isinstance(value, bool) or not isinstance(value, (str, int)):
                raise NotDispatched("invalid_parameter", f"bad {key}")
            current = step["class"]
            element = jxa_name(self._class(current)["plural"])
            if key == "uid":
                if "uid" not in sdef.inherited(self.dictionary, current, "properties"):
                    raise NotDispatched("invalid_parameter", f"{current} has no uid")
                key = "id"  # JXA's id of such an object is its uid.
            steps.append({"element": element, key: value})
        return steps, current

    def _property(self, chain: list, name: str, write: bool) -> tuple[list, str]:
        steps, current = self._steps(chain, change=write)
        spec = sdef.inherited(self.dictionary, current, "properties").get(name)
        # Every object answers these, although most dictionaries omit them.
        standard = ("class", "id")
        if current == "application":
            standard += ("name", "version", "frontmost")
        if spec is None and not write and name in standard:
            spec = {"writable": False}
        if spec is None or (write and not spec["writable"]):
            verb = "writable " if write else ""
            raise NotDispatched("invalid_parameter", f"{current} has no {verb}property {name}")
        return steps, jxa_name(name)

    def _value(self, value, key: str = "", depth: int = 0):
        """Card values. ``$path``, ``$date`` and ``$object`` mark typed values."""
        if depth > 6:
            raise NotDispatched("invalid_parameter", "value nested too deeply")
        if isinstance(value, list):
            return [self._value(v, key, depth + 1) for v in value]
        if isinstance(value, dict):
            if set(value) == {"$object"} and isinstance(value["$object"], list):
                return {"$object": self._steps(value["$object"], change=True)[0]}
            if set(value) == {"$path"} and str(value["$path"]).startswith("/"):
                return value
            if set(value) == {"$date"} and isinstance(value["$date"], str):
                return value
            if any(k.startswith("$") for k in value):
                raise NotDispatched("invalid_parameter", "unknown typed value")
            return {jxa_name(k): self._value(v, k, depth + 1) for k, v in value.items()}
        # A javascript: URL would turn a property write into code execution.
        if isinstance(value, str) and _UNSAFE_URL.match(value) and "url" in key.lower():
            raise NotDispatched("invalid_parameter", "script URLs are not allowed")
        return value

    def _send(self, request: dict, timeout: float):
        request = {**request, "bundle_id": self.bundle_id}
        argv = [self.osascript, "-l", "JavaScript", str(DRIVER), "--serve"]
        reply = parse_json(worker(self.bundle_id, argv).request(request, timeout))
        if reply.get("ok"):
            return self._referenced(reply.get("value"))
        code, detail = reply.get("code"), f"{reply.get('code')}: {reply.get('error')}"
        if code in _NOT_EXECUTED:
            raise NotDispatched(_NOT_EXECUTED[code], detail)
        if reply.get("phase") == "resolve" and code != -1712:
            raise NotDispatched("target_missing", detail)
        raise HostError("apple_event_error", detail)

    def _referenced(self, value) -> dict:
        """Turn the driver's id chains into object references the caller can pass back."""
        classes = {jxa_name(c["plural"]): name for name, c in self.dictionary["classes"].items()}

        def reference(item):
            if not (isinstance(item, dict) and "chain" in item):
                return item, None
            steps = []
            for element, identifier in item["chain"]:
                name = classes.get(element)
                if name is None:
                    return {"id": item["id"]}, None
                uid = "uid" in sdef.inherited(self.dictionary, name, "properties")
                steps.append({"class": name, "uid" if uid else "id": identifier})
            return {"id": item["id"]}, encode_ref(steps)

        if isinstance(value, list):
            pairs = [reference(v) for v in value]
            out = {"value": [p[0] for p in pairs]}
            if any(p[1] for p in pairs):
                out["refs"] = [p[1] for p in pairs]
            return out
        plain, ref = reference(value)
        return {"value": plain, "ref": ref} if ref else {"value": plain}

    def _property_value(self, class_name: str, name: str, value):
        """Card value for a property; date properties accept plain ISO 8601 strings."""
        spec = sdef.inherited(self.dictionary, class_name, "properties").get(name) or {}
        kinds = str(spec.get("type", "")).split("/")
        if isinstance(value, dict) and set(value) == {"$date"}:
            return _date(value["$date"])
        # "date/missing value" is a date; "text/date" stays as given.
        if "date" in kinds and "text" not in kinds and value is not None:
            return _date(value)
        return self._value(value, name)

    def _get(self, params, timeout):
        steps, prop = self._property(params["object"], params["property"], write=False)
        return self._send({"verb": "get", "object": steps, "property": prop}, timeout)

    def _set(self, params, timeout):
        steps, prop = self._property(params["object"], params["property"], write=True)
        current = self._steps(params["object"])[1]
        value = self._property_value(current, params["property"], params["value"])
        return self._send(
            {"verb": "set", "object": steps, "property": prop, "value": value}, timeout)

    def _elements(self, verb: str):
        def handle(params, timeout):
            steps, current = self._steps(params["object"])
            name = params["element"]
            if name not in sdef.inherited(self.dictionary, current, "elements"):
                raise NotDispatched("invalid_parameter", f"{current} has no element {name}")
            limit = min(max(params.get("limit", 100), 0), 500)
            return self._send({"verb": verb, "object": steps, "limit": limit,
                               "element": jxa_name(self._class(name)["plural"])}, timeout)

        return handle

    def _exists(self, params, timeout):
        return self._send({"verb": "exists", "object": self._steps(params["object"])[0]}, timeout)

    def _make(self, params, timeout):
        plural = jxa_name(self._class(params["class"])["plural"])
        request = {"verb": "make", "class": jxa_name(params["class"]), "element": plural}
        if "at" in params:
            request["to"] = self._steps(params["at"], change=True)[0]
        if "properties" in params:
            known = sdef.inherited(self.dictionary, params["class"], "properties")
            unknown = set(params["properties"]) - set(known)
            if unknown:
                raise NotDispatched("invalid_parameter", f"unknown properties: {sorted(unknown)}")
            request["properties"] = {
                jxa_name(k): self._property_value(params["class"], k, v)
                for k, v in params["properties"].items()}
        return self._send(request, timeout)

    def _relocate(self, verb: str):
        def handle(params, timeout):
            steps, current = self._steps(params["object"], change=True)
            if verb == "move" and self.bundle_id == "com.apple.iCal" and current == "event":
                # Observed: Calendar answers -10025 and the event is gone.
                raise NotDispatched("invalid_parameter",
                                    "Calendar destroys events moved between calendars")
            if verb == "delete" and self.bundle_id == CONTACTS and current in _UNDELETABLE:
                # Observed: success or -10000, and the entry stays.
                raise NotDispatched("invalid_parameter", f"Contacts cannot delete a {current}")
            if not steps:
                raise NotDispatched("invalid_parameter", "the application itself is no target")
            request = {"verb": verb, "object": steps}
            if "to" in params:
                request["to"] = self._steps(params["to"], change=True)[0]
            return self._send(request, timeout)

        return handle

    def _command(self, name: str):
        spec = self.dictionary["commands"][name]

        def handle(params, timeout):
            request = {"verb": "command", "command": jxa_name(name)}
            arguments = params.get("arguments", {})
            unknown = set(arguments) - set(spec["params"])
            missing = {k for k, v in spec["params"].items() if not v["optional"]} - set(arguments)
            if unknown or missing:
                raise NotDispatched("invalid_parameter",
                                    f"unknown: {sorted(unknown)}, missing: {sorted(missing)}")
            if "direct" in params:
                if spec["direct"] is None:
                    raise NotDispatched("invalid_parameter", "command takes no direct value")
                # "open location" takes the URL as its direct value.
                key = "url" if "location" in name or "URL" in (spec["direct"] or "") else ""
                request["direct"] = self._value(params["direct"], key)
                if name in ("open", "import"):
                    self._require_files(params["direct"])
            if arguments:
                request["args"] = {jxa_name(k): self._value(v, k) for k, v in arguments.items()}
            return self._send(request, timeout)

        return handle

    @staticmethod
    def _require_files(direct) -> None:
        for item in direct if isinstance(direct, list) else [direct]:
            if isinstance(item, dict) and "$path" in item and not os.path.exists(item["$path"]):
                raise NotDispatched("target_missing", "no such file")

    def _probe(self):
        state = automation_consent(self.bundle_id)
        if state == "granted":
            return Availability("available", "consent granted")
        if state == "denied":
            return Availability("unavailable", "consent denied")
        return Availability("unknown", state)


def _system_events_object(cls: str, values: dict, key: str = "object") -> list:
    """Disk items are named by POSIX path; plist and XML items hang below their file."""
    path = values[key]
    if not isinstance(path, str) or not path.startswith("/"):
        raise NotDispatched("invalid_parameter",
                            "System Events objects are addressed by absolute path")

    def named(class_name, name):
        return {"class": class_name, "name": name}

    if cls == "property list item":
        chain = [named("property list file", path)]
        return [*chain, named(cls, values["item"])] if "item" in values else chain
    if cls in ("XML element", "XML attribute"):
        chain = [named("XML file", path), {"class": "XML element", "index": 0}]
        if "element" in values:
            chain.append(named("XML element", values["element"]))
        if "attribute" in values:
            chain.append(named("XML attribute", values["attribute"]))
        return chain
    return [named(cls, path)]


def _system_events_route(route: dict, values: dict) -> tuple[str, dict]:
    command, cls = route["command"], route["class"]
    if command == "make":
        properties = {k: v for k, v in values.items() if k != "container"}
        outer = cls if cls in ("property list item", "XML element") else "folder"
        at = _system_events_object(outer, {"object": values["container"]})
        return command, {"class": cls, "properties": properties, "at": at}
    params = {"object": _system_events_object(cls, values)}
    if command in ("get", "set"):
        params["property"] = route["property"]
    if command == "set":
        params["value"] = values["value"]
    if command in ("move", "duplicate") and "container" in values:
        params["to"] = _system_events_object("folder", values, "container")
    return command, params


def _contacts_route(route: dict, values: dict) -> tuple[str, dict]:
    command, cls = route["command"], route["class"]

    def ref(class_name, identifier):
        return {"class": class_name, "id": identifier}

    def typed(prop, value):
        return {"$date": value} if (cls, prop) in _CONTACT_DATES else value

    if command == "make":
        owner = "person" if cls in _DETAILS else "group"
        # Card parameter names cannot hold spaces: first_name means "first name".
        properties = {k.replace("_", " "): typed(k.replace("_", " "), v)
                      for k, v in values.items() if k != "container"}
        return command, {"class": cls, "at": [ref(owner, values["container"])],
                         "properties": properties}
    if command in ("add", "remove"):
        key = "to" if command == "add" else "from"
        return f"command.{command}", {
            "direct": {"$object": [ref("person", values["object"])]},
            "arguments": {key: {"$object": [ref("group", values["container"])]}}}
    if cls in _DETAILS:
        chain = [ref("person", values["object"])]
        if "item" in values:
            chain.append(ref(cls, values["item"]))
    else:
        chain = [ref(cls, values["object"])]
    params = {"object": chain}
    if command in ("get", "set"):
        params["property"] = route["property"]
    if command == "set":
        params["value"] = typed(route["property"], values["value"])
    return command, params


def _named_route(cls: str, route: dict, values: dict) -> tuple[str, dict]:
    command = route["command"]
    if command not in ("get", "set", "exists") or route["class"] != cls:
        raise NotDispatched("invalid_parameter", f"no translation for {command} here")
    params = {"object": [{"class": cls, "name": values["object"]}]}
    if command in ("get", "set"):
        params["property"] = route["property"]
    if command == "set":
        params["value"] = values["value"]
    return command, params


def _photos_command(command: str, values: dict) -> tuple[str, dict]:
    def item(cls, key):
        return {"$object": [{"class": cls, "id": values[key]}]}

    if command == "import":
        return "command.import", {
            "direct": [{"$path": values["file"]}],
            "arguments": {"into": item("album", "container"), "skip check duplicates": True}}
    if command == "add":
        return "command.add", {"direct": [item("media item", "object")],
                               "arguments": {"to": item("album", "container")}}
    return "command.export", {
        "direct": [item("media item", "object")],
        "arguments": {"to": {"$path": values["folder"]},
                      "using originals": str(values["originals"]).lower() == "true"}}


def from_atlas_route(route: dict, values: dict,
                     bundle_id: str | None = None) -> tuple[str, dict]:
    """Translate an App Atlas ``apple_event`` route into (operation, parameters).

    ``object`` and ``container`` are strings: a ``kbref:`` reference (from ``make``/``list``
    results or ``encode_ref``), an absolute path (Finder) or an object id; a list is taken as
    an object path. An event given by its uid needs ``container``, its calendar.

    With ``bundle_id`` System Events, ``object`` and ``container`` are absolute paths, and
    ``item``, ``element``, ``attribute`` name what hangs below a plist or XML file.
    """
    if bundle_id == SYSTEM_EVENTS:
        return _system_events_route(route, values)
    if bundle_id == CONTACTS:
        return _contacts_route(route, values)
    if (bundle_id == "com.apple.Photos" and route["class"] == "media item"
            and route["command"] in ("import", "export", "add")):
        return _photos_command(route["command"], values)
    if bundle_id in _NAMED_APPS:
        return _named_route(_NAMED_APPS[bundle_id], route, values)

    def ref(class_name: str, value) -> list:
        if isinstance(value, list):
            return value
        if value.startswith(REF_PREFIX):
            return decode_ref(value)
        if value.startswith("/"):
            return [{"path": value}]
        return [{"class": class_name, "name" if class_name in _BY_NAME else "id": value}]

    command, cls = route["command"], route["class"]
    container_class = _CONTAINER.get(cls, "folder")

    def target() -> list:
        value = values["object"]
        nested = cls in _NESTED and isinstance(value, str) and not value.startswith(REF_PREFIX)
        if not nested:
            return ref(cls, value)
        if command == "move":  # there 'container' is the destination, not the origin
            raise NotDispatched("invalid_parameter", f"moving a {cls} needs its reference")
        outer = values.get("container", values.get(container_class))
        if outer is None:
            raise NotDispatched("invalid_parameter",
                                f"a {cls} id needs its {container_class} in 'container'")
        return [*ref(container_class, outer), {"class": cls, "uid": value}]

    if command in ("get", "set"):
        params = {"object": target(), "property": route["property"]}
        if command == "set":
            params["value"] = values["value"]
        return command, params
    if command == "make":
        # Card parameter names cannot hold spaces: start_date means "start date".
        aliases = _ALIASES.get(cls, {})
        properties = {aliases.get(k, k.replace("_", " ")): v
                      for k, v in values.items() if k != "container"}
        params = {"class": cls, "properties": properties}
        if "container" in values:
            params["at"] = ref(container_class, values["container"])
        return "make", params
    params = {"object": target()}
    if command == "move":
        params["to"] = ref(container_class, values["container"])
    return command, params
