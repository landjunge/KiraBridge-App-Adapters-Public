"""Which versions of an app are installed. Reads files and package databases, starts no app."""

from __future__ import annotations

import configparser
import os
import plistlib
import re
import shlex
import shutil
import struct
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from .core import NotDispatched


@dataclass(frozen=True)
class Install:
    platform: str  # darwin | win32 | linux
    app_id: str  # bundle id, desktop file stem or executable name
    name: str
    version: str  # "" if the system does not say
    build: str
    path: str  # bundle, executable or desktop file
    architectures: tuple[str, ...] = ()
    source: str = ""  # where the version came from


def version_tuple(version: str) -> tuple[int, ...]:
    """Leading numeric components: ``3.0.4-rc1`` -> (3, 0, 4)."""
    match = re.match(r"\s*v?(\d+(?:\.\d+)*)", version)
    return tuple(int(x) for x in match.group(1).split(".")) if match else ()


def _command(argv: Sequence[str]) -> str:
    """Output of a package query, or "" when the tool or the entry is missing."""
    try:
        done = subprocess.run(list(argv), capture_output=True, encoding="utf-8",
                              errors="replace", timeout=20, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return done.stdout.strip() if done.returncode == 0 else ""


# Executable headers give the architecture without running anything.
_MACH = {0x01000007: "x86_64", 0x0100000C: "arm64"}
_ELF = {0x3E: "x86_64", 0xB7: "arm64"}
_PE = {0x8664: "x86_64", 0xAA64: "arm64", 0x014C: "x86"}


def architectures(path: Path) -> tuple[str, ...]:
    try:
        with open(path, "rb") as file:
            head = file.read(4096)
            if head[:4] == b"\xca\xfe\xba\xbe":  # universal Mach-O
                count = min(struct.unpack(">I", head[4:8])[0], 16)
                kinds = [struct.unpack(">I", head[8 + 20 * i:12 + 20 * i])[0]
                         for i in range(count)]
                return tuple(sorted({_MACH[k] for k in kinds if k in _MACH}))
            if head[:4] == b"\xcf\xfa\xed\xfe":
                kind = struct.unpack("<I", head[4:8])[0]
                return (_MACH[kind],) if kind in _MACH else ()
            if head[:4] == b"\x7fELF":
                kind = struct.unpack("<H", head[18:20])[0]
                return (_ELF[kind],) if kind in _ELF else ()
            if head[:2] == b"MZ":
                file.seek(struct.unpack("<I", head[60:64])[0])
                pe = file.read(6)
                kind = struct.unpack("<H", pe[4:6])[0]
                return (_PE[kind],) if pe[:4] == b"PE\0\0" and kind in _PE else ()
    except (OSError, struct.error):
        pass
    return ()


# macOS

MAC_FOLDERS = ("/Applications", "/Applications/Utilities", "/System/Applications",
               "/System/Applications/Utilities", "/System/Library/CoreServices",
               "~/Applications")


def mac_install(bundle: str | Path) -> Install:
    bundle = Path(bundle)
    try:
        info = plistlib.loads((bundle / "Contents/Info.plist").read_bytes())
        app_id = info["CFBundleIdentifier"]
    except (OSError, KeyError, ValueError, plistlib.InvalidFileException) as exc:
        raise NotDispatched("not_an_app_bundle", str(bundle)) from exc
    executable = bundle / "Contents/MacOS" / str(info.get("CFBundleExecutable", ""))
    return Install(
        "darwin", app_id, str(info.get("CFBundleName") or bundle.stem),
        str(info.get("CFBundleShortVersionString", "")), str(info.get("CFBundleVersion", "")),
        str(bundle), architectures(executable) if executable.is_file() else (), "Info.plist")


def mac_installs(app_id: str | None = None, folders: Sequence[str] = MAC_FOLDERS,
                 spotlight: Callable[[Sequence[str]], str] = _command) -> list[Install]:
    bundles: set[Path] = set()
    for folder in folders:
        root = Path(folder).expanduser()
        # Suites such as Adobe's put the bundle one folder further down.
        bundles.update(root.glob("*.app"))
        bundles.update(root.glob("*/*.app"))
    if app_id:
        query = f'kMDItemCFBundleIdentifier == "{app_id}"'
        bundles.update(Path(p) for p in spotlight(["/usr/bin/mdfind", query]).splitlines())
    found = []
    for bundle in sorted(bundles):
        try:
            install = mac_install(bundle)
        except NotDispatched:
            continue
        if not app_id or install.app_id == app_id:
            found.append(install)
    return found


# Linux


def linux_application_dirs() -> list[Path]:
    home = Path.home()
    data = os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share"
    roots = [os.environ.get("XDG_DATA_HOME") or str(home / ".local/share"), *data.split(":"),
             "/var/lib/flatpak/exports/share", str(home / ".local/share/flatpak/exports/share")]
    dirs = [Path(r) / "applications" for r in roots if r]
    dirs.append(Path("/var/lib/snapd/desktop/applications"))
    return list(dict.fromkeys(dirs))


def desktop_entry(path: Path) -> configparser.SectionProxy | None:
    parser = configparser.ConfigParser(interpolation=None, strict=False, delimiters=("=",))
    parser.optionxform = str
    try:
        parser.read_string(path.read_text(encoding="utf-8", errors="replace"))
        return parser["Desktop Entry"]
    except (OSError, KeyError, configparser.Error):
        return None


def _program(command_line: str) -> str:
    try:
        words = shlex.split(command_line)
    except ValueError:
        return ""
    for word in words:
        if word == "env" or "=" in word.split("/")[0]:
            continue
        return word
    return ""


def linux_install(path: str | Path, query: Callable[[Sequence[str]], str] = _command) -> Install:
    path = Path(path)
    entry = desktop_entry(path)
    if entry is None:
        raise NotDispatched("not_a_desktop_entry", str(path))
    app_id, name = path.stem, entry.get("Name", path.stem)
    command_line = entry.get("Exec", "")
    program = shutil.which(_program(command_line)) or ""
    version = build = source = ""
    if flatpak := entry.get("X-Flatpak"):
        info = query(["flatpak", "info", flatpak])
        match = re.search(r"(?m)^\s*Version:\s*(\S+)", info)
        version, source = (match.group(1) if match else ""), "flatpak"
        commit = re.search(r"(?m)^\s*Commit:\s*(\S+)", info)
        build = commit.group(1) if commit else ""
        program = ""
    elif snap := entry.get("X-SnapInstanceName"):
        try:
            meta = Path(f"/snap/{snap}/current/meta/snap.yaml").read_text(encoding="utf-8")
        except OSError:
            meta = ""
        match = re.search(r"(?m)^version:\s*['\"]?([^'\"\n]+)", meta)
        version, source = (match.group(1).strip() if match else ""), "snap"
        program = ""
    elif program:
        real = os.path.realpath(program)
        owner = query(["dpkg-query", "-S", real]).split(":")[0]
        # Merged /usr: dpkg may know the file under its old path.
        if not owner and real.startswith("/usr/"):
            owner = query(["dpkg-query", "-S", real[4:]]).split(":")[0]
        if owner:
            build = query(["dpkg-query", "-W", "-f=${Version}", owner])
            source = f"dpkg:{owner}"
        else:
            build = query(["rpm", "-qf", "--qf", "%{VERSION}-%{RELEASE}", real])
            source = "rpm" if build else ""
        # Upstream version without distribution epoch and revision.
        version = build.split(":", 1)[-1].rsplit("-", 1)[0].split("+")[0]
    binary = Path(os.path.realpath(program)) if program else None
    return Install("linux", app_id, name, version, build, str(path),
                   architectures(binary) if binary else (), source)


def linux_installs(app_id: str | None = None, dirs: Sequence[Path] | None = None,
                   query: Callable[[Sequence[str]], str] = _command) -> list[Install]:
    found = []
    for folder in dirs if dirs is not None else linux_application_dirs():
        for path in sorted(Path(folder).glob("*.desktop")):
            if app_id and path.stem != app_id:
                continue
            entry = desktop_entry(path)
            hidden = entry is None or entry.get("NoDisplay") == "true"
            if hidden and not app_id:
                continue
            try:
                found.append(linux_install(path, query))
            except NotDispatched:
                continue
    return found


# Windows


def win_file_version(path: str) -> str:
    import ctypes
    from ctypes import wintypes

    api = ctypes.WinDLL("version")
    size = api.GetFileVersionInfoSizeW(path, None)
    if not size:
        return ""
    data = ctypes.create_string_buffer(size)
    block, length = ctypes.c_void_p(), wintypes.UINT()
    if not api.GetFileVersionInfoW(path, 0, size, data) or not api.VerQueryValueW(
            data, "\\", ctypes.byref(block), ctypes.byref(length)):
        return ""
    fixed = ctypes.cast(block, ctypes.POINTER(wintypes.DWORD * 13)).contents
    high, low = fixed[2], fixed[3]  # dwFileVersionMS / LS
    return f"{high >> 16}.{high & 0xFFFF}.{low >> 16}.{low & 0xFFFF}"


def win_install(path: str | Path) -> Install:
    path = Path(path)
    if not path.is_file() or path.suffix.lower() != ".exe":
        raise NotDispatched("not_an_executable", str(path))
    version = win_file_version(str(path)) if sys.platform == "win32" else ""
    return Install("win32", path.name.lower(), path.stem, version, version, str(path),
                   architectures(path), "file version" if version else "")


def _win_registered() -> list[str]:
    """Executables registered under App Paths, per machine and per user."""
    import winreg

    paths = []
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            root = winreg.OpenKey(hive, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths")
        except OSError:
            continue
        with root:
            for index in range(winreg.QueryInfoKey(root)[0]):
                try:
                    value = winreg.QueryValue(root, winreg.EnumKey(root, index))
                except OSError:
                    continue
                if value:
                    paths.append(os.path.expandvars(value.strip('"')))
    return paths


# Side-by-side versions that App Paths, holding one entry per name, would hide.
_WIN_PATTERNS = ("GIMP */bin/gimp-console-*.exe", "FreeCAD*/bin/FreeCAD.exe",
                 "Side Effects Software/Houdini */bin/hython.exe", "REAPER*/reaper.exe",
                 "LibreOffice*/program/soffice.exe", "obs-studio/bin/64bit/obs64.exe")


def win_installs(app_id: str | None = None) -> list[Install]:
    candidates = set(_win_registered())
    for variable in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        if root := os.environ.get(variable):
            for pattern in _WIN_PATTERNS:
                candidates.update(str(p) for p in Path(root).glob(pattern))
    found: dict[str, Install] = {}
    for candidate in sorted(candidates):
        try:
            install = win_install(candidate)
        except NotDispatched:
            continue
        if not app_id or install.app_id == app_id.lower():
            found[os.path.normcase(install.path)] = install
    return list(found.values())


# Current platform


def identify(path: str | Path) -> Install:
    reader = {"darwin": mac_install, "win32": win_install}.get(sys.platform, linux_install)
    return reader(path)


def installs(app_id: str | None = None) -> list[Install]:
    """Every installed copy, so that two versions of one app show up as two entries."""
    if app_id and not re.fullmatch(r"[A-Za-z0-9._+ -]{1,200}", app_id):
        raise NotDispatched("invalid_parameter", "app_id")
    finder = {"darwin": mac_installs, "win32": win_installs}.get(sys.platform, linux_installs)
    return finder(app_id)
