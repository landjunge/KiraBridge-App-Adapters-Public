"""Accessibility against two own dialogs with identical buttons. Needs Accessibility consent.

Run: uv run --extra macos-ax python tests/native/macos/ax_windows.py
"""

import subprocess
import time

from kirabridge_app_adapters import invoke, permission
from kirabridge_app_adapters.adapters.macos import AccessibilityAdapter

adapter = AccessibilityAdapter()


def call(op, params):
    grants = {permission(adapter, adapter.operations[op])}
    return invoke(adapter, op, params, grants=grants)


def dialog(title):
    script = ("const a = Application.currentApplication(); a.includeStandardAdditions = true;"
              f"a.displayDialog('test', {{withTitle: '{title}', buttons: ['Go'],"
              " givingUpAfter: 30}).buttonReturned")
    return subprocess.Popen(["/usr/bin/osascript", "-l", "JavaScript", "-e", script],
                            stdout=subprocess.PIPE, text=True)


def main():
    first, second = dialog("kbaa-first"), dialog("kbaa-second")
    try:
        deadline = time.time() + 20
        while True:
            listed = call("windows", {"pid": first.pid})
            if listed.status == "unavailable":
                raise SystemExit(f"skipped: {listed.error}")
            if listed.data and listed.data["windows"]:
                break
            assert time.time() < deadline, listed
            time.sleep(0.3)
        print("windows", listed.data["windows"])
        target = {"pid": first.pid, "role": "AXButton", "title": "Go"}
        wrong = call("press", {**target, "window_title": "kbaa-second"})
        assert wrong.status == "rejected", wrong
        assert first.poll() is None, "wrong window title must not click"
        done = call("press", {**target, "window_title": "kbaa-first"})
        assert done.status == "ok", done
        output = first.communicate(timeout=20)[0]
        assert output.strip() == "Go", output
        assert second.poll() is None, "clicked in the other process"
        print("PASS")
    finally:
        for process in (first, second):
            if process.poll() is None:
                process.kill()


if __name__ == "__main__":
    main()
