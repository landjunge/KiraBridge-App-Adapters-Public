"""Process adapters against stand-in executables, plus read-only native macOS checks."""

import json
import os
import sys
from pathlib import Path

import pytest

from kirabridge_app_adapters import Param, invoke, permission, sdef
from kirabridge_app_adapters.adapters.generic import Command, CommandLineAdapter
from kirabridge_app_adapters.adapters.hosts import FreeCADAdapter
from kirabridge_app_adapters.adapters.linux import DBusAdapter, DBusMethod
from kirabridge_app_adapters.adapters.macos import AppleScriptAdapter, SdefAdapter

posix = pytest.mark.skipif(sys.platform == "win32", reason="shebang stand-in")


def call(adapter, op, params=None):
    grants = {permission(adapter, adapter.operations[op])}
    return invoke(adapter, op, params, grants=grants, timeout=20)


def stand_in(tmp_path: Path, body: str) -> str:
    file = tmp_path / "fake"
    file.write_text(f"#!{sys.executable}\nimport json, os, sys\n{body}\n")
    file.chmod(0o755)
    return str(file)


@posix
def test_command_line_passes_values_literally(tmp_path):
    exe = stand_in(tmp_path, "print(json.dumps(sys.argv[1:]))")
    adapter = CommandLineAdapter(
        "test.cli", exe, {"show": Command(("show", "{name}"), "read", {"name": Param()})})
    result = call(adapter, "show", {"name": "a; rm -rf $HOME"})
    assert json.loads(result.data["output"]) == ["show", "a; rm -rf $HOME"]
    assert call(adapter, "show", {"name": "--delete"}).status == "rejected"


def test_missing_executable_is_unavailable():
    adapter = CommandLineAdapter("test.cli", "/no/such/tool", {"x": Command((), "write")})
    assert call(adapter, "x").status == "unavailable"


@posix
def test_script_host_reads_marked_result(tmp_path):
    exe = stand_in(tmp_path, "print('noise'); print('KBAA:' + os.environ['KBAA_PARAMS'])")
    model = tmp_path / "model.FCStd"
    model.write_bytes(b"")
    assert call(FreeCADAdapter(exe), "document", {"path": str(model)}).data == {"path": str(model)}


@posix
def test_script_host_exit_zero_without_result_is_not_ok(tmp_path):
    exe = stand_in(tmp_path, "print('Traceback ...')")
    model = tmp_path / "model.FCStd"
    model.write_bytes(b"")
    assert call(FreeCADAdapter(exe), "document", {"path": str(model)}).status == "unknown"


@pytest.mark.skipif(sys.platform != "linux", reason="adapter is Linux only")
def test_dbus_argument_quoting(tmp_path):
    exe = stand_in(tmp_path, "print(json.dumps(sys.argv[1:]))")
    method = DBusMethod("org.x.Y", "/org/x", "org.x.Y.Say", "write", ("text",))
    reply = call(DBusAdapter({"say": method}, exe), "say", {"text": "it's"}).data["reply"]
    assert json.loads(reply)[-1] == "'it\\'s'"


def test_parse_sdef():
    data = b"""<dictionary><suite><command name="open"/>
      <class name="note"><property name="id"/></class></suite></dictionary>"""
    parsed = sdef.parse(data)
    assert list(parsed["commands"]) == ["open"]
    assert parsed["classes"]["note"]["plural"] == "notes"


mac = pytest.mark.skipif(sys.platform != "darwin", reason="macOS native")
FINDER = "/System/Library/CoreServices/Finder.app"


@mac
def test_native_sdef_of_finder():
    result = call(SdefAdapter(), "inspect", {"app_path": FINDER})
    assert result.status == "ok", result
    assert result.data["bundle_id"] == "com.apple.finder" and result.data["commands"]


@mac
@pytest.mark.skipif(bool(os.environ.get("CI")), reason="depends on the machine's OSA setup")
def test_native_jxa_without_any_app():
    result = call(AppleScriptAdapter(), "probe")
    assert result.data == {"jxa": True}, result
