import plistlib
import sys
from pathlib import Path

import pytest

from kirabridge_app_adapters import photos_install as pi
from kirabridge_app_adapters.adapters.photos import source_hash

mac = pytest.mark.skipif(sys.platform == "win32", reason="macOS paths and renames")
ONE, TWO = "A" * 40, "B" * 40


@pytest.fixture
def machine(monkeypatch):
    """A stand-in Mac: what tools, identities and builds would answer."""
    state = {"ids": [ONE], "swift": True, "running": False, "built": [], "build_ok": True}

    def app_info(app):
        return plistlib.loads((Path(app) / "Contents/Info.plist").read_bytes())

    def cmd(*argv):
        tool = Path(argv[0]).name
        if tool == "security":
            lines = [f'  {n}) {h} "Apple Development: someone@example.org (X)"'
                     for n, h in enumerate(state["ids"], 1)]
            return 0, "\n".join([*lines, f'  9) {"C" * 40} "Self made"'])
        if tool in ("xcode-select", "xcrun"):
            return (0 if state["swift"] else 1), ""
        if tool == "pgrep":
            return (0 if state["running"] else 1), ""
        signer = app_info(argv[-1])["signer"]
        if "-r-" in argv:
            return 0, f"designated => signed by {signer}\n"
        return 0, "Signature=adhoc" if signer == "-" else "Authority=x"

    def build(out, identity):
        if not state["build_ok"]:
            raise OSError("no compiler")
        app = Path(out) / "KBAAPhotos.app"
        put(app, identity)
        state["built"].append(identity)
        return app

    monkeypatch.setattr(pi, "_cmd", cmd)
    monkeypatch.setattr(pi, "build_helper", build)
    monkeypatch.setattr(pi, "macos_major", lambda: 15)
    monkeypatch.setattr(pi.sys, "platform", "darwin")
    return state


def put(app, signer, digest=None):
    (app / "Contents").mkdir(parents=True, exist_ok=True)
    (app / "Contents/Info.plist").write_bytes(
        plistlib.dumps({"signer": signer, "KBAASourceSHA": digest or source_hash()}))


def refused(*args, **kwargs):
    with pytest.raises(pi.Refused) as caught:
        pi.install(*args, **kwargs)
    return caught.value.reason


@mac
def test_first_install_then_nothing_to_do(machine, tmp_path):
    assert pi.check(tmp_path)["next"] == "install"
    first = pi.install(tmp_path)
    assert (first["result"], first["same_identity_as_before"]) == ("installed", False)
    machine.update(ids=[ONE, TWO], swift=False)  # irrelevant for a current helper
    assert pi.install(tmp_path)["result"] == "unchanged"
    assert machine["built"] == [ONE]
    assert sorted(p.name for p in tmp_path.iterdir()) == ["KBAAPhotos.app", "install.json"]
    assert "example.org" not in str(pi.check(tmp_path))


@mac
def test_update_keeps_the_identity(machine, tmp_path):
    put(tmp_path / "KBAAPhotos.app", ONE, digest="older")
    assert pi.check(tmp_path)["helper"]["state"] == "outdated"
    assert pi.install(tmp_path)["same_identity_as_before"] is True


@mac
@pytest.mark.parametrize(("change", "reason"), [
    ({"ids": []}, "no_identity"),
    ({"ids": [ONE, TWO]}, "identity_ambiguous"),
    ({"swift": False}, "no_swift_tools"),
    ({"running": True}, "helper_running"),
    ({"build_ok": False}, "build_failed"),
    ({"ids": [TWO]}, "identity_would_change"),
])
def test_every_refusal_leaves_the_installed_helper(machine, tmp_path, change, reason):
    app = tmp_path / "KBAAPhotos.app"
    put(app, ONE, digest="older")
    before = (app / "Contents/Info.plist").read_bytes()
    machine.update(change)
    assert refused(tmp_path) == reason
    assert (app / "Contents/Info.plist").read_bytes() == before
    assert [p.name for p in tmp_path.iterdir()] == ["KBAAPhotos.app"]


@mac
def test_another_identity_only_on_request(machine, tmp_path):
    put(tmp_path / "KBAAPhotos.app", "-")
    assert pi.check(tmp_path)["helper"]["state"] == "invalid"
    assert refused(tmp_path, identity="-") == "identity_unusable"
    assert refused(tmp_path) == "identity_would_change"
    assert pi.install(tmp_path, replace_identity=True)["same_identity_as_before"] is False


@mac
def test_a_second_installer_waits_outside(machine, tmp_path):
    (tmp_path / ".install.lock").mkdir()
    assert refused(tmp_path) == "install_running"
    assert (tmp_path / ".install.lock").exists()


@mac
@pytest.mark.parametrize(("answer", "next_step", "ready"), [
    ("authorized", "none", True),
    ("notDetermined", "request_access", False),
    ("denied", "allow_in_privacy_settings", False),
    ("restricted", "restricted_by_this_mac", False),
    ("unknown", "check_again", False),
])
def test_permission_is_reported_not_changed(machine, monkeypatch, tmp_path,
                                            answer, next_step, ready):
    put(tmp_path / "KBAAPhotos.app", ONE)
    asked = []
    monkeypatch.setattr(pi, "authorization", lambda app: asked.append(app) or answer)
    assert pi.check(tmp_path)["permission"] == "not_checked" and not asked
    report = pi.check(tmp_path, ask_permission=True)
    assert (report["next"], report["ready"]) == (next_step, ready)


def test_other_systems_are_unsupported(monkeypatch, tmp_path):
    monkeypatch.setattr(pi.sys, "platform", "linux")
    assert pi.check(tmp_path)["next"] == "unsupported_system"
    assert refused(tmp_path) == "unsupported_system"
