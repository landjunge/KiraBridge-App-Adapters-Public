"""Live round trip of every macos.photos write operation, on two pictures it creates itself.

Usage: photos_adapter.py <KBAAPhotos.app> <empty work folder>. Needs Photos access for the helper,
and the person at the Mac confirms two delete dialogs. Run only with the library owner's consent.
"""

import dataclasses
import hashlib
import json
import pathlib
import struct
import sys
import uuid
import zlib

from kirabridge_app_adapters import invoke, permission
from kirabridge_app_adapters.adapters.photos import PhotosAdapter

adapter = PhotosAdapter(sys.argv[1])
work = pathlib.Path(sys.argv[2])
steps, checks = [], []


def call(op, timeout=90, **params):
    result = invoke(adapter, op, params, timeout=timeout,
                    grants={permission(adapter, adapter.operations[op])})
    steps.append(dataclasses.asdict(result))
    (work / "report.json").write_text(json.dumps({"steps": steps, "checks": checks}, indent=1))
    print(op, result.status, result.error, result.duration_ms, flush=True)
    return result


def check(name, holds):
    checks.append({"check": name, "ok": bool(holds)})
    (work / "report.json").write_text(json.dumps({"steps": steps, "checks": checks}, indent=1))
    print("check", name, bool(holds), flush=True)


def need(result):
    if result.status != "ok":
        raise SystemExit(f"stopped at {result.operation}: {result.status} {result.error}")
    return result.data


def png(path, rgb):
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))
    rows = b"".join(b"\0" + bytes(rgb) * 64 for _ in range(48))
    head = struct.pack(">IIBBBBB", 64, 48, 8, 2, 0, 0, 0)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head)
                     + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))
    return hashlib.sha256(path.read_bytes()).hexdigest()


tag = f"KBAA-Adapter-{uuid.uuid4().hex[:8]}"
first, second, other = (work / f"{tag}-{n}.png" for n in ("a", "b", "edit"))
hashes = [png(first, (200, 30, 30)), png(second, (30, 30, 200))]
png(other, (30, 160, 30))
need(call("status"))
album, ids = None, []
try:
    album = need(call("album_create", name=tag))["album"]
    ids += need(call("import", files=[str(first)], album=album))["ids"]
    ids += need(call("import", files=[str(second)]))["ids"]
    need(call("album_add", album=album, ids=[ids[1]]))
    listed = need(call("album_assets", album=album))
    check("album holds exactly the two", {a["id"] for a in listed["assets"]} == set(ids))
    a = need(call("asset", id=ids[0], hashes=True))
    check("imported bytes unchanged", a["sha256_original"] == hashes[0])
    need(call("set_favorite", id=ids[0], favorite=True))
    check("favorite set", need(call("asset", id=ids[0]))["favorite"] is True)
    need(call("set_favorite", id=ids[0], favorite=False))
    check("favorite cleared", need(call("asset", id=ids[0]))["favorite"] is False)
    need(call("edit", id=ids[0], image=str(other)))
    a = need(call("asset", id=ids[0], hashes=True))
    check("edit recorded", a["edited"] and a["sha256_current"] != hashes[0])
    check("original kept while edited", a["sha256_original"] == hashes[0])
    need(call("export", id=ids[0], path=str(work / "current.jpg"), version="current"))
    check("current export is the edit",
          hashlib.sha256((work / "current.jpg").read_bytes()).hexdigest() == a["sha256_current"])
    check("second edit refused", call("edit", id=ids[0], image=str(other)).status == "rejected")
    need(call("revert", id=ids[0]))
    a = need(call("asset", id=ids[0], hashes=True))
    check("reverted", not a["edited"] and a["sha256_current"] == hashes[0])
    need(call("export", id=ids[0], path=str(work / "original.png"), version="original"))
    check("original export byte equal",
          (work / "original.png").read_bytes() == first.read_bytes())
    b = need(call("asset", id=ids[1], hashes=True))
    check("second untouched", not b["edited"] and not b["favorite"]
          and b["sha256_original"] == hashes[1])
finally:
    # Only what this run created; one attempt each, never retried.
    if ids:
        if call("delete_assets", timeout=600, ids=ids).status == "ok":
            check("pictures gone",
                  all(call("asset", id=i).error == "target_missing" for i in ids))
    if album:
        if call("delete_album", timeout=600, album=album).status == "ok":
            check("album gone", call("album_assets", album=album).error == "target_missing")
    print("tag", tag)
