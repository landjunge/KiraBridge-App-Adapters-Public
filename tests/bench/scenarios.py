"""Time adapter calls with whatever library version is on PYTHONPATH. Prints JSON.

Read-only. macOS: Notes must be running with Automation consent. Windows: opens one test
window. The first call of each scenario is reported separately as the cold start.
"""

import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from kirabridge_app_adapters import invoke, permission


def timed(function):
    start = time.perf_counter()
    function()
    return (time.perf_counter() - start) * 1000


def call(adapter, op, params):
    def run():
        grants = {permission(adapter, adapter.operations[op])}
        result = invoke(adapter, op, params, grants=grants, timeout=60)
        assert result.status == "ok", result

    return run


def macos():
    from kirabridge_app_adapters.adapters.apple_events import AppleEventsAdapter
    from kirabridge_app_adapters.installs import installs
    from kirabridge_app_adapters.interfaces import describe

    notes = AppleEventsAdapter.for_app("/System/Applications/Notes.app")
    found = installs()
    return {
        "apple_events get name": (call(notes, "get", {"object": [], "property": "name"}), 30),
        "apple_events count folders": (
            call(notes, "count", {"object": [], "element": "folder"}), 30),
        "adapter for_app": (
            lambda: AppleEventsAdapter.for_app("/System/Applications/Notes.app"), 30),
        "describe all installs": (lambda: [describe(i) for i in found], 4),
    }


def windows():
    from kirabridge_app_adapters.adapters.windows import UIAutomationAdapter

    script = Path(__file__).parents[1] / "native/windows/window.ps1"
    window = subprocess.Popen(
        ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script),
         str(Path(tempfile.mkdtemp()) / "clicked")])
    time.sleep(8)
    uia = UIAutomationAdapter()
    target = {"pid": window.pid}
    return {
        "uia windows": (call(uia, "windows", target), 15),
        "uia elements": (call(uia, "elements", {**target, "window_name": "kbaa-window"}), 15),
    }, window


def main():
    window = None
    if sys.platform == "win32":
        scenarios, window = windows()
    else:
        scenarios = macos()
    try:
        out = {}
        for name, (function, count) in scenarios.items():
            samples = [timed(function) for _ in range(count + 1)]
            out[name] = {"cold": samples[0], "warm": samples[1:]}
        print(json.dumps(out))
    finally:
        if window:
            window.kill()


if __name__ == "__main__":
    main()
