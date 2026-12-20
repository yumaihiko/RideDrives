"""Run only on the disposable Windows Actions runner."""

import os
import subprocess
import time
from pathlib import Path

msi = Path("dist/RideDrive.msi").resolve()
installed = Path(os.environ["LOCALAPPDATA"]) / "RideDrive" / "RideDrive.exe"


def setup(action):
    log = Path("build") / ("msi-" + action + ".log")
    result = subprocess.run(
        ["msiexec.exe", "/" + action, msi, "/qn", "/norestart", "/L*v", log],
        timeout=180,
        check=False,
    )
    if result.returncode:
        lines = log.read_text(encoding="utf-16", errors="replace").splitlines()
        print([line for line in lines if "Error " in line][-10:])
        result.check_returncode()


def launch(executable):
    start = time.perf_counter()
    subprocess.run([executable, "--first-run", "--self-test"], timeout=60, check=True)
    print(
        "Startup, lock, UI, engine version and exit (ms):",
        round(1000 * (time.perf_counter() - start)),
        executable,
    )


setup("i")
try:
    launch(installed)
    launch(installed)
    launch(Path("dist/RideDrive.exe").resolve())
finally:
    setup("x")
if installed.exists():
    raise RuntimeError("Uninstall left the application executable behind")
