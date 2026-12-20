"""Exercise real local OAuth redirect without opening a browser or using an account."""

import http.client
import os
import socket
import tempfile
import time
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

os.environ["QT_QPA_PLATFORM"] = "offscreen"
import authorization
import diagnostics
import engine


def wait_for(predicate):
    deadline = time.monotonic() + 15
    while not predicate():
        app.processEvents()
        if time.monotonic() > deadline:
            raise AssertionError("OAuth dialog timed out")
        time.sleep(0.05)


app = authorization.QApplication([])
with (
    tempfile.TemporaryDirectory() as d,
    patch.object(
        authorization.QDesktopServices, "openUrl", return_value=True
    ) as browser,
):
    engine.BASE[-1] = str(Path(d) / "oauth.conf")
    diagnostics.FILE = Path(d) / "diagnostics.log"
    with socket.socket() as server:
        server.bind(("127.0.0.1", 53682))
        server.listen()
        dialog = authorization.Login(None, "Demo", "drive")
        wait_for(lambda: dialog.ended)
        assert "OAUTH_PORT_BUSY" in diagnostics.read()
        dialog.reject()
    dialog = authorization.Login(None, "Demo", "drive")
    try:
        wait_for(lambda: dialog.url or dialog.ended)
        assert dialog.url and browser.called
        url = urlsplit(dialog.url)
        conn = http.client.HTTPConnection("127.0.0.1", url.port, timeout=5)
        conn.request("GET", url.path + "?" + url.query)
        response = conn.getresponse()
        assert (
            response.status in (302, 307)
            and urlsplit(response.getheader("Location")).hostname
            == "accounts.google.com"
        )
        conn.close()
    finally:
        dialog.reject()
    assert "Demo" not in engine.remotes()
