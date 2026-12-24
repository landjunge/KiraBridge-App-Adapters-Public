"""Apps with embedded scripting hosts, driven by fixed scripts.

Parameters travel in the environment variable KBAA_PARAMS; the script prints one marked
JSON line. The host supplies the executable path.
"""

from __future__ import annotations

import json
import shutil
import tempfile
import time
from pathlib import Path

from ..core import Adapter, Availability, HostError, NotDispatched, Param
from ..transport import parse_json, run

MARK = "KBAA:"
_HEAD = "import json, os\np = json.loads(os.environ['KBAA_PARAMS'])\n"


def _emit(expr: str) -> str:
    return f"print('\\n{MARK}' + json.dumps({expr}), flush=True)\n"


def marked(output: str):
    for line in reversed(output.splitlines()):
        if line.startswith(MARK):
            return parse_json(line[len(MARK):])
    # Several hosts exit 0 although the script failed.
    raise HostError("no_result", output[-300:])


class _ScriptHost(Adapter):
    def __init__(self, executable: str):
        super().__init__()
        self.executable = executable

    def _probe(self):
        return Availability("available" if shutil.which(self.executable) else "unavailable",
                            "app version not checked")

    def _script(self, script: str, argv_for):
        def handle(params, timeout):
            if "path" in params and not Path(params["path"]).is_file():
                raise NotDispatched("invalid_parameter", "file not found")
            with tempfile.TemporaryDirectory() as tmp:
                file = Path(tmp) / "kbaa_script.py"
                file.write_text(_HEAD + script, encoding="utf-8")
                env = {"KBAA_PARAMS": json.dumps(params)}
                return marked(run(argv_for(str(file), params), timeout, env=env))

        return handle


class HoudiniAdapter(_ScriptHost):
    id = "3d.houdini"
    interface = "Houdini Object Model (hython)"

    def __init__(self, executable: str = "hython"):
        super().__init__(executable)
        script = (
            "import hou\nhou.hipFile.load(p['path'], suppress_save_prompt=True)\n"
            + _emit("{'version': hou.applicationVersionString(), 'nodes': "
                    "[n.path() for n in hou.node('/obj').children()]}")
        )
        self.add("scene", "execute",  # loading a hip file can run embedded Python
                 self._script(script, lambda s, p: [self.executable, s]), {"path": Param("path")})


class FreeCADAdapter(_ScriptHost):
    id = "cad.freecad"
    interface = "FreeCAD Python (FreeCADCmd)"

    def __init__(self, executable: str | None = None):
        # Debian installs it in lower case.
        super().__init__(executable or shutil.which("freecadcmd") or "FreeCADCmd")
        script = "import FreeCAD\ndoc = FreeCAD.openDocument(p['path'])\n" + _emit(
            "{'version': FreeCAD.Version()[:3], 'objects': "
            "[{'name': o.Name, 'type': o.TypeId} for o in doc.Objects]}"
        )
        self.add("document", "execute",  # documents may carry scripted objects
                 self._script(script, lambda s, p: [self.executable, s]), {"path": Param("path")})


class GimpAdapter(_ScriptHost):
    id = "image.gimp"
    interface = "GIMP 3 Python batch"

    def __init__(self, executable: str = "gimp-console"):
        super().__init__(executable)
        script = "from gi.repository import Gimp\n" + _emit("{'version': Gimp.version()}")
        self.add("version", "read", self._script(script, self._argv))

    def _argv(self, script, params):
        code = f"exec(open({script!r}, encoding='utf-8').read())"
        return [self.executable, "-i", "--batch-interpreter=python-fu-eval", "-b", code, "--quit"]


class ReaperAdapter(Adapter):
    """Runs a fixed Lua ReaScript in the already running REAPER instance."""

    id = "audio.reaper"
    interface = "REAPER ReaScript (Lua)"

    def __init__(self, executable: str = "reaper"):
        super().__init__()
        self.executable = executable
        self.add("tracks", "read", self._tracks)

    def _tracks(self, params, timeout):
        with tempfile.TemporaryDirectory() as tmp:
            result, script = Path(tmp) / "result", Path(tmp) / "kbaa.lua"
            script.write_text(
                "local names = {}\n"
                "for i = 0, reaper.CountTracks(0) - 1 do\n"
                "  local _, n = reaper.GetTrackName(reaper.GetTrack(0, i))\n"
                "  names[#names + 1] = n\n"
                "end\n"
                f"local f = assert(io.open([==[{result}.part]==], 'wb'))\n"
                "f:write(reaper.GetAppVersion(), '\\0', table.concat(names, '\\0'))\n"
                "f:close()\n"
                f"os.rename([==[{result}.part]==], [==[{result}]==])\n",
                encoding="utf-8",
            )
            deadline = time.monotonic() + timeout
            run([self.executable, "-nonewinst", str(script)], timeout)
            while not result.exists():
                if time.monotonic() > deadline:
                    raise HostError("timeout", "no result from REAPER")
                time.sleep(0.05)
            version, *tracks = result.read_bytes().decode("utf-8", "replace").split("\0")
        return {"version": version, "tracks": [t for t in tracks if t]}

    def _probe(self):
        return Availability("available" if shutil.which(self.executable) else "unavailable",
                            "running instance not checked")
