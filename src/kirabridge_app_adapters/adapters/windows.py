"""UI Automation and Office COM through Windows PowerShell, window list through Win32."""

from __future__ import annotations

import base64
import shutil
import sys

from ..core import Adapter, Availability, HostError, NotDispatched, Param
from ..transport import parse_json, worker

_PRELUDE = (
    "$ErrorActionPreference='Stop';$ProgressPreference='SilentlyContinue';"
    "[Console]::InputEncoding=[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
)

# Loaded on the first UI Automation request; compiling costs most of a cold start.
_UIA_SETUP = (
    "Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes;"
    # Without these providers classic Win32 controls show up as panes without patterns.
    # Registration walks the call stack and fails on PowerShell frames: use a fresh thread.
    "$n=[Reflection.Assembly]::LoadWithPartialName('UIAutomationClientsideProviders').GetName();"
    "Add-Type -ReferencedAssemblies ([System.Windows.Automation.ClientSettings].Assembly.Location),"
    "([System.Windows.Automation.ControlType].Assembly.Location) -TypeDefinition "
    "'public static class Kbaa{public static void Register(System.Reflection.AssemblyName n)"
    "{var t=new System.Threading.Thread(delegate(){"
    "System.Windows.Automation.ClientSettings.RegisterClientSideProviderAssembly(n);});"
    "t.Start();t.Join();}}';"
    "[Kbaa]::Register($n);$script:uia=$true;"
)
_UIA = (
    "if(-not $script:uia){" + _UIA_SETUP + "};"
    "$A=[System.Windows.Automation.AutomationElement];"
    "$C=[System.Windows.Automation.Condition]::TrueCondition;"
    "$byPid=New-Object System.Windows.Automation.PropertyCondition($A::ProcessIdProperty,"
    "[int]$p.pid);"
    "$wins=@($A::RootElement.FindAll('Children',$byPid));"
)
_UIA_WINDOWS = _UIA + (
    "ConvertTo-Json -Compress @{windows=@($wins|%{@{name=$_.Current.Name;"
    "handle=$_.Current.NativeWindowHandle;"
    "automation_id=$_.Current.AutomationId;class_name=$_.Current.ClassName}})}"
)
# Exactly one window of the process, by handle and/or name; both must agree if both are given.
_UIA_WINDOW = _UIA + (
    "$w=@($wins|?{(-not $p.window_handle -or $_.Current.NativeWindowHandle -eq $p.window_handle)"
    " -and (-not $p.window_name -or $_.Current.Name -ceq $p.window_name)});"
    "if($w.Count -ne 1){'{\"not_dispatched\":\"target_not_unique\"}';return};"
)
_UIA_ELEMENTS = _UIA_WINDOW + (
    "ConvertTo-Json -Compress @{elements=@($w[0].FindAll('Descendants',$C)|Select -First 500|%{"
    "@{name=$_.Current.Name;automation_id=$_.Current.AutomationId;"
    "runtime_id=($_.GetRuntimeId() -join '.');"
    "control_type=$_.Current.ControlType.ProgrammaticName}})}"
)
_UIA_INVOKE = _UIA_WINDOW + (
    "$all=$w[0].FindAll('Descendants',$C);"
    "$e=@($all|?{(-not $p.automation_id -or $_.Current.AutomationId -ceq $p.automation_id)"
    " -and (-not $p.runtime_id -or ($_.GetRuntimeId() -join '.') -ceq $p.runtime_id)});"
    "if($e.Count -ne 1){'{\"not_dispatched\":\"target_not_unique\"}';return};"
    "$x=$null;"
    "if(-not $e[0].TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern,"
    "[ref]$x)){'{\"not_dispatched\":\"no_action\"}';return};"
    "$x.Invoke();"
    "'{\"requested\":true}'"
)

# ProgID and collection per Office app; only running instances are attached.
_OFFICE = {
    "word": ("Word.Application", "Documents"),
    "excel": ("Excel.Application", "Workbooks"),
    "powerpoint": ("PowerPoint.Application", "Presentations"),
}
_OFFICE_DOCS = (
    "try{$o=[Runtime.InteropServices.Marshal]::GetActiveObject($p.progid)}"
    "catch{'{\"not_dispatched\":\"app_not_running\"}';return};"
    "ConvertTo-Json -Compress @{version=[string]$o.Version;"
    "documents=@($o.($p.collection)|%{$_.FullName})}"
)

SCRIPTS = {"windows": _UIA_WINDOWS, "elements": _UIA_ELEMENTS, "invoke": _UIA_INVOKE,
           "office": _OFFICE_DOCS}


def server_script() -> str:
    """One helper that runs the fixed scripts above; a request names one and gives values."""
    table = ";".join(f"'{name}'={{{body}}}" for name, body in SCRIPTS.items())
    return _PRELUDE + (
        "$script:uia=$false;$ops=@{" + table + "};"
        "while($null -ne ($line=[Console]::In.ReadLine())){"
        "try{$r=$line|ConvertFrom-Json;$p=$r.params;$out=& $ops[[string]$r.op]}"
        "catch{$out=ConvertTo-Json -Compress @{error=[string]$_.Exception.Message}};"
        "[Console]::Out.WriteLine([string]$out);[Console]::Out.Flush()}"
    )


def powershell(executable: str, op: str, params: dict, timeout: float):
    """Fixed scripts as -EncodedCommand; parameters only through stdin as JSON."""
    encoded = base64.b64encode(server_script().encode("utf-16-le")).decode()
    argv = [executable, "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded]
    request = {"op": op, "params": params}
    reply = parse_json(worker("powershell", argv).request(request, timeout))
    if isinstance(reply, dict):
        if "not_dispatched" in reply:
            raise NotDispatched(reply["not_dispatched"])
        if "error" in reply:
            raise HostError("powershell_error", str(reply["error"]))
    return reply


class _PowerShellAdapter(Adapter):
    platforms = ("win32",)

    def __init__(self, executable: str = "powershell.exe"):
        super().__init__()
        self.executable = executable

    def _probe(self):
        return Availability("available" if shutil.which(self.executable) else "unavailable")


class UIAutomationAdapter(_PowerShellAdapter):
    """A window is bound by ``window_handle`` (from ``windows``), its name, or both; an
    element by ``automation_id`` and/or ``runtime_id`` (from ``elements``)."""

    id = "windows.uia"
    interface = "UI Automation"

    def __init__(self, executable: str = "powershell.exe"):
        super().__init__(executable)
        pid = {"pid": Param("integer")}
        window = {**pid, "window_name": Param(required=False),
                  "window_handle": Param("integer", required=False)}
        self.add("windows", "read",
                 lambda p, t: powershell(self.executable, "windows", p, t), pid)
        self.add("elements", "read", self._bound("elements"), window)
        self.add("invoke", "execute", self._bound("invoke"),
                 {**window, "automation_id": Param(required=False),
                  "runtime_id": Param(required=False, max_length=200)})

    def _bound(self, op: str):
        def handle(params, timeout):
            if not (params.get("window_name") or params.get("window_handle")):
                raise NotDispatched("invalid_parameter", "window_name or window_handle needed")
            if op == "invoke" and not (params.get("automation_id") or params.get("runtime_id")):
                raise NotDispatched("invalid_parameter", "automation_id or runtime_id needed")
            return powershell(self.executable, op, params, timeout)

        return handle


class OfficeComAdapter(_PowerShellAdapter):
    """Windows PowerShell 5.1 is required: GetActiveObject is missing in PowerShell 7."""

    id = "windows.office-com"
    interface = "Office COM object model"

    def __init__(self, executable: str = "powershell.exe"):
        super().__init__(executable)
        self.add("documents", "read", self._documents, {"app": Param(choices=tuple(_OFFICE))})

    def _documents(self, params, timeout):
        progid, collection = _OFFICE[params["app"]]
        return powershell(
            self.executable, "office", {"progid": progid, "collection": collection}, timeout)


class Win32Adapter(Adapter):
    id = "windows.win32"
    interface = "Win32 window enumeration"
    platforms = ("win32",)

    def __init__(self):
        super().__init__()
        self.add("windows", "read", self._windows)

    def _windows(self, params, timeout):
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        windows = []

        def visit(hwnd, _):
            if user32.IsWindowVisible(wintypes.HWND(hwnd)):
                title = ctypes.create_unicode_buffer(512)
                user32.GetWindowTextW(wintypes.HWND(hwnd), title, 512)
                pid = wintypes.DWORD()
                user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
                windows.append({"handle": hwnd, "pid": pid.value, "title": title.value})
            return True

        if not user32.EnumWindows(callback_type(visit), 0):
            raise HostError("win32_error", str(ctypes.get_last_error()))
        return {"windows": windows}

    def _probe(self):
        return Availability("available" if sys.platform == "win32" else "unavailable")
