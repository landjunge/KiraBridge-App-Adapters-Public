"""Write round trip in Notes on two test folders it creates and removes again.

Needs Notes running and Automation consent. The deleted test note stays in
"Recently Deleted" for 30 days. Run: uv run python tests/native/macos/notes_roundtrip.py
"""

import uuid

from kirabridge_app_adapters import invoke, permission
from kirabridge_app_adapters.adapters.apple_events import AppleEventsAdapter, automation_consent

adapter = AppleEventsAdapter.for_app("/System/Applications/Notes.app")


def call(op, params, expect="ok"):
    grants = {permission(adapter, adapter.operations[op])}
    result = invoke(adapter, op, params, grants=grants, timeout=60)
    print(f"{op:9} {result.status:11} {result.detail or str(result.data)[:100]}")
    assert result.status == expect, result
    return result.data


def main():
    if (state := automation_consent("com.apple.Notes")) != "granted":
        raise SystemExit(f"skipped: {state}")
    tag = uuid.uuid4().hex[:6]
    folders, note = [], None
    try:
        for side in "AB":
            made = call("make", {"class": "folder",
                                 "properties": {"name": f"KBAA-Test-{tag}-{side}"}})
            folders.append([{"class": "folder", "id": made["value"]["id"]}])
        made = call("make", {"class": "note", "at": folders[0],
                             "properties": {"body": f"<div>Probe-{tag}</div>"}})
        note = [{"class": "note", "id": made["value"]["id"]}]
        assert call("get", {"object": note, "property": "name"})["value"] == f"Probe-{tag}"
        call("set", {"object": note, "property": "body", "value": f"<div>Neu-{tag}</div>"})
        text = call("get", {"object": note, "property": "plaintext"})["value"]
        assert text.strip() == f"Neu-{tag}"
        nowhere = [{"class": "folder", "id": "x-coredata://none/ICFolder/p99999999"}]
        call("move", {"object": note, "to": nowhere}, expect="rejected")
        call("make", {"class": "note", "at": nowhere, "properties": {"body": "x"}},
             expect="rejected")
        call("move", {"object": note, "to": folders[1]})
        assert call("count", {"object": folders[1], "element": "note"}) == {"value": 1}
        assert call("count", {"object": folders[0], "element": "note"}) == {"value": 0}
        call("duplicate", {"object": note}, expect="unavailable")
        gone = [{"class": "note", "id": "x-coredata://none/ICNote/p99999999"}]
        assert call("exists", {"object": gone}) == {"value": False}
        call("set", {"object": gone, "property": "body", "value": "x"}, expect="rejected")
    finally:
        if note:
            call("delete", {"object": note})
        for folder in folders:
            if call("exists", {"object": folder})["value"]:
                call("delete", {"object": folder})
            assert call("exists", {"object": folder}) == {"value": False}
    print("PASS")


if __name__ == "__main__":
    main()
