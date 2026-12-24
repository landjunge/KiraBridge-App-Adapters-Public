"""Image Events: open a picture in a temporary folder and address it by file name.

Needs Automation consent for Image Events. Run: uv run python <this file>
"""

import base64
import shutil
import subprocess
import tempfile
from pathlib import Path

from kirabridge_app_adapters import invoke, permission
from kirabridge_app_adapters.adapters.apple_events import (
    AppleEventsAdapter,
    automation_consent,
    from_atlas_route,
)

BUNDLE = "com.apple.imageevents"
APP = "/System/Library/CoreServices/Image Events.app"
# A 1 x 1 pixel PNG.
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWj"
                       "R9awAAAABJRU5ErkJggg==")


def main():
    if (state := automation_consent(BUNDLE)) not in ("granted", "not_running"):
        print(f"skipped: {state}")
        return
    subprocess.run(["/usr/bin/open", "-g", APP], check=True)  # it quits when idle
    adapter = AppleEventsAdapter.for_app(APP)

    def call(op, params, expect="ok"):
        grants = {permission(adapter, adapter.operations[op])}
        result = invoke(adapter, op, params, grants=grants, timeout=60)
        print(f"  {op:14} {result.status:8} {str(result.data)[:40]} {result.detail[:60]}")
        assert result.status == expect, result
        return result.data

    def route(command, values, prop=None, expect="ok"):
        spec = {"command": command, "class": "image", **({"property": prop} if prop else {})}
        return call(*from_atlas_route(spec, values, BUNDLE), expect=expect)

    root = Path(tempfile.mkdtemp(prefix="kbaa-ie-")).resolve()
    try:
        picture = root / "kbaa.png"
        picture.write_bytes(PNG)
        missing = {"direct": {"$path": str(root / "missing.png")}}
        call("command.open", missing, expect="rejected")
        call("command.close", {"direct": {"$object": [{"class": "image", "name": "nope"}]}},
             expect="rejected")
        call("command.open", {"direct": {"$path": str(picture)}})
        assert route("exists", {"object": picture.name})["value"] is True
        assert route("get", {"object": picture.name}, "dimensions")["value"] == [1, 1]
        call("command.close", {"direct": {"$object": [{"class": "image", "name": picture.name}]}})
    finally:
        shutil.rmtree(root)
    print("PASS image events")


if __name__ == "__main__":
    main()
