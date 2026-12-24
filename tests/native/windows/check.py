"""Win32 and UI Automation against a real window. Needs an interactive Windows session."""

import subprocess
import sys
import tempfile
import time
from pathlib import Path

from kirabridge_app_adapters import invoke, permission
from kirabridge_app_adapters.adapters.windows import UIAutomationAdapter, Win32Adapter


def call(adapter, op, params=None):
    grants = {permission(adapter, adapter.operations[op])}
    return invoke(adapter, op, params, grants=grants, timeout=60)


def main():
    witness = Path(tempfile.mkdtemp()) / "clicked"
    script = Path(__file__).with_name("window.ps1")
    window = subprocess.Popen(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
                               "-File", str(script), str(witness)])
    try:
        deadline = time.time() + 60
        while True:
            listed = call(Win32Adapter(), "windows")
            assert listed.status == "ok", listed
            if any(w["pid"] == window.pid and w["title"] == "kbaa-window"
                   for w in listed.data["windows"]):
                break
            assert time.time() < deadline, "window did not appear"
            time.sleep(0.5)
        print("PASS win32 windows")
        uia = UIAutomationAdapter()
        found = call(uia, "windows", {"pid": window.pid})
        assert found.status == "ok", found
        assert "kbaa-window" in [w["name"] for w in found.data["windows"]], found
        print("PASS uia windows")
        target = {"pid": window.pid, "window_name": "kbaa-window"}
        listed = call(uia, "elements", target)
        assert listed.status == "ok", listed
        buttons = [e for e in listed.data["elements"] if e["name"] == "Go"]
        assert len(buttons) == 1 and buttons[0]["automation_id"], listed.data
        print("PASS uia elements", buttons[0])
        target["automation_id"] = buttons[0]["automation_id"]
        wrong = call(uia, "invoke", {**target, "automation_id": "nope"})
        assert wrong.status == "rejected" and not witness.exists(), wrong
        print("PASS uia wrong target is rejected")
        done = call(uia, "invoke", target)
        assert done.status == "ok", done
        while not witness.exists():
            assert time.time() < deadline, "click not observed"
            time.sleep(0.2)
        print("PASS uia invoke, confirmed by file")
        handle = next(w["handle"] for w in found.data["windows"] if w["name"] == "kbaa-window")
        bound = {"pid": window.pid, "window_handle": handle}
        items = call(uia, "elements", bound).data["elements"]
        runtime = next(e["runtime_id"] for e in items if e["name"] == "Go")
        witness.unlink()
        other = call(uia, "invoke", {**bound, "window_name": "other", "runtime_id": runtime})
        assert other.status == "rejected" and not witness.exists(), other
        assert call(uia, "invoke", {**bound, "runtime_id": runtime}).status == "ok"
        while not witness.exists():
            assert time.time() < deadline, "click not observed"
            time.sleep(0.2)
        print("PASS uia bound by window handle and runtime id")
    finally:
        window.kill()


if __name__ == "__main__":
    sys.exit(main())
