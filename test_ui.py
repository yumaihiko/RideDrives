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
