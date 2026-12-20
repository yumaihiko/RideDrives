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
