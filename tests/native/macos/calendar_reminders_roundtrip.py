"""Write round trips in Calendar and Reminders inside containers named KBAA-Test.

Needs both apps running with Automation consent. Events carry no alarms or attendees.
Run: uv run python tests/native/macos/calendar_reminders_roundtrip.py
"""

import time

from kirabridge_app_adapters import invoke, permission
from kirabridge_app_adapters.adapters.apple_events import (
    AppleEventsAdapter,
    automation_consent,
    decode_ref,
    from_atlas_route,
)

NAME = "KBAA-Test"


def caller(adapter):
    def call(op, params, expect="ok"):
        grants = {permission(adapter, adapter.operations[op])}
        result = invoke(adapter, op, params, grants=grants, timeout=60)
        print(f"  {op:6} {result.status:8} {result.detail[:80]}")
        assert result.status == expect, result
        return result.data

    def route(command, cls, values, prop=None, expect="ok"):
        spec = {"command": command, "class": cls, **({"property": prop} if prop else {})}
        return call(*from_atlas_route(spec, values), expect=expect)

    return call, route


def remove_container(adapter, chain):
    """Delete the test container; Calendar refuses deletion by id (-10000), not by name."""
    grants = {f"app-adapters:{adapter.id}:{t}" for t in ("read", "destructive")}
    by_name = [{"class": chain[-1]["class"], "name": NAME}]
    for target in (chain, by_name, by_name):
        if invoke(adapter, "exists", {"object": by_name}, grants=grants).data == {"value": False}:
            return
        result = invoke(adapter, "delete", {"object": target}, grants=grants)
        print(f"  remove container: {result.status} {result.detail[:60]}")
        time.sleep(3)
    assert invoke(adapter, "exists", {"object": by_name}, grants=grants).data == {
        "value": False}, f"left behind: the {NAME} container"


def calendar():
    adapter = AppleEventsAdapter.for_app("/System/Applications/Calendar.app")
    call, route = caller(adapter)
    by_name = [{"class": "calendar", "name": NAME}]
    if call("exists", {"object": by_name})["value"]:
        raise SystemExit(f"a calendar {NAME} already exists; remove it first")
    made = call("make", {"class": "calendar", "properties": {"name": NAME}})
    chain = decode_ref(made["ref"])
    try:
        event = route("make", "event", {
            "container": made["ref"], "summary": "KBAA-probe",
            "start_date": "2020-01-02T10:00:00+00:00",
            "end_date": "2020-01-02T11:00:00+00:00"})
        ref, uid = event["ref"], event["value"]["id"]
        assert decode_ref(ref)[-1] == {"class": "event", "uid": uid}, decode_ref(ref)
        listed = call("list", {"object": chain, "element": "event"})
        assert listed["value"] == [{"id": uid}], listed
        assert decode_ref(listed["refs"][0]) == decode_ref(ref), listed
        assert route("get", "event", {"object": ref}, "uid")["value"] == uid
        assert route("get", "event", {"object": uid, "container": made["ref"]},
                     "summary")["value"] == "KBAA-probe"
        route("set", "event", {"object": ref, "value": "KBAA-changed"}, "summary")
        assert route("get", "event", {"object": ref}, "summary")["value"] == "KBAA-changed"
        start = route("get", "event", {"object": ref}, "start date")["value"]
        assert start.startswith("2020-01-02T10:00"), start
        gone = {"object": "00000000-0000-0000-0000-000000000000", "container": made["ref"]}
        route("get", "event", gone, "summary", expect="rejected")
        # The argument forms of the App Atlas cards: calendar by name, short date names.
        second = route("make", "event", {
            "container": NAME, "summary": "KBAA-card", "start": "2020-01-03T10:00:00Z",
            "end": "2020-01-03T11:00:00Z"})
        card = {"object": second["value"]["id"], "calendar": NAME}
        assert route("get", "event", card, "summary")["value"] == "KBAA-card"
        route("delete", "event", card)
        assert not route("exists", "event", card)["value"]
        route("delete", "event", {"object": ref})
        assert not route("exists", "event", {"object": ref})["value"]
    finally:
        remove_container(adapter, chain)
    print("PASS calendar")


def reminders():
    adapter = AppleEventsAdapter.for_app("/System/Applications/Reminders.app")
    call, route = caller(adapter)
    by_name = [{"class": "list", "name": NAME}]
    if call("exists", {"object": by_name})["value"]:
        raise SystemExit(f"a list {NAME} already exists; remove it first")
    made = call("make", {"class": "list", "properties": {"name": NAME}})
    chain = decode_ref(made["ref"])
    try:
        item = route("make", "reminder", {"container": made["ref"], "name": "KBAA-probe"})
        ref = item["ref"]
        assert route("get", "reminder", {"object": ref}, "name")["value"] == "KBAA-probe"
        assert route("get", "reminder", {"object": item["value"]["id"]},
                     "name")["value"] == "KBAA-probe"
        listed = call("list", {"object": chain, "element": "reminder"})
        assert [decode_ref(r)[-1]["id"] for r in listed["refs"]] == [item["value"]["id"]]
        assert route("get", "reminder", {"object": listed["refs"][0]},
                     "name")["value"] == "KBAA-probe"
        route("set", "reminder", {"object": ref, "value": True}, "completed")
        assert route("get", "reminder", {"object": ref}, "completed")["value"] is True
        assert call("count", {"object": chain, "element": "reminder"}) == {"value": 1}
        due = route("make", "reminder", {
            "container": made["ref"], "name": "KBAA-due", "body": "KBAA",
            "due": "2099-05-04T10:00:00Z"})["value"]["id"]
        assert route("get", "reminder", {"object": due}, "due date")["value"].startswith(
            "2099-05-04T10:00")
        route("delete", "reminder", {"object": due})
        route("delete", "reminder", {"object": ref})
        assert not route("exists", "reminder", {"object": ref})["value"]
    finally:
        remove_container(adapter, chain)
    print("PASS reminders")


if __name__ == "__main__":
    for app, check in (("com.apple.iCal", calendar), ("com.apple.reminders", reminders)):
        if (state := automation_consent(app)) == "granted":
            check()
        else:
            print(f"skipped {app}: {state}")
