"""Safe application launching, closing, and window switching on Windows."""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
from pathlib import Path

import psutil
import pygetwindow as gw

from core.models import AutomationResult

logger = logging.getLogger("meeranvi.automation.apps")

COMMON_APP_ALIASES: dict[str, list[str]] = {
    "notepad": ["notepad.exe"],
    "calculator": ["calc.exe"],
    "calc": ["calc.exe"],
    "paint": ["mspaint.exe"],
    "mspaint": ["mspaint.exe"],
    "explorer": ["explorer.exe"],
    "file explorer": ["explorer.exe"],
    "chrome": [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        "chrome.exe",
    ],
    "edge": [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        "msedge.exe",
    ],
    "msedge": [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        "msedge.exe",
    ],
    "vscode": [
        str(Path.home() / r"AppData\Local\Programs\Microsoft VS Code\Code.exe"),
        "code.cmd",
        "code",
    ],
    "code": [
        str(Path.home() / r"AppData\Local\Programs\Microsoft VS Code\Code.exe"),
        "code.cmd",
        "code",
    ],
    "cmd": ["cmd.exe"],
    "powershell": ["powershell.exe"],
    "terminal": ["wt.exe", "powershell.exe"],
    "wt": ["wt.exe"],
    "task manager": ["taskmgr.exe"],
    "taskmgr": ["taskmgr.exe"],
    "vlc": [
        r"C:\Program Files\VideoLAN\VLC\vlc.exe",
        r"C:\Program Files (x86)\VideoLAN\VLC\vlc.exe",
        "vlc.exe",
    ],
    "spotify": [
        str(Path.home() / r"AppData\Roaming\Spotify\Spotify.exe"),
        "spotify.exe",
    ],
}

CRITICAL_PROTECTED_PROCS = {
    "system",
    "smss.exe",
    "csrss.exe",
    "wininit.exe",
    "services.exe",
    "lsass.exe",
    "winlogon.exe",
    "svchost.exe",
    "explorer.exe",
    "dwm.exe",
}


class AppLauncher:
    """Safely launches, closes, and switches Windows applications."""

    @staticmethod
    def _resolve_executable(app_name: str) -> str | None:
        key = app_name.strip().lower()
        candidates = COMMON_APP_ALIASES.get(key, [app_name.strip(), f"{app_name.strip()}.exe"])
        for cand in candidates:
            p = Path(cand)
            if p.is_file():
                return str(p)
            found = shutil.which(cand)
            if found:
                return found

        # Search Windows Start Menu shortcuts (.lnk)
        start_dirs = [
            Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
            Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
        ]
        for sdir in start_dirs:
            if not sdir.exists():
                continue
            for lnk in sdir.rglob("*.lnk"):
                if key in lnk.stem.lower():
                    return str(lnk)
        return None

    def launch(self, app_name: str) -> AutomationResult:
        target = self._resolve_executable(app_name)
        if not target:
            return AutomationResult(
                success=False,
                action="open_app",
                message=f"Could not locate application '{app_name}' on this system.",
            )
        try:
            if target.lower().endswith(".lnk"):
                os.startfile(target)  # noqa: S606 - validated Start Menu shortcut
            else:
                subprocess.Popen(
                    [target],
                    shell=False,
                    creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
                )
            logger.info("Launched app '%s' via %s", app_name, target)
            return AutomationResult(
                success=True,
                action="open_app",
                message=f"Opened {app_name}.",
                data={"app": app_name, "target": target},
            )
        except Exception as exc:
            logger.error("Failed launching '%s': %s", app_name, exc)
            return AutomationResult(
                success=False,
                action="open_app",
                message=f"Failed to open {app_name}: {exc}",
            )

    def close(self, app_name: str) -> AutomationResult:
        key = app_name.strip().lower().removesuffix(".exe")
        exe_target = f"{key}.exe"
        if exe_target in CRITICAL_PROTECTED_PROCS:
            return AutomationResult(
                success=False,
                action="close_app",
                message=f"Refusing to terminate protected Windows process '{exe_target}'.",
            )

        closed_count = 0
        for proc in psutil.process_iter(["pid", "name"]):
            try:
                pname = (proc.info["name"] or "").lower()
                if pname == exe_target or pname.removesuffix(".exe") == key:
                    proc.terminate()
                    closed_count += 1
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue

        if closed_count == 0:
            return AutomationResult(
                success=False,
                action="close_app",
                message=f"No running process matched '{app_name}'.",
            )
        return AutomationResult(
            success=True,
            action="close_app",
            message=f"Closed {closed_count} instance(s) of {app_name}.",
            data={"closed": closed_count},
        )

    @staticmethod
    def list_windows() -> list[dict[str, object]]:
        windows = []
        for w in gw.getAllWindows():
            title = (w.title or "").strip()
            if title and w.visible:
                windows.append(
                    {
                        "title": title,
                        "left": w.left,
                        "top": w.top,
                        "width": w.width,
                        "height": w.height,
                        "minimized": w.isMinimized,
                    }
                )
        return windows

    @staticmethod
    def switch_window(title_query: str) -> AutomationResult:
        q = title_query.strip().lower()
        for w in gw.getAllWindows():
            title = (w.title or "").strip()
            if title and q in title.lower():
                try:
                    if w.isMinimized:
                        w.restore()
                    w.activate()
                    return AutomationResult(
                        success=True,
                        action="switch_window",
                        message=f"Switched to window '{title}'.",
                        data={"title": title},
                    )
                except Exception as exc:
                    return AutomationResult(
                        success=False,
                        action="switch_window",
                        message=f"Found '{title}' but could not focus it: {exc}",
                    )
        return AutomationResult(
            success=False,
            action="switch_window",
            message=f"No open window matched '{title_query}'.",
        )
