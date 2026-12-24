"""Read-only inventory of installed app versions through the common adapter contract."""

from __future__ import annotations

from ..core import Adapter, Availability, Param
from ..installs import identify, installs
from ..interfaces import describe


class AppVersionsAdapter(Adapter):
    id = "system.apps"
    interface = "installed app versions and their interfaces"

    def __init__(self):
        super().__init__()
        self.add("find", "read", self._find, {"app_id": Param(max_length=200, required=False)},
                 "installed copies with version, build and architectures")
        self.add("inspect", "read", lambda p, t: describe(identify(p["path"])),
                 {"path": Param("path")}, "interfaces of one installed copy")

    def _find(self, params, timeout):
        found = installs(params.get("app_id"))
        # Interfaces are read only when one app is asked for; the full list stays cheap.
        if params.get("app_id"):
            return {"installs": [describe(i) for i in found]}
        return {"installs": [{"app_id": i.app_id, "version": i.version, "build": i.build,
                              "path": i.path} for i in found]}

    def _probe(self):
        return Availability("available", "reads installation metadata")
