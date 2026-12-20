import hashlib
import os
import subprocess
import sys
import tempfile
from pathlib import Path

WIN = sys.platform == "win32"
NAME = "WinFsp" if WIN else "macFUSE"
MAC_SHA = "92c21ef2db4199bcf5bddc8e6efb57b23ecb9715f74ab38cba2c77ab226d3830"
WIN_SHA = "36ce01f9eedbbe6842b7fb4bedc79d7d4f71983e8aceb6877b46a07b331c7e19"
WIN_URL = "https://github.com/winfsp/winfsp/releases/download/v2.2/winfsp-2.2.26323.msi"
MAC_URL = "https://github.com/macfuse/macfuse/releases/download/macfuse-5.5.0/macfuse-5.5.0.dmg"


def verify(file, digest):
    if hashlib.sha256(file.read_bytes()).hexdigest() != digest:
        raise RuntimeError("驅動程式完整性檢查失敗，已取消安裝。")


def installed():
    if WIN:
        import winreg

        try:
            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"SOFTWARE\WinFsp",
                0,
                winreg.KEY_READ | winreg.KEY_WOW64_32KEY,
            ) as k:
                folder = winreg.QueryValueEx(k, "InstallDir")[0]
            return (Path(folder) / "bin" / "winfsp-x64.dll").exists()
        except OSError:
            return False
    return Path("/Library/Filesystems/macfuse.fs").exists()


def install():
    with tempfile.TemporaryDirectory() as temp:
        if WIN:
            system = Path(os.environ["SystemRoot"]) / "System32"
            file = Path(temp) / "WinFsp.msi"
            subprocess.run(
                [
                    system / "curl.exe",
                    "-fsSL",
                    "--max-time",
                    "180",
                    "-o",
                    file,
                    WIN_URL,
                ],
                check=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            verify(file, WIN_SHA)
            result = subprocess.run(
                [system / "msiexec.exe", "/i", file, "/passive", "/norestart"],
                check=False,
            )
            if result.returncode == 3010:
                return "請重新啟動電腦以完成安裝。"
            result.check_returncode()
        else:
            image = Path(__file__).resolve().parent / "macfuse.dmg"
            verify(image, MAC_SHA)
            volume = Path(temp) / "driver"
            subprocess.run(
                [
                    "/usr/bin/hdiutil",
                    "attach",
                    "-readonly",
                    "-nobrowse",
                    "-mountpoint",
                    volume,
                    image,
                ],
                check=True,
            )
            try:
                packages = [
                    p for p in volume.glob("*.pkg") if "uninstall" not in p.name.lower()
                ]
                if len(packages) != 1:
                    raise RuntimeError("找不到 macFUSE 安裝程式")
                subprocess.run(["/usr/bin/open", "-W", packages[0]], check=True)
            finally:
                subprocess.run(["/usr/bin/hdiutil", "detach", volume], check=False)
    if not installed():
        raise RuntimeError("未完成安裝，請確認權限後再試。")
    return NAME + " 已安裝。如系統要求，請批准驅動並重新啟動。"
