"""Exercise the actual VFS against a counted HTTP origin without a kernel mount."""

import functools
import http.server
import os
import socket
import subprocess
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

import engine


class Origin(http.server.SimpleHTTPRequestHandler):
    reads = lists = 0

    def do_GET(self):
        if self.path == "/":
            Origin.lists += 1
        else:
            Origin.reads += 1
        super().do_GET()

    def log_message(self, *args):
        pass


def port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return "127.0.0.1:" + str(s.getsockname()[1])


def main():
    with tempfile.TemporaryDirectory() as tmp:
        engine.HOME = Path(tmp)
        root = Path(tmp) / "origin"
        root.mkdir()
        data = b"X" * 1048576
        (root / "code.txt").write_bytes(data)
        origin = http.server.ThreadingHTTPServer(
            ("127.0.0.1", 0), functools.partial(Origin, directory=root)
        )
        threading.Thread(target=origin.serve_forever, daemon=True).start()
        m = engine.Mount("Test", "", True, True)
        m.addr = port()
        m.key = "test-only"
        addr = port()
        m.proc = subprocess.Popen(
            [
                str(engine.EXE),
                "--config",
                str(Path(tmp) / "test.conf"),
                "serve",
                "http",
                ":http:",
                "--http-url",
                f"http://127.0.0.1:{origin.server_port}/",
                "--addr",
                addr,
                "--rc",
                "--rc-addr",
                m.addr,
            ]
            + m.args,
            env=dict(os.environ, RCLONE_RC_USER="ride", RCLONE_RC_PASS=m.key),
        )

        def get(file):
            with urllib.request.urlopen("http://" + addr + "/" + file, timeout=5) as r:
                return r.read()

        try:
            for _ in range(80):
                try:
                    m.stats()
                    break
                except OSError:
                    time.sleep(0.1)
            assert b"code.txt" in get("")
            assert get("code.txt") == data
            cold = (Origin.lists, Origin.reads)
            assert min(cold) > 0
            for _ in range(5):
                assert b"code.txt" in get("")
                assert get("code.txt") == data
            print(
                "First directory and file GETs",
                cold,
                "after five repeats",
                Origin.lists,
                Origin.reads,
            )
            assert cold == (Origin.lists, Origin.reads)
            (root / "new.txt").write_bytes(data)
            assert b"new.txt" not in get("")
            m.call("vfs/forget")
            assert b"new.txt" in get("")
            m.stop()
        finally:
            if m.proc.poll() is None:
                m.proc.terminate()
                m.proc.wait()
            origin.shutdown()
            origin.server_close()


if __name__ == "__main__":
    main()
