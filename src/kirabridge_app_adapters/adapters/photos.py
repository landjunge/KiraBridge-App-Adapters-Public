"""Apple Photos through PhotoKit, carried out by a small signed helper app.

macOS grants Photos access to an app, not to a script: the host builds the helper once with
its own signing identity (``build_helper``), and macOS asks its user once. Assets and albums
are addressed only by their PhotoKit ``localIdentifier``; nothing searches the library.

``unknown`` after a timeout matters here: the helper keeps running and a system dialog that
is confirmed later still takes effect. A declined dialog is ``declined_by_user``.
"""

from __future__ import annotations

import hashlib
import json
import os
import plistlib
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from ..core import Adapter, Availability, HostError, NotDispatched, Param
from ..transport import parse_json, run

SOURCE = Path(__file__).parents[1] / "photos_helper"
APP_NAME = "KBAAPhotos.app"
_FILES = ("main.swift", "Info.plist", "helper.entitlements")
_HASH_KEY = "KBAASourceSHA"
_MAX_ITEMS = 100


def source_hash() -> str:
    digest = hashlib.sha256()
    for name in _FILES:
        digest.update((SOURCE / name).read_bytes().replace(b"\r\n", b"\n"))
    return digest.hexdigest()


def build_helper(out_dir: str | Path, identity: str) -> Path:
    """Compile and sign the helper app. ``identity`` must be stable, or macOS asks again."""
    app = Path(out_dir) / APP_NAME
    binary = app / "Contents/MacOS/helper"
    binary.parent.mkdir(parents=True, exist_ok=True)
    info = plistlib.loads((SOURCE / "Info.plist").read_bytes())
    info[_HASH_KEY] = source_hash()
    (app / "Contents/Info.plist").write_bytes(plistlib.dumps(info))
    for argv in (
        ["/usr/bin/xcrun", "swiftc", "-O", "-o", str(binary), str(SOURCE / "main.swift"),
         "-framework", "Photos", "-framework", "AppKit"],
        ["/usr/bin/codesign", "--force", "--options", "runtime", "--entitlements",
         str(SOURCE / "helper.entitlements"), "--sign", identity, str(app)],
        ["/usr/bin/codesign", "--verify", "--strict", str(app)],
    ):
        subprocess.run(argv, check=True)
    return app


def _strings(value: list, name: str) -> list:
    if not 0 < len(value) <= _MAX_ITEMS or not all(isinstance(v, str) and v for v in value):
        raise NotDispatched("invalid_parameter", f"{name}: 1 to {_MAX_ITEMS} non-empty strings")
    return value


class PhotosAdapter(Adapter):
    id = "macos.photos"
    interface = "PhotoKit helper app"
    platforms = ("darwin",)

    def __init__(self, app_path: str | Path, opener: str = "/usr/bin/open"):
        super().__init__()
        self.app_path, self.opener = Path(app_path), opener
        asset, text = Param(max_length=200), Param(max_length=200)
        ids = Param("array")
        self._op("status", "read")
        self._op("request_access", "write", tier="consent")
        self._op("album_assets", "read",
                 {"album": asset, "limit": Param("integer", required=False)})
        self._op("asset", "read", {"id": asset, "hashes": Param("boolean", required=False)})
        self._op("export", "write", {"id": asset, "path": Param("path"),
                                     "version": Param(choices=("original", "current"))})
        self._op("album_create", "write", {"name": text})
        self._op("album_add", "write", {"album": asset, "ids": ids})
        self._op("import", "write", {"files": Param("array"),
                                     "album": Param(max_length=200, required=False)})
        self._op("set_favorite", "write", {"id": asset, "favorite": Param("boolean")})
        self._op("edit", "write", {"id": asset, "image": Param("path")})
        self._op("revert", "write", {"id": asset}, "destructive")
        self._op("delete_assets", "write", {"ids": ids}, "destructive")
        self._op("delete_album", "write", {"album": asset}, "destructive")

    def _op(self, name: str, effect: str, params: dict | None = None, tier: str = "") -> None:
        def handle(values, timeout):
            return self._call(name, self._checked(values), timeout)

        self.add(name, effect, handle, params, tier=tier)

    @staticmethod
    def _checked(values: dict) -> dict:
        for name, value in values.items():
            if value == "":
                raise NotDispatched("invalid_parameter", f"{name}: empty")
        if "ids" in values:
            if len(set(_strings(values["ids"], "ids"))) != len(values["ids"]):
                raise NotDispatched("invalid_parameter", "ids: listed twice")
        if "files" in values:
            for path in _strings(values["files"], "files"):
                if not os.path.isabs(path) or not os.path.isfile(path):
                    raise NotDispatched("invalid_parameter", "files: absolute paths of files")
        if "image" in values and not os.path.isfile(values["image"]):
            raise NotDispatched("invalid_parameter", "image: no such file")
        if "path" in values:
            if os.path.lexists(values["path"]):
                raise NotDispatched("invalid_parameter", "path: target exists")
            if not os.path.isdir(os.path.dirname(values["path"])):
                raise NotDispatched("invalid_parameter", "path: no such folder")
        if not 1 <= values.get("limit", 1) <= 500:
            raise NotDispatched("invalid_parameter", "limit: 1 to 500")
        return values

    def _installed(self) -> None:
        try:
            info = plistlib.loads((self.app_path / "Contents/Info.plist").read_bytes())
        except (OSError, ValueError) as exc:
            raise NotDispatched("helper_missing", str(self.app_path)) from exc
        if info.get(_HASH_KEY) != source_hash():
            raise NotDispatched("helper_outdated", "build the helper again")

    def _call(self, op: str, params: dict, timeout: float):
        self._installed()
        with tempfile.TemporaryDirectory(prefix="kbaa-photos-") as folder:
            Path(folder, "request.json").write_text(
                json.dumps({"op": op, "params": params}), encoding="utf-8")
            front = [] if op == "request_access" else ["-g"]
            answer = Path(folder, "response.json")
            deadline = time.monotonic() + timeout
            try:
                run([self.opener, "-W", "-n", *front, str(self.app_path), "--args", folder],
                    timeout)
            except HostError as exc:
                # A helper that is quicker than ``open`` makes it fail although it ran.
                if "block on applications" in exc.detail:
                    while not answer.exists() and time.monotonic() < deadline:
                        time.sleep(0.05)
                if not answer.exists():
                    raise
            try:
                text = answer.read_text(encoding="utf-8")
            except OSError as exc:
                raise HostError("no_response") from exc
        response = parse_json(text)
        if response.get("ok") is True:
            return response.get("data")
        code = str(response.get("code", "photos_error"))
        detail = str(response.get("detail", ""))
        # A declined dialog is a decision: no other way may be tried.
        if response.get("nothing_done") is True and code != "declined_by_user":
            raise NotDispatched(code, detail)
        raise HostError(code, detail)

    def _probe(self):
        try:
            self._installed()
        except NotDispatched as exc:
            return Availability("unavailable", exc.code)
        return Availability("unknown", "call status for the Photos permission")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("usage: python -m kirabridge_app_adapters.adapters.photos "
                         "<output folder> <signing identity>")
    print(build_helper(sys.argv[1], sys.argv[2]))
