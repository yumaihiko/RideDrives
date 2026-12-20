"""Local and CI reproducible build entry point."""

import hashlib
import io
import os
import platform
import subprocess
import sys
import zipfile
from pathlib import Path

import drivers

digests = {
    "windows-amd64": "1c75923b4d3f0b3d1faf16447a442b5aaed0cfc32997b3381eb96fd087603a30",
    "osx-amd64": "1616b25d5c5fd07a52498d09480a4fdbeb42e0d21cd3246d2d7df5dddd5ce35a",
    "osx-arm64": "14a9c5eb9f699a749470c898974412092eee204d74d3395486e3307c255021f7",
    "linux-amd64": "7d69057e69385f6514a9684c7eaa424d972096b130284bb34dd967c4ed4f9dad",
}
win = sys.platform == "win32"
mac = sys.platform == "darwin"
target = ("windows" if win else "osx" if mac else "linux") + (
    "-arm64" if platform.machine().lower() in ("arm64", "aarch64") else "-amd64"
)
exe = "rclone.exe" if win else "rclone"
name = "rclone-v1.70.3-" + target


def run(*cmd):
    subprocess.run(cmd, check=True)


def fetch():
    data = subprocess.check_output(
        [
            "curl",
            "-fsSL",
            "--retry",
            "3",
            "https://downloads.rclone.org/v1.70.3/" + name + ".zip",
        ]
    )
    if hashlib.sha256(data).hexdigest() != digests[target]:
        raise RuntimeError("Checksum mismatch")
    Path(exe).write_bytes(zipfile.ZipFile(io.BytesIO(data)).read(name + "/" + exe))
    Path(exe).chmod(0o755)
    run(str(Path(exe).resolve()), "mount", "--help")


if __name__ == "__main__":
    fetch()
    if os.environ.get("GITHUB_ACTIONS") == "true":
        run(sys.executable, "test_login.py")
    run(sys.executable, "test_cache.py")
    run(sys.executable, "test_ui.py")
    if not (win or mac):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    run(sys.executable, "app.py", "--self-test")
    extra = []
    if mac:
        run("curl", "-fsSL", "--retry", "3", "-o", "macfuse.dmg", drivers.MAC_URL)
        drivers.verify(Path("macfuse.dmg"), drivers.MAC_SHA)
        extra = ["--add-data", "macfuse.dmg:.", "--add-data", "MACFUSE-LICENSE.txt:."]
    if win or mac:
        bundle = [
            sys.executable,
            "-m",
            "PyInstaller",
            "--noconfirm",
            "--windowed",
            "--onefile" if win else "--onedir",
            "--name",
            "RideDrive",
            "--icon",
            "RideDrive.ico" if win else "RideDrive.icns",
            "--add-binary",
            exe + ":.",
            "--add-data",
            "RideDrive.ico:.",
            "--add-data",
            "RCLONE-LICENSE.txt:.",
            *extra,
            "app.py",
        ]
        run(*bundle)
        binary = (
            "dist/RideDrive.exe"
            if win
            else "dist/RideDrive.app/Contents/MacOS/RideDrive"
        )
        subprocess.run([binary, "--self-test"], check=True, timeout=90)
        if win:
            from windows_msi import manifest

            bundle[bundle.index("--onefile")] = "--onedir"
            run(*bundle)
            manifest()
            run(
                "dotnet",
                "tool",
                "install",
                "wix",
                "--tool-path",
                "build/tools",
                "--version",
                "5.0.2",
            )
            run(
                "build/tools/wix.exe",
                "build",
                "-arch",
                "x64",
                "-d",
                "ReleaseVersion=0.2." + os.environ.get("GITHUB_RUN_NUMBER", "0"),
                "setup.wxs",
                "build/runtime.wxs",
                "-o",
                "dist/RideDrive.msi",
            )
        if mac:
            stage = Path("build/disk")
            stage.mkdir(exist_ok=True)
            run("ditto", "dist/RideDrive.app", str(stage / "RideDrive.app"))
            if not (stage / "Applications").is_symlink():
                os.symlink("/Applications", stage / "Applications")
            run(
                "hdiutil",
                "create",
                "-ov",
                "-volname",
                "RideDrive",
                "-srcfolder",
                str(stage),
                "-format",
                "UDZO",
                "dist/RideDrive-" + target + ".dmg",
            )
