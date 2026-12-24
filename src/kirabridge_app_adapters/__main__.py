"""Read-only inspection for App Atlas and other consumers: catalog, probe, descriptor."""

import argparse
import json
import os
import sys
from dataclasses import asdict

from .adapters.apple_events import AppleEventsAdapter
from .apple_apps import discover, report
from .fingerprint import execution_fingerprint
from .installs import identify, installs
from .interfaces import describe
from .registry import EXCLUDED, NOT_IMPLEMENTED, catalog, default_adapters, module_descriptor


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="kirabridge-app-adapters")
    parser.add_argument("command", choices=(
        "catalog", "probe", "descriptor", "apple-apps", "apps", "fingerprint"))
    parser.add_argument("app", nargs="?", help="apps: bundle id, desktop id, exe name or path")
    parser.add_argument("--live", action="store_true",
                        help="apple-apps: read each running, consented app")
    parser.add_argument("--launch", action="store_true",
                        help="apple-apps: also start apps and allow consent prompts")
    args = parser.parse_args(argv)
    command = args.command
    adapters = default_adapters()
    if sys.platform == "darwin" and command in ("catalog", "descriptor"):
        adapters += [AppleEventsAdapter.for_app(app) for app in discover()]
    if command == "fingerprint":
        if sys.platform == "darwin":
            adapters += [AppleEventsAdapter.for_app(app) for app in discover()]
        out = {a.id: execution_fingerprint(a) for a in adapters}
    elif command == "apps":
        if args.app and os.path.isabs(args.app):
            out = describe(identify(args.app))
        else:
            out = [describe(i) for i in installs(args.app)]
    elif command == "apple-apps":
        out = report(args.live or args.launch, args.launch)
    elif command == "catalog":
        out = {"adapters": catalog(adapters), "not_implemented": NOT_IMPLEMENTED,
               "excluded": EXCLUDED}
    elif command == "probe":
        out = {a.id: asdict(a.probe()) for a in adapters}
    else:
        out = [module_descriptor(a) for a in adapters]
    print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
