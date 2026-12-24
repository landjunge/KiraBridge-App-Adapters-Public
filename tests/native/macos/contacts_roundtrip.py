"""Contacts through the App Atlas argument forms, with one test person and group.

Needs Contacts running with Automation consent. Everything made is named KBAA and removed.
Run: uv run python tests/native/macos/contacts_roundtrip.py
"""

from kirabridge_app_adapters import invoke, permission
from kirabridge_app_adapters.adapters.apple_events import (
    CONTACTS,
    AppleEventsAdapter,
    automation_consent,
    from_atlas_route,
)

NAME = "KBAA-Test"


def main():
    if (state := automation_consent(CONTACTS)) != "granted":
        print(f"skipped: {state}")
        return
    adapter = AppleEventsAdapter.for_app("/System/Applications/Contacts.app")

    def call(op, params, expect="ok"):
        grants = {permission(adapter, adapter.operations[op])}
        result = invoke(adapter, op, params, grants=grants, timeout=60)
        print(f"  {op:14} {result.status:8} {result.detail[:70]}")
        assert result.status == expect, result
        return result.data

    def route(command, cls, values, prop=None, expect="ok"):
        spec = {"command": command, "class": cls, **({"property": prop} if prop else {})}
        return call(*from_atlas_route(spec, values, CONTACTS), expect=expect)

    named = [{"class": "group", "name": NAME}]
    if call("exists", {"object": named})["value"]:
        raise SystemExit(f"a group {NAME} already exists; remove it first")
    group = person = None
    try:
        group = call("make", {"class": "group", "properties": {"name": NAME}})["value"]["id"]
        person = route("make", "person", {"container": group, "first_name": "KBAA",
                                          "last_name": "Probe"})["value"]["id"]
        for command in ("add", "remove"):
            gone = {"object": "00000000-0000-0000-0000-000000000000:ABPerson",
                    "container": group}
            route(command, "person", gone, expect="rejected")
        mail = route("make", "email", {"container": person, "label": "work",
                                       "value": "kbaa@example.invalid"})["value"]["id"]
        detail = {"object": person, "item": mail}
        assert route("get", "email", detail, "value")["value"] == "kbaa@example.invalid"
        route("set", "person", {"object": person, "value": "1990-04-07T12:00:00Z"}, "birth date")
        birth = route("get", "person", {"object": person}, "birth date")["value"]
        assert birth.startswith("1990-04-07"), birth
        member = {"object": person, "container": group}
        route("add", "person", member)
        members = [{"class": "group", "id": group}]
        assert call("count", {"object": members, "element": "person"}) == {"value": 1}
        route("remove", "person", member)
        route("delete", "email", detail)
        assert not route("exists", "email", detail)["value"]
    finally:
        if person:
            route("delete", "person", {"object": person})
        if group:
            route("delete", "group", {"object": group})
        call("command.save", {})
    assert not route("exists", "person", {"object": person})["value"]
    assert not call("exists", {"object": named})["value"]
    print("PASS contacts")


if __name__ == "__main__":
    main()
