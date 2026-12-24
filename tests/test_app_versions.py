import json
import os
import plistlib
import struct
import sys

import pytest

from kirabridge_app_adapters import invoke, permission
from kirabridge_app_adapters.adapters.system import AppVersionsAdapter
from kirabridge_app_adapters.installs import (
    Install,
    architectures,
    linux_installs,
    mac_installs,
    version_tuple,
)
from kirabridge_app_adapters.interfaces import compare, describe, interfaces

SDEF = b'<dictionary><suite><command name="open"/></suite></dictionary>'


def bundle(root, folder, version, *, app_id="com.example.Draw", extra=None, scripting=True):
    contents = root / folder / "Draw.app/Contents"
    (contents / "Resources").mkdir(parents=True)
    info = {"CFBundleIdentifier": app_id, "CFBundleShortVersionString": version,
            "CFBundleVersion": version + ".1", **(extra or {})}
    if scripting:
        info["OSAScriptingDefinition"] = "Draw.sdef"
        (contents / "Resources/Draw.sdef").write_bytes(SDEF)
    (contents / "Info.plist").write_bytes(plistlib.dumps(info))
    return contents.parent


def test_version_tuple():
    assert version_tuple("3.0.4-rc1") > version_tuple("2.10.38")
    assert version_tuple("10.0") > version_tuple("9.9")
    assert version_tuple("") == ()


@pytest.mark.parametrize(("head", "expected"), [
    (b"\xcf\xfa\xed\xfe" + struct.pack("<I", 0x0100000C), ("arm64",)),
    (b"\xca\xfe\xba\xbe" + struct.pack(">II", 2, 0x01000007) + bytes(16)
     + struct.pack(">I", 0x0100000C), ("arm64", "x86_64")),
    (b"\x7fELF" + bytes(14) + struct.pack("<H", 0x3E), ("x86_64",)),
    (b"MZ" + bytes(58) + struct.pack("<I", 64) + b"PE\0\0" + struct.pack("<H", 0x8664),
     ("x86_64",)),
    (b"#!/bin/sh\n", ()),
])
def test_architectures_from_headers(tmp_path, head, expected):
    file = tmp_path / "binary"
    file.write_bytes(head)
    assert architectures(file) == expected


def test_two_versions_of_one_app_and_what_changed(tmp_path):
    bundle(tmp_path, "1", "1.0")
    bundle(tmp_path, "2", "2.0", extra={"CFBundleURLTypes": [{"CFBundleURLSchemes": ["draw"]}]})
    bundle(tmp_path, "other", "9", app_id="com.example.Other")
    found = mac_installs("com.example.Draw", folders=[str(tmp_path)], spotlight=lambda a: "")
    assert [i.version for i in found] == ["1.0", "2.0"]
    if sys.platform == "win32":
        return  # interface reading uses POSIX bundle paths only on macOS hosts
    old, new = describe(found[0]), describe(found[1])
    change = compare(old, new)
    assert change["version_changed"] and change["recheck"]
    assert change["added"] == ["url_scheme"]
    assert describe(found[0])["fingerprint"] == old["fingerprint"]


def install(platform, app_id, version):
    return Install(platform, app_id, app_id, version, version, "/none.desktop")


@pytest.mark.parametrize(("app_id", "version", "kind", "state", "verified"), [
    ("gimp", "3.0.4", "python_batch", "possible", "read"),
    ("gimp", "3.0.5", "python_batch", "possible", None),
    ("gimp", "2.10.38", "python_batch", "incompatible", None),
    ("gimp", "", "python_batch", "unknown", None),
    ("com.obsproject.Studio", "27.2", "obs_websocket", "incompatible", None),
    ("com.obsproject.Studio", "31.0", "obs_websocket", "possible", None),
    ("blender", "4.3.2", "python", "excluded", None),
    ("audacity", "3.7.1", "script_pipe", "possible", None),
    ("audacity", "4.0.2", "script_pipe", "unknown", None),
])
def test_version_rules_and_proof_stay_with_the_exact_version(app_id, version, kind, state,
                                                             verified):
    found = {i.kind: i for i in interfaces(install("linux", app_id, version))}
    assert (found[kind].state, found[kind].verified) == (state, verified)


@pytest.mark.skipif(sys.platform == "win32", reason="shebang stand-in")
def test_linux_desktop_entry_version_from_package_database(tmp_path, monkeypatch):
    program = tmp_path / "draw"
    program.write_text("#!/bin/sh\n")
    program.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}/usr/bin")
    (tmp_path / "org.example.Draw.desktop").write_text(
        "[Desktop Entry]\nName=Draw\nExec=env A=1 draw %U\nDBusActivatable=true\nActions=new;\n")

    def query(argv):
        if argv[:2] == ["dpkg-query", "-S"]:
            return f"draw: {argv[2]}"
        return "2:3.1.0+dfsg-4" if argv[0] == "dpkg-query" else ""

    [found] = linux_installs(dirs=[tmp_path], query=query)
    assert (found.version, found.build, found.source) == ("3.1.0", "2:3.1.0+dfsg-4", "dpkg:draw")
    assert {"dbus", "desktop_actions"} <= {i.kind for i in interfaces(found)}


def call(op, params):
    adapter = AppVersionsAdapter()
    grants = {permission(adapter, adapter.operations[op])}
    return invoke(adapter, op, params, grants=grants)


def test_query_syntax_cannot_be_injected():
    assert call("find", {"app_id": 'a" || kMDItemFSName == "*'}).status == "rejected"


mac = pytest.mark.skipif(sys.platform != "darwin", reason="macOS native")


@mac
def test_native_mac_notes():
    result = call("find", {"app_id": "com.apple.Notes"})
    assert result.status == "ok", result
    [notes] = [i for i in result.data["installs"] if i["path"].startswith("/System/")]
    with open("/System/Applications/Notes.app/Contents/Info.plist", "rb") as file:
        assert notes["version"] == plistlib.load(file)["CFBundleShortVersionString"]
    assert notes["architectures"]
    assert "apple_events" in {i["kind"] for i in notes["interfaces"]}
    json.dumps(result.data)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows native")
def test_native_windows_file_version():
    path = os.path.join(os.environ["SystemRoot"], "System32", "WindowsPowerShell", "v1.0",
                        "powershell.exe")
    result = call("inspect", {"path": path})
    assert result.status == "ok", result
    assert version_tuple(result.data["version"]) >= (10,) and result.data["architectures"]
    assert call("find", {}).data["installs"]
