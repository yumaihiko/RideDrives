"""Manage the current user's optional login item."""

import plistlib
import subprocess
import sys
from pathlib import Path

RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
LABEL = "io.github.yumaihiko.RideDrive"
PLIST = Path.home() / "Library" / "LaunchAgents" / (LABEL + ".plist")


def command():
    args = [sys.executable]
    if not getattr(sys, "frozen", False):
        args.append(str(Path(__file__).with_name("app.py").resolve()))
    return args + ["--login"]


def enabled():
    if sys.platform == "win32":
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN) as k:
                return winreg.QueryValueEx(k, "RideDrive")[
                    0
                ] == subprocess.list2cmdline(command())
        except OSError:
            return False
    return sys.platform == "darwin" and PLIST.is_file()


def configure(on):
    if sys.platform == "win32":
        import winreg

        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN) as k:
            if on:
                winreg.SetValueEx(
                    k, "RideDrive", 0, winreg.REG_SZ, subprocess.list2cmdline(command())
                )
            else:
                try:
                    winreg.DeleteValue(k, "RideDrive")
                except FileNotFoundError:
                    pass
    elif sys.platform == "darwin":
        if on:
            if (
                sys.executable.startswith("/Volumes/")
                or "/AppTranslocation/" in sys.executable
            ):
                raise OSError("請先將 RideDrive 移到 Applications 再啟動。")
            PLIST.parent.mkdir(parents=True, exist_ok=True)
            temp = PLIST.with_suffix(".tmp")
            temp.write_bytes(
                plistlib.dumps(
                    {
                        "Label": LABEL,
                        "ProgramArguments": command(),
                        "RunAtLoad": True,
                        "LimitLoadToSessionType": "Aqua",
                    }
                )
            )
            temp.replace(PLIST)
        else:
            PLIST.unlink(missing_ok=True)
    else:
        raise OSError("只支援 Windows 和 macOS。")
