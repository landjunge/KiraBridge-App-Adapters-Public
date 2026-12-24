import json
import subprocess
import sys

import jsonschema
import pytest
from test_core import SCHEMA

from kirabridge_app_adapters import invoke, permission, sdef
from kirabridge_app_adapters.adapters.apple_events import (
    DRIVER,
    AppleEventsAdapter,
    command_tier,
    from_atlas_route,
    jxa_name,
)
from kirabridge_app_adapters.apple_apps import discover
from kirabridge_app_adapters.registry import module_descriptor

DICTIONARY = sdef.parse(b"""<dictionary><suite>
  <command name="do JavaScript"><direct-parameter type="text"/>
    <parameter name="in" type="tab" optional="yes"/></command>
  <command name="open location"><direct-parameter type="text"/></command>
  <command name="empty trash"/>
  <class name="application"><element type="document"/></class>
  <class name="item"><property name="name" type="text"/></class>
  <class name="document" inherits="item">
    <property name="URL" type="text"/>
    <property name="modified" type="boolean" access="r"/></class>
</suite></dictionary>""")

posix = pytest.mark.skipif(sys.platform == "win32", reason="shebang stand-in")


def fake(tmp_path, reply):
    """A stand-in for the serving driver: logs each request line and answers ``reply``."""
    log = tmp_path / "request.json"
    exe = tmp_path / "osascript"
    exe.write_text(f"#!{sys.executable}\nimport sys\n"
                   f"for line in sys.stdin:\n"
                   f"    open({str(log)!r}, 'w').write(line)\n"
                   f"    print({json.dumps(json.dumps(reply))}, flush=True)\n")
    exe.chmod(0o755)
    adapter = AppleEventsAdapter("com.example.App", DICTIONARY, osascript=str(exe))
    adapter.platforms = (sys.platform,)
    return adapter, log


def call(adapter, op, params):
    grants = {permission(adapter, adapter.operations[op])}
    return invoke(adapter, op, params, grants=grants, timeout=20)


DOC = [{"class": "document", "name": "a"}]


def test_names_and_tiers():
    assert (jxa_name("current tab"), jxa_name("URL")) == ("currentTab", "url")
    assert command_tier("com.apple.Safari", "do JavaScript") == "code"
    assert command_tier("com.apple.Terminal", "open") == "code"
    assert command_tier("com.apple.mail", "send") == "send"
    assert command_tier("com.apple.finder", "empty trash") == "destructive"
    assert command_tier("com.apple.Music", "play") == "execute"
    assert command_tier("com.apple.finder", "open") == "code"


@posix
def test_execute_grant_does_not_cover_code_or_destructive(tmp_path):
    adapter, log = fake(tmp_path, {"ok": True})
    grants = {f"app-adapters:{adapter.id}:{t}" for t in ("read", "write", "execute")}
    for op, params in [("command.do-javascript", {"direct": "1"}), ("delete", {"object": DOC}),
                       ("command.empty-trash", {})]:
        assert invoke(adapter, op, params, grants=grants).error == "permission_not_granted"
    assert not log.exists()


@posix
def test_inherited_property_is_translated(tmp_path):
    adapter, log = fake(tmp_path, {"ok": True, "value": "a"})
    assert call(adapter, "get", {"object": DOC, "property": "name"}).data == {"value": "a"}
    assert json.loads(log.read_text()) == {
        "verb": "get", "object": [{"element": "documents", "name": "a"}],
        "property": "name", "bundle_id": "com.example.App"}


@posix
@pytest.mark.parametrize(("op", "params"), [
    ("get", {"object": [{"class": "nope", "id": "1"}], "property": "name"}),
    ("get", {"object": DOC, "property": "secret"}),
    ("get", {"object": [{"class": "document", "name": "a", "id": "1"}], "property": "name"}),
    ("get", {"object": [{"path": "/tmp/x"}], "property": "name"}),
    ("set", {"object": DOC, "property": "modified", "value": True}),
    ("set", {"object": DOC, "property": "URL", "value": " JavaScript:alert(1)"}),
    ("make", {"class": "document", "properties": {"URL": "data:text/html,x"}}),
    ("command.open-location", {"direct": "javascript:alert(1)"}),
    ("command.empty-trash", {"arguments": {"extra": 1}}),
    ("set", {"object": [{"class": "document", "index": 0}], "property": "name", "value": "b"}),
    ("delete", {"object": [{"class": "document", "index": 0}]}),
])
def test_terms_outside_dictionary_and_script_urls_never_reach_the_app(tmp_path, op, params):
    adapter, log = fake(tmp_path, {"ok": True})
    assert call(adapter, op, params).status == "rejected"
    assert not log.exists()


@posix
@pytest.mark.parametrize(("phase", "code", "status"), [
    ("resolve", -1743, "unavailable"),
    ("resolve", -600, "unavailable"),
    ("resolve", -1728, "rejected"),
    ("act", -1717, "unavailable"),
    ("resolve", 100001, "rejected"),
    ("act", -1712, "unknown"),
    ("act", -1728, "unknown"),
])
def test_apple_event_errors(tmp_path, phase, code, status):
    adapter, _ = fake(tmp_path, {"ok": False, "phase": phase, "code": code, "error": "x"})
    assert call(adapter, "set", {"object": DOC, "property": "name", "value": "b"}).status == status


def test_atlas_routes():
    assert from_atlas_route({"command": "set", "class": "note", "property": "name"},
                            {"object": "x-1", "value": "n"}) == (
        "set", {"object": [{"class": "note", "id": "x-1"}], "property": "name", "value": "n"})
    assert from_atlas_route({"command": "move", "class": "file"},
                            {"object": "/a/f", "container": "/a/d"}) == (
        "move", {"object": [{"path": "/a/f"}], "to": [{"path": "/a/d"}]})


mac = pytest.mark.skipif(sys.platform != "darwin", reason="macOS native")


@mac
def test_driver_tells_name_references_from_ids():
    # Only builds references; no Apple event is sent.
    probe = (DRIVER.read_text().replace("function run(argv)", "function unused(argv)")
             + "const a = Application('com.apple.finder');"
             "JSON.stringify([a.folders.byId('1'), a.folders.byName('x'), a.folders[0],"
             " a.folders.byName('x').files.byId('2')].map(ambiguous))")
    done = subprocess.run(["/usr/bin/osascript", "-l", "JavaScript", "-e", probe],
                          capture_output=True, text=True, timeout=60)
    assert json.loads(done.stdout) == [False, True, True, True], done.stderr


@mac
def test_every_scriptable_apple_app_yields_a_usable_adapter():
    apps = discover()
    assert apps
    for app in apps:
        adapter = AppleEventsAdapter.for_app(app)
        dictionary = adapter.dictionary
        assert dictionary["classes"] or dictionary["commands"], app
        jsonschema.validate(module_descriptor(adapter, probe=False), SCHEMA)
        # Every declared property must be addressable through the adapter.
        for name in dictionary["classes"]:
            for prop in sdef.inherited(dictionary, name, "properties"):
                adapter._property([{"class": name, "index": 0}], prop, write=False)
            for element in sdef.inherited(dictionary, name, "elements"):
                assert element in dictionary["classes"], (app, name, element)
