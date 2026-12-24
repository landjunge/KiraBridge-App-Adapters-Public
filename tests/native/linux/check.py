"""Run each Linux-capable adapter against the real program. Prints one line per check."""

import json
import shutil
import subprocess
import sys
import threading
import time
import traceback
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from kirabridge_app_adapters import invoke, permission
from kirabridge_app_adapters.adapters import browser, hosts, linux, media
from kirabridge_app_adapters.installs import linux_installs
from kirabridge_app_adapters.interfaces import describe
from kirabridge_app_adapters.transport import http_json

HERE = Path(__file__).parent
TMP = Path("/tmp/kbaa")
results = []


def call(adapter, op, params=None, timeout=90):
    grants = {permission(adapter, adapter.operations[op])}
    result = invoke(adapter, op, params, grants=grants, timeout=timeout)
    assert result.status == "ok", f"{op}: {result.status} {result.error} {result.detail}"
    return result.data


def eventually(probe, seconds=60):
    deadline = time.time() + seconds
    while True:
        try:
            if value := probe():
                return value
        except Exception:
            if time.time() > deadline:
                raise
        assert time.time() < deadline, "not ready"
        time.sleep(0.5)


@contextmanager
def process(*argv):
    proc = subprocess.Popen(argv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        yield proc
    finally:
        proc.terminate()
        proc.wait(20)


def check(function):
    try:
        note = function() or ""
        results.append(True)
        print(f"PASS {function.__name__}: {note}", flush=True)
    except Exception:
        results.append(False)
        print(f"FAIL {function.__name__}: {traceback.format_exc(limit=3)}", flush=True)


def dbus():
    adapter = linux.DBusAdapter({"id": linux.DBusMethod(
        "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus.GetNameOwner",
        "read", ("name",))})
    assert "GetNameOwner" in call(adapter, "introspect", {
        "destination": "org.freedesktop.DBus", "object_path": "/org/freedesktop/DBus"})["xml"]
    assert "org.freedesktop.DBus" in call(adapter, "id", {"name": "org.freedesktop.DBus"})["reply"]


def atspi():
    witness, other = TMP / "clicked", TMP / "clicked.other"
    adapter = linux.AtSpiAdapter()
    grants = {permission(adapter, adapter.operations["activate"])}
    with process("/usr/bin/python3", str(HERE / "gtk_button.py"), str(witness)) as app:
        eventually(lambda: len(call(adapter, "windows", {"pid": app.pid})["windows"]) == 2)
        target = {"pid": app.pid, "role": "button", "name": "Go"}
        both = invoke(adapter, "activate", target, grants=grants)
        assert both.status == "rejected" and both.error == "target_not_unique", both
        call(adapter, "activate", {**target, "window_name": "kbaa"})
        eventually(witness.exists, 10)
        assert not other.exists(), "clicked in the wrong window"
    return "ambiguous without window, right window with it"


@contextmanager
def web():
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(self.path)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"<title>kbaa</title>")

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", seen
    finally:
        server.shutdown()


def chromium_cdp():
    with web() as (url, seen), process(
        "chromium", "--headless", "--no-sandbox", "--remote-debugging-port=9222", "about:blank"
    ):
        page = eventually(lambda: next(
            t for t in http_json("GET", "http://127.0.0.1:9222/json/list", 2)
            if t["type"] == "page"))
        adapter = browser.CDPAdapter(page["webSocketDebuggerUrl"])
        version = call(adapter, "version")["product"]
        call(adapter, "navigate", {"url": f"{url}/cdp"})
        eventually(lambda: "/cdp" in seen, 10)
    return version


def chromedriver_webdriver_and_bidi():
    base = "http://127.0.0.1:9515"
    with web() as (url, seen), process("chromedriver", "--port=9515"):
        adapter = browser.WebDriverAdapter(base)
        eventually(lambda: call(adapter, "status")["value"]["ready"])
        session = http_json("POST", f"{base}/session", 60, {"capabilities": {"alwaysMatch": {
            "webSocketUrl": True,
            "goog:chromeOptions": {"args": ["--headless", "--no-sandbox"]}}}})["value"]
        sid = session["sessionId"]
        try:
            call(adapter, "navigate", {"session_id": sid, "url": f"{url}/classic"})
            assert call(adapter, "url", {"session_id": sid})["value"] == f"{url}/classic"
            bidi = browser.BiDiAdapter(session["capabilities"]["webSocketUrl"])
            context = call(bidi, "tree")["contexts"][0]["context"]
            call(bidi, "navigate", {"context": context, "url": f"{url}/bidi"})
            assert {"/classic", "/bidi"} <= set(seen), seen
        finally:
            http_json("DELETE", f"{base}/session/{sid}", 30)
    return session["capabilities"]["browserVersion"]


def libreoffice():
    text = TMP / "kbaa.txt"
    text.write_text("x")
    with process("soffice", "--headless", "--norestore",
                 "--accept=pipe,name=kirabridge;urp;", str(text)):
        adapter = media.LibreOfficeAdapter()
        eventually(lambda: text.as_uri() in call(adapter, "documents")["documents"])
    return "opened document listed"


def gimp():
    return call(hosts.GimpAdapter(), "version", timeout=240)["version"]


def freecad():
    model = TMP / "kbaa.FCStd"
    make = TMP / "make.py"
    make.write_text("import FreeCAD\nd=FreeCAD.newDocument()\nd.addObject('Part::Box','Box')\n"
                    f"d.recompute()\nd.saveAs({str(model)!r})\n")
    tool = shutil.which("freecadcmd") or "FreeCADCmd"
    subprocess.run([tool, str(make)], check=True, capture_output=True, timeout=120)
    data = call(hosts.FreeCADAdapter(), "document", {"path": str(model)})
    assert data["objects"] == [{"name": "Box", "type": "Part::Box"}], data
    return ".".join(data["version"])


def app_versions():
    records = [describe(i) for i in linux_installs()]
    seen = {}
    for family, package in (("gimp", "gimp"), ("freecad", "freecad"), ("chromium", "chromium"),
                            ("libreoffice", "libreoffice-writer")):
        # Independent reference: ask the package database for the package by name.
        wanted = subprocess.run(["dpkg-query", "-W", "-f=${Version}", package], check=True,
                                capture_output=True, text=True).stdout
        upstream = wanted.split(":", 1)[-1].rsplit("-", 1)[0].split("+")[0]
        found = [r for r in records if r["family"] == family]
        assert found, f"{family} not found in {[r['app_id'] for r in records]}"
        assert {r["version"] for r in found} <= {upstream} or family == "libreoffice", (
            family, upstream, [(r["app_id"], r["version"]) for r in found])
        assert found[0]["version"], found[0]
        seen[family] = (found[0]["app_id"], found[0]["version"], found[0]["architectures"])
    return str(seen)


if __name__ == "__main__":
    TMP.mkdir(exist_ok=True)
    checks = [dbus, atspi, chromium_cdp, chromedriver_webdriver_and_bidi, libreoffice, gimp,
              freecad, app_versions]
    for function in checks:
        if len(sys.argv) == 1 or function.__name__ in sys.argv[1:]:
            check(function)
    print(json.dumps({"passed": sum(results), "total": len(results)}))
    raise SystemExit(0 if all(results) else 1)
