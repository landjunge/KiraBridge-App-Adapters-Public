"""One capability, several ways to do it: which to use, and what may stand in for it.

Data only; nothing here executes. A route is ``existing`` (in use in KiraBridge), ``verified``
(a published card or a native test) or ``candidate`` (never chosen). A later route may stand in
only if it is verified or existing **and** takes the same arguments with the same effect.
"""

from __future__ import annotations

import json
import sys
from functools import lru_cache
from pathlib import Path

_DATA = Path(__file__).with_name("capabilities.json")
_USABLE = ("existing", "verified")


@lru_cache(maxsize=1)
def load() -> dict:
    return json.loads(_DATA.read_text(encoding="utf-8"))


def plan(capability: str, platform: str = sys.platform) -> dict:
    """``{"preferred", "fallbacks", "not_automatic"}`` for one capability on one platform."""
    routes = [r for r in load()["capabilities"][capability]["routes"]
              if r["platform"] == platform]
    usable = [r for r in routes if r["state"] in _USABLE]
    preferred = usable[0] if usable else None
    fallbacks = [r for r in usable[1:] if preferred["same_contract"] and r["same_contract"]]
    return {"preferred": preferred, "fallbacks": fallbacks,
            "not_automatic": [r for r in routes if r is not preferred and r not in fallbacks]}


# Apps whose card actions (``<class>.<command>[.<property>]``) form one group above them.
_GROUPS = {"com.apple.reminders": "reminder.manage", "com.apple.iCal": "event.manage",
           "com.apple.AddressBook": "contact.manage", "com.apple.Photos": "photo.library"}


def group_of(app_id: str, capability: str) -> str | None:
    """The group of a card action, derived from its name so that cards stay unchanged."""
    if app_id == "com.apple.Notes":
        command = capability.split(".")[1:2]
        return "note.read" if command in (["get"], ["exists"]) else "note.write"
    return _GROUPS.get(app_id)


def may_fall_back(status: str) -> bool:
    """Only if this way is closed and nothing happened: never after unknown or failed.

    ``rejected`` did not start either, but it refuses the request itself (ambiguous target,
    a move that destroys events); another way must not get around that.
    """
    return status == "unavailable"


def markdown() -> str:
    data = load()
    out = ["# Fähigkeiten und Bedienwege", "",
           "Erzeugt aus `src/kirabridge_app_adapters/capabilities.json` "
           "(`python -m kirabridge_app_adapters.capabilities`). Nicht von Hand ändern.", "",
           "Quellen: " + "; ".join(data["sources"].values()) + ".", "",
           "Die Namen der Apple-Fähigkeiten sind Gruppen über Atlas' `capability` je Aktion "
           "(`group_of`); Karten werden dafür nicht geändert.", "",
           "Rückfall nur nach `unavailable`, nie nach `unknown`, `failed` oder `rejected`.", "",
           "## Fähigkeiten mit mehreren Wegen", "",
           "| Fähigkeit | Plattform | Bevorzugt | Automatischer Rückfall "
           "| Nur von Hand oder offen |",
           "|---|---|---|---|---|"]

    def name(route):
        return f"{route['ref']} ({route['state']})"

    for capability, entry in data["capabilities"].items():
        for platform in sorted({r["platform"] for r in entry["routes"]}):
            chosen = plan(capability, platform)
            out.append("| `{}` | {} | {} | {} | {} |".format(
                capability, platform,
                name(chosen["preferred"]) if chosen["preferred"] else "–",
                "<br>".join(map(name, chosen["fallbacks"])) or "–",
                "<br>".join(map(name, chosen["not_automatic"])) or "–"))
    out += ["", "## Die 119 KiraBridge-Operationen", "",
            "Kein Werkzeug wird entfernt. „eigene“ heißt: ein Weg, nichts zu vereinheitlichen.", "",
            "| Operation | Fähigkeit | Wege |", "|---|---|---|"]
    for operation, capability in data["operations"].items():
        entry = data["capabilities"].get(capability)
        out.append(f"| `{operation}` | `{capability}` | "
                   f"{len(entry['routes']) if entry else 'eigene'} |")
    out += ["", "## Die 55 Framework-Kandidaten", "",
            "`in_use`: KiraBridge nutzt es bereits. `candidate`: möglicher besserer Weg, "
            "unbelegt. `not_needed`: ersetzt nichts. `new_capability`: nur bei neuem Bedarf.", "",
            "| Framework | Stand | Fähigkeit | Grund |", "|---|---|---|---|"]
    for framework, entry in data["frameworks"].items():
        capability = f"`{entry['capability']}`" if entry["capability"] else "–"
        out.append(f"| {framework} | {entry['status']} | {capability} | {entry['note']} |")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    sys.stdout.write(markdown())
