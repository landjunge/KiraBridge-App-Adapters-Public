import json
import shutil
import subprocess
import sys

import pytest
from test_apple_events import call, fake

from kirabridge_app_adapters import NotDispatched, sdef
from kirabridge_app_adapters.adapters.apple_events import (
    DRIVER,
    AppleEventsAdapter,
    decode_ref,
    encode_ref,
    from_atlas_route,
)
from kirabridge_app_adapters.fingerprint import execution_fingerprint
from kirabridge_app_adapters.registry import default_adapters

CALENDAR = sdef.parse(b"""<dictionary><suite>
  <class name="application"><element type="calendar"/></class>
  <class name="calendar"><property name="name" type="text"/><element type="event"/></class>
  <class name="event"><property name="uid" type="text" access="r"/>
    <property name="summary" type="text"/><property name="start date" type="date"/></class>
</suite></dictionary>""")

posix = pytest.mark.skipif(sys.platform == "win32", reason="shebang stand-in")


def calendar(tmp_path, reply):
    adapter, log = fake(tmp_path, reply)
    adapter.dictionary = CALENDAR
    return adapter, log


CAL = [{"class": "calendar", "id": "C1"}]
EVENT = [*CAL, {"class": "event", "uid": "E1"}]


def test_reference_round_trip():
    assert decode_ref(encode_ref(EVENT)) == EVENT
    for broken in ("kbref:{", "kbref:{}", "[]"):
        with pytest.raises(NotDispatched):
            decode_ref(broken)


@pytest.mark.parametrize(("cls", "container"), [
    ("reminder", "list"), ("note", "folder")])
def test_container_class_follows_the_object(cls, container):
    op, params = from_atlas_route({"command": "make", "class": cls}, {"container": "X"})
    assert (op, params["at"]) == ("make", [{"class": container, "id": "X"}])


# Argument forms of the App Atlas cards for Calendar and Reminders.
NAMED = [{"class": "calendar", "name": "Name"}]
NAMED_EVENT = [*NAMED, {"class": "event", "uid": "U"}]
R, L = [{"class": "reminder", "id": "R"}], [{"class": "list", "id": "L"}]
T0, T1 = "2099-05-04T10:00:00Z", "2099-05-04T11:00:00Z"


@pytest.mark.parametrize(("route", "values", "expected"), [
    (("get", "event", "summary"), {"object": "U", "calendar": "Name"},
     ("get", {"object": NAMED_EVENT, "property": "summary"})),
    (("exists", "calendar", None), {"object": "Name"}, ("exists", {"object": NAMED})),
    (("delete", "event", None), {"object": "U", "calendar": "Name"},
     ("delete", {"object": NAMED_EVENT})),
    (("make", "event", None), {"container": "Name", "summary": "S", "start": T0, "end": T1},
     ("make", {"class": "event", "at": NAMED,
               "properties": {"summary": "S", "start date": T0, "end date": T1}})),
    (("make", "reminder", None), {"container": "L", "name": "N", "body": "T", "due": T0},
     ("make", {"class": "reminder", "at": L,
               "properties": {"name": "N", "body": "T", "due date": T0}})),
    (("make", "list", None), {"container": "A", "name": "N"},
     ("make", {"class": "list", "at": [{"class": "account", "id": "A"}],
               "properties": {"name": "N"}})),
    (("move", "reminder", None), {"object": "R", "container": "L"},
     ("move", {"object": R, "to": L})),
])
def test_card_argument_forms(route, values, expected):
    command, cls, prop = route
    spec = {"command": command, "class": cls, **({"property": prop} if prop else {})}
    assert from_atlas_route(spec, values) == expected


def test_contacts_forms():
    def route(command, cls, values, prop=None):
        spec = {"command": command, "class": cls, **({"property": prop} if prop else {})}
        return from_atlas_route(spec, values, "com.apple.AddressBook")

    person, group = {"class": "person", "id": "P"}, {"class": "group", "id": "G"}
    email = [person, {"class": "email", "id": "E"}]
    assert route("get", "email", {"object": "P", "item": "E"}, "value") == (
        "get", {"object": email, "property": "value"})
    assert route("make", "email", {"container": "P", "label": "work", "value": "a"}) == (
        "make", {"class": "email", "at": [person], "properties": {"label": "work", "value": "a"}})
    assert route("make", "group", {"container": "G", "name": "n"})[1]["at"] == [group]
    assert route("add", "person", {"object": "P", "container": "G"}) == (
        "command.add", {"direct": {"$object": [person]},
                        "arguments": {"to": {"$object": [group]}}})
    assert route("remove", "person", {"object": "P", "container": "G"})[1]["arguments"] == {
        "from": {"$object": [group]}}
    made = route("make", "person", {"container": "G", "first_name": "a", "birth_date": "T"})[1]
    assert made["properties"] == {"first name": "a", "birth date": {"$date": "T"}}
    birth = route("set", "person", {"object": "P", "value": "T"}, "birth date")[1]
    assert birth["value"] == {"$date": "T"}


@posix
def test_optional_date_properties_are_converted(tmp_path):
    adapter, log = calendar(tmp_path, {"ok": True})
    event = adapter.dictionary["classes"]["event"]["properties"]
    event["start date"]["type"] = "date/missing value"
    params = {"object": EVENT, "property": "start date", "value": "2027-01-12T10:00:00Z"}
    assert call(adapter, "set", params).status == "ok"
    assert set(json.loads(log.read_text())["value"]) == {"$date"}


def test_images_and_documents_go_by_file_name():
    spec = {"command": "get", "class": "image", "property": "dimensions"}
    assert from_atlas_route(spec, {"object": "x.png"}, "com.apple.imageevents") == (
        "get", {"object": [{"class": "image", "name": "x.png"}], "property": "dimensions"})
    spec = {"command": "exists", "class": "document"}
    assert from_atlas_route(spec, {"object": "x.wav"}, "com.apple.QuickTimePlayerX") == (
        "exists", {"object": [{"class": "document", "name": "x.wav"}]})
    with pytest.raises(NotDispatched):
        from_atlas_route({"command": "delete", "class": "image"}, {"object": "x"},
                         "com.apple.imageevents")


def test_photos_commands():
    def route(command, values):
        return from_atlas_route({"command": command, "class": "media item"}, values,
                                "com.apple.Photos")

    album = {"$object": [{"class": "album", "id": "A"}]}
    item = {"$object": [{"class": "media item", "id": "M"}]}
    assert route("import", {"file": "/f.png", "container": "A"}) == ("command.import", {
        "direct": [{"$path": "/f.png"}],
        "arguments": {"into": album, "skip check duplicates": True}})
    assert route("add", {"object": "M", "container": "A"}) == (
        "command.add", {"direct": [item], "arguments": {"to": album}})
    exported = route("export", {"object": "M", "folder": "/o", "originals": "False"})[1]
    assert exported["arguments"] == {"to": {"$path": "/o"}, "using originals": False}


@posix
def test_photos_commands_match_the_dictionary_shape(tmp_path):
    adapter, log = fake(tmp_path, {"ok": True})
    picture = tmp_path / "p.png"
    picture.write_bytes(b"x")
    dictionary = sdef.parse(b"""<dictionary><suite>
      <class name="album"/>
      <command name="import"><direct-parameter type="file"/>
        <parameter name="into" type="album" optional="yes"/>
        <parameter name="skip check duplicates" type="boolean" optional="yes"/></command>
    </suite></dictionary>""")
    adapter = type(adapter)("com.apple.Photos", dictionary, osascript=adapter.osascript)
    adapter.platforms = (sys.platform,)
    op, params = from_atlas_route({"command": "import", "class": "media item"},
                                  {"file": str(picture), "container": "A"}, "com.apple.Photos")
    assert call(adapter, op, params).status == "ok"
    sent = json.loads(log.read_text())
    assert sent["direct"] == [{"$path": str(picture)}]
    assert sent["args"]["skipCheckDuplicates"] is True
    assert sent["args"]["into"] == {"$object": [{"element": "albums", "id": "A"}]}


@posix
@pytest.mark.parametrize("cls", ["address", "custom date", "social profile"])
def test_contacts_entries_the_app_cannot_delete_are_refused(tmp_path, cls):
    dictionary = sdef.parse(f"""<dictionary><suite>
      <class name="person"><element type="{cls}"/></class>
      <class name="{cls}" plural="{cls} entries"/></suite></dictionary>""".encode())
    stand_in, log = fake(tmp_path, {"ok": True})
    adapter = AppleEventsAdapter("com.apple.AddressBook", dictionary, osascript=stand_in.osascript)
    adapter.platforms = (sys.platform,)
    chain = [{"class": "person", "id": "P"}, {"class": cls, "id": "E"}]
    assert call(adapter, "delete", {"object": chain}).status == "rejected"
    assert not log.exists()


def test_system_events_paths(tmp_path):
    def route(command, cls, values, prop="value"):
        spec = {"command": command, "class": cls, "property": prop}
        return from_atlas_route(spec, values, "com.apple.systemevents")[1]

    item = route("get", "property list item", {"object": "/a.plist", "item": "k"})
    assert item["object"] == [{"class": "property list file", "name": "/a.plist"},
                              {"class": "property list item", "name": "k"}]
    made = route("make", "XML element", {"container": "/a.xml", "name": "n", "value": "v"})
    assert made["at"] == [{"class": "XML file", "name": "/a.xml"},
                          {"class": "XML element", "index": 0}]
    moved = route("move", "file", {"object": "/a", "container": "/b"})
    assert moved == {"object": [{"class": "file", "name": "/a"}],
                     "to": [{"class": "folder", "name": "/b"}]}
    with pytest.raises(NotDispatched):
        route("get", "file", {"object": "relative"})


@posix
def test_calendar_refuses_to_move_events(tmp_path):
    adapter, log = calendar(tmp_path, {"ok": True})
    adapter.bundle_id = "com.apple.iCal"
    result = call(adapter, "move", {"object": EVENT, "to": CAL})
    assert result.status == "rejected" and not log.exists(), result


def test_event_needs_its_calendar_and_accepts_references():
    route = {"command": "get", "class": "event", "property": "summary"}
    by_name = [{"class": "calendar", "name": "C1"}, EVENT[-1]]
    assert from_atlas_route(route, {"object": "E1", "container": "C1"})[1]["object"] == by_name
    assert from_atlas_route(route, {"object": encode_ref(EVENT)})[1]["object"] == EVENT
    with pytest.raises(NotDispatched):
        from_atlas_route(route, {"object": "E1"})
    with pytest.raises(NotDispatched):
        from_atlas_route({"command": "move", "class": "event"},
                         {"object": "E1", "container": "C2"})
    made = from_atlas_route({"command": "make", "class": "event"},
                            {"container": encode_ref(CAL), "start_date": "x"})[1]
    assert made["at"] == CAL and made["properties"] == {"start date": "x"}


@posix
def test_uid_and_dates_reach_the_driver(tmp_path):
    adapter, log = calendar(tmp_path, {"ok": True})
    result = call(adapter, "set", {"object": EVENT, "property": "start date",
                                   "value": "2027-01-12T10:15:00+01:00"})
    assert result.status == "ok", result
    sent = json.loads(log.read_text())
    assert sent["object"][-1] == {"element": "events", "id": "E1"}
    assert sent["value"] == {"$date": "2027-01-12T10:15:00+01:00"}


@posix
@pytest.mark.parametrize("value", ["tomorrow", "2027-01-12T10:15:00", 5])
def test_bad_or_zoneless_dates_never_reach_the_app(tmp_path, value):
    adapter, log = calendar(tmp_path, {"ok": True})
    params = {"object": EVENT, "property": "start date", "value": value}
    assert call(adapter, "set", params).status == "rejected"
    assert not log.exists()


@posix
def test_make_returns_a_reference_with_the_uid(tmp_path):
    reply = {"ok": True, "value": {"id": "E1", "chain": [["calendars", "C1"], ["events", "E1"]]}}
    adapter, _ = calendar(tmp_path, reply)
    data = call(adapter, "make", {"class": "event", "at": CAL}).data
    assert data["value"] == {"id": "E1"} and decode_ref(data["ref"]) == EVENT


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS native")
def test_driver_reads_ids_from_references_without_events():
    probe = (DRIVER.read_text().replace("function run(argv)", "function unused(argv)")
             + "const a = Application('com.apple.finder');"
             "JSON.stringify([a.folders.byId('a\"b').files.byId('2'),"
             " a.folders.byName('x').files.byId('2'), a.folders[0]].map(idChain))")
    done = subprocess.run(["/usr/bin/osascript", "-l", "JavaScript", "-e", probe],
                          capture_output=True, text=True, timeout=60)
    assert json.loads(done.stdout) == [[["folders", 'a"b'], ["files", "2"]], None, None], (
        done.stderr)


def test_fingerprint_covers_the_execution_path_and_is_stable(tmp_path):
    adapter = AppleEventsAdapter("com.example.App", CALENDAR)
    first = execution_fingerprint(adapter)
    assert set(first["files"]) == {
        "core.py", "transport.py", "sdef.py", "adapters/apple_events.py",
        "adapters/apple_driver.js"}
    assert execution_fingerprint(adapter) == first
    values = {execution_fingerprint(a)["fingerprint"] for a in default_adapters()}
    assert first["fingerprint"] not in values and len(values) > 1


def test_fingerprint_changes_with_the_driver(tmp_path, monkeypatch):
    from kirabridge_app_adapters import fingerprint

    copy = tmp_path / "pkg"
    shutil.copytree(fingerprint._ROOT, copy)
    monkeypatch.setattr(fingerprint, "_ROOT", copy)
    fingerprint._digest.cache_clear()
    driver = copy / "adapters/apple_driver.js"
    # A Windows checkout may already use CRLF.
    driver.write_bytes(driver.read_bytes().replace(b"\r\n", b"\n"))
    before = fingerprint._digest("adapters/apple_driver.js")
    driver.write_bytes(driver.read_bytes().replace(b"\n", b"\r\n"))
    fingerprint._digest.cache_clear()
    assert fingerprint._digest("adapters/apple_driver.js") == before
    driver.write_bytes(driver.read_bytes() + b"// changed")
    fingerprint._digest.cache_clear()
    assert fingerprint._digest("adapters/apple_driver.js") != before
    fingerprint._digest.cache_clear()
