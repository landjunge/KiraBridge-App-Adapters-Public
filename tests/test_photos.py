import json
import plistlib
import sys
from pathlib import Path

import jsonschema
import pytest

from kirabridge_app_adapters import invoke, permission
from kirabridge_app_adapters.adapters.photos import PhotosAdapter, source_hash
from kirabridge_app_adapters.fingerprint import execution_fingerprint
from kirabridge_app_adapters.registry import module_descriptor

posix = pytest.mark.skipif(sys.platform == "win32", reason="shebang stand-in")
mac = pytest.mark.skipif(sys.platform != "darwin", reason="adapter is macOS only")


def helper(tmp_path, reply, digest=None, failure=""):
    """An app folder plus a stand-in for ``open`` that answers like the helper would."""
    app = tmp_path / "KBAAPhotos.app"
    (app / "Contents").mkdir(parents=True)
    (app / "Contents/Info.plist").write_bytes(
        plistlib.dumps({"KBAASourceSHA": digest or source_hash()}))
    log = tmp_path / "requests"
    opener = tmp_path / "open"
    opener.write_text(
        f"#!{sys.executable}\n"
        "import pathlib, sys\n"
        "folder = pathlib.Path(sys.argv[-1])\n"
        f"open({str(log)!r}, 'a').write((folder / 'request.json').read_text() + '\\n')\n"
        f"reply = {None if reply is None else json.dumps(reply)!r}\n"
        "if reply is not None: (folder / 'response.json').write_text(reply)\n"
        f"if {failure!r}: sys.exit({failure!r})\n")
    opener.chmod(0o755)
    return PhotosAdapter(app, str(opener)), log


def call(adapter, op, params=None):
    return invoke(adapter, op, params,
                  grants={permission(adapter, adapter.operations[op])})


@mac
@posix
def test_one_request_reaches_the_helper(tmp_path):
    adapter, log = helper(tmp_path, {"ok": True, "data": {"favorite": True}})
    result = call(adapter, "set_favorite", {"id": "A/L0/001", "favorite": True})
    assert (result.status, result.data) == ("ok", {"favorite": True})
    assert [json.loads(line) for line in log.read_text().splitlines()] == [
        {"op": "set_favorite", "params": {"id": "A/L0/001", "favorite": True}}]


@mac
@posix
@pytest.mark.parametrize(("reply", "status"), [
    ({"ok": False, "nothing_done": True, "code": "permission_missing"}, "unavailable"),
    ({"ok": False, "nothing_done": True, "code": "target_missing"}, "rejected"),
    ({"ok": False, "nothing_done": False, "code": "declined_by_user"}, "unknown"),
    ({"ok": False, "nothing_done": True, "code": "declined_by_user"}, "unknown"),
    ({"ok": False, "nothing_done": False, "code": "not_verified"}, "unknown"),
    (None, "unknown"),
])
def test_only_a_certain_non_start_allows_another_route(tmp_path, reply, status):
    adapter, _ = helper(tmp_path, reply)
    result = call(adapter, "delete_assets", {"ids": ["A"]})
    assert result.status == status
    assert result.may_try_alternative == (status == "unavailable")


@mac
@posix
@pytest.mark.parametrize(("reply", "failure", "status"), [
    ({"ok": True, "data": {}}, "Unable to block on applications", "ok"),
    (None, "something else", "unknown"),
])
def test_an_answer_counts_although_open_failed(tmp_path, reply, failure, status):
    adapter, _ = helper(tmp_path, reply, failure=failure)
    assert call(adapter, "delete_assets", {"ids": ["A"]}).status == status


@mac
@pytest.mark.parametrize(("op", "params"), [
    ("delete_assets", {"ids": []}),
    ("delete_assets", {"ids": [1]}),
    ("delete_assets", {"ids": ["A", "A"]}),
    ("asset", {"id": ""}),
    ("import", {"files": [__file__], "album": ""}),
    ("export", {"id": "A", "path": __file__ + ".d/x", "version": "original"}),
    ("import", {"files": ["relative.png"]}),
    ("export", {"id": "A", "path": __file__, "version": "original"}),
    ("album_assets", {"album": "A", "limit": 0}),
])
def test_bad_parameters_never_start_the_helper(tmp_path, op, params):
    adapter, log = helper(tmp_path, {"ok": True})
    assert call(adapter, op, params).status == "rejected"
    assert not log.exists()


@mac
def test_missing_or_outdated_helper_is_unavailable(tmp_path):
    adapter, log = helper(tmp_path, {"ok": True}, digest="old")
    assert call(adapter, "status").error == "helper_outdated"
    gone = PhotosAdapter(tmp_path / "nothing.app")
    assert call(gone, "status").status == "unavailable"
    assert not log.exists()


def test_deleting_and_reverting_need_their_own_grant():
    adapter = PhotosAdapter("/nowhere")
    for name in ("delete_assets", "delete_album", "revert"):
        result = invoke(adapter, name, {}, grants={"app-adapters:macos.photos:write"})
        assert (result.status, result.error) == ("rejected", "permission_not_granted")


def test_descriptor_matches_the_kirabridge_schema():
    schema = json.loads(
        (Path(__file__).parent / "fixtures/module-descriptor.v1.schema.json").read_text())
    jsonschema.validate(module_descriptor(PhotosAdapter("/nowhere"), probe=False), schema)


def test_fingerprint_binds_the_helper_sources():
    files = execution_fingerprint(PhotosAdapter("/nowhere"))["files"]
    assert "photos_helper/main.swift" in files and "adapters/photos.py" in files
