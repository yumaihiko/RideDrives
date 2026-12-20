import os

os.environ["QT_QPA_PLATFORM"] = "offscreen"
from unittest.mock import patch

from app import STYLE, Account, QApplication, Window
from engine import Mount

app = QApplication([])
app.setStyleSheet(STYLE)
with patch("app.remotes", return_value=[]):
    w = Window()
    assert not w.mount.isEnabled()
    d = Account(w)
    d.kind.setCurrentIndex(1)
    assert not d.host.isHidden()
    d.kind.setCurrentIndex(0)
    assert d.host.isHidden()
    for index, port in [(4, "21"), (5, "990"), (6, "21"), (1, "22")]:
        d.kind.setCurrentIndex(index)
        assert not d.host.isHidden() and d.port.placeholderText() == port
with patch("app.remotes", return_value=["Project"]):
    w.reload("Project")
    assert w.mount.isEnabled()
    assert not w.open.isEnabled()
m = Mount("Project", "src", True, True)
assert m.source == "Project:src" and "--read-only" in m.args
with patch.object(m, "stats", return_value=(1, 0)):
    try:
        m.stop()
    except RuntimeError:
        pass
    else:
        raise AssertionError("Allowed unmount while uploads pending")

import tempfile
from pathlib import Path

from PySide6.QtCore import QThreadPool

import engine

assert not w.timer.isActive()
w.active["Project"] = m
w.update_controls()
assert w.timer.isActive()
w.active.clear()
w.update_controls()
assert not w.timer.isActive()
results = []
w.task(lambda: 42, results.append, "test")
assert QThreadPool.globalInstance().waitForDone(5000)
app.processEvents()
assert results == [42] and w.isEnabled()
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "test.conf"
    path.write_text("[Drive01]\ntype = drive\n[dev-1]\ntype = sftp\n", encoding="utf8")
    with patch.object(engine, "BASE", ["rclone", "--config", str(path)]):
        assert engine.remotes() == ["Drive01", "dev-1"]

assert engine.drive_target("Z:", {"C"}) == "Z:"
assert engine.drive_target("", {"R"}) == "S:"
try:
    engine.drive_target("Z:", {"Z"})
except ValueError:
    pass
else:
    raise AssertionError("Drive letter collision")
from PySide6.QtCore import QSettings

with (
    tempfile.TemporaryDirectory() as tmp,
    patch("app.WIN", True),
    patch("app.remotes", return_value=["CY-TEST", "Other"]),
):
    ui = Window()
    ui.settings = QSettings(str(Path(tmp) / "settings.ini"), QSettings.IniFormat)
    ui.reload("CY-TEST")
    ui.letter.setCurrentIndex(ui.letter.findData("Z:"))
    ui.letter.activated.emit(ui.letter.currentIndex())
    ui.box.setCurrentIndex(1)
    assert ui.letter.currentData() == ""
    ui.box.setCurrentIndex(0)
    assert ui.letter.currentData() == "Z:"
    with patch.object(
        engine, "BASE", [str(engine.EXE), "--config", str(Path(tmp) / "test.conf")]
    ):
        engine.run(
            "config",
            "create",
            "CY-TEST",
            "sftp",
            "host",
            "localhost",
            "user",
            "demo",
            "port",
            "22",
            "--no-output",
        )
        dlg = Account(ui, "CY-TEST")
        assert dlg.host.text() == "localhost" and not dlg.password.text()
        dlg.port.setText("2222")
        dlg.password.setText("temporary-test")
        dlg.validate()
        engine.update(*dlg.values)
        old = engine.connection("CY-TEST")
        assert old["port"] == "2222" and old["pass"]
        engine.update("CY-TEST", "sftp", "localhost", "demo", "2222", "")
        assert engine.connection("CY-TEST")["pass"] == old["pass"]
        with patch.object(
            engine, "run", side_effect=RuntimeError("knownhosts: key mismatch")
        ):
            try:
                engine.check_directory("CY-TEST", "CY-TEST:")
            except RuntimeError as exc:
                assert "不符" in str(exc)
            else:
                raise AssertionError("Changed key accepted")
    ui.auto.click()
    ui.box.setCurrentIndex(1)
    assert not ui.auto.isChecked()
    ui.box.setCurrentIndex(0)
    assert ui.auto.isChecked()
    with (
        patch("app.QSystemTrayIcon.isSystemTrayAvailable", return_value=False),
        patch("drivers.installed", return_value=True),
        patch.object(ui, "toggle") as mount,
    ):
        ui.startup()
        app.processEvents()
        mount.assert_called_once()

import subprocess
from unittest.mock import MagicMock

config = {"type": "sftp", "host": "example.invalid", "port": "2022"}
sock = MagicMock()
sock.__enter__.return_value.recv.return_value = b"SSH-2.0-test"
with (
    patch.object(engine.socket, "create_connection", return_value=sock),
    patch.object(
        engine,
        "run",
        side_effect=[subprocess.TimeoutExpired(["lsjson"], 35), '{"IsDir":true}'],
    ) as probe,
):
    try:
        engine.check_directory("CY-TEST", "CY-TEST:/home/container/", config)
    except RuntimeError as error:
        assert "預設目錄可連線" in str(error)
    else:
        raise AssertionError("Silently switched path")
    assert "--sftp-shell-type" in probe.call_args.args

import time

import diagnostics
from authorization import LINK

assert LINK.search(b"http://127.0.0.1:53682/auth?state=test_key-1\n")
assert not LINK.search(b"https://example.org/auth?state=test_key-1\n")
with (
    tempfile.TemporaryDirectory() as tmp,
    patch.object(diagnostics, "FILE", Path(tmp) / "test.log"),
):
    diagnostics.record(
        "callback",
        "drive",
        "http://127.0.0.1:53682/?code=sensitive-value invalid_grant",
        time.monotonic(),
    )
    summary = diagnostics.read()
    assert (
        "OAUTH_EXPIRED" in summary
        and "sensitive-value" not in summary
        and "127.0.0.1" not in summary
    )
