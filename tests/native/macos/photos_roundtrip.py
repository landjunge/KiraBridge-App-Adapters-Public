"""Photos: unknown ids, naming and parents, with one empty album named KBAA-Test.

Needs Photos running with Automation consent. No media item is touched.
Run: uv run python tests/native/macos/photos_roundtrip.py
"""

from kirabridge_app_adapters import invoke, permission
from kirabridge_app_adapters.adapters.apple_events import (
    AppleEventsAdapter,
    automation_consent,
    decode_ref,
)

NAME = "KBAA-Test"
BOGUS = "00000000-0000-0000-0000-000000000000/L0/999"


def main():
    if (state := automation_consent("com.apple.Photos")) != "granted":
        print(f"skipped: {state}")
        return
    adapter = AppleEventsAdapter.for_app("/System/Applications/Photos.app")

    def call(op, params, expect="ok"):
        grants = {permission(adapter, adapter.operations[op])}
        result = invoke(adapter, op, params, grants=grants, timeout=60)
        print(f"  {op:6} {result.status:8} {str(result.data)[:50]} {result.detail[:60]}")
        assert result.status == expect, result
        return result.data

    for cls in ("album", "folder"):
        unknown = [{"class": cls, "id": BOGUS}]
        assert call("exists", {"object": unknown}) == {"value": False}
        call("get", {"object": unknown, "property": "name"}, expect="rejected")
    by_name = [{"class": "album", "name": NAME}]
    if call("exists", {"object": by_name})["value"]:
        raise SystemExit(f"an album {NAME} already exists; remove it first")
    made = call("make", {"class": "album", "properties": {"name": NAME}})
    album = decode_ref(made["ref"])
    try:
        assert call("get", {"object": album, "property": "name"}) == {"value": NAME}
        assert call("exists", {"object": album}) == {"value": True}
    finally:
        call("delete", {"object": album})
    assert call("exists", {"object": album}) == {"value": False}
    folders = call("list", {"object": [], "element": "folder"})["value"]
    for folder in folders:
        chain = [{"class": "folder", "id": folder["id"]}]
        albums = call("list", {"object": chain, "element": "album", "limit": 1})
        if albums["value"]:
            child = decode_ref(albums["refs"][0])
            parent = call("get", {"object": child, "property": "parent"})
            assert parent["value"] == {"id": folder["id"]}, parent
            break
    print("PASS photos")


if __name__ == "__main__":
    main()
