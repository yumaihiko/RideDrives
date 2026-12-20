import base64
import http.client
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WIN = sys.platform == "win32"
HOME = Path.home() / ".ridedrive"
HOME.mkdir(mode=0o700, exist_ok=True)
EXE = ROOT / ("rclone.exe" if WIN else "rclone")
BASE = [str(EXE), "--config", str(HOME / "accounts.conf")]
FLAGS = subprocess.CREATE_NO_WINDOW if WIN else 0


def run(*args, data="", timeout=30):
    result = subprocess.run(
        BASE + list(args),
        check=False,
        input=data,
        capture_output=True,
        encoding="utf8",
        errors="replace",
        creationflags=FLAGS,
        timeout=timeout,
    )
    if result.returncode:
        raise RuntimeError(result.stderr[-600:] or "連線失敗")
    return result.stdout.strip()


def remotes():
    # Our private rclone file has one INI section per account. Never cache secrets.
    try:
        with Path(BASE[-1]).open(encoding="utf-8-sig") as config:
            return [
                match[1]
                for line in config
                if (
                    match := re.fullmatch(
                        r"\[([A-Za-z][A-Za-z0-9_-]{1,30})\]", line.strip()
                    )
                )
            ]
    except FileNotFoundError:
        return []


def create(name, provider, host, user, port, password):
    opts = []
    if provider in ("ftp", "explicit_tls", "tls"):
        opts = [
            "host",
            host,
            "user",
            user,
            "port",
            port,
            "pass",
            run("obscure", "-", data=password),
            "--no-obscure",
        ]
        if provider != "ftp":
            opts.extend([provider, "true"])
        provider = "ftp"
    elif provider == "sftp":
        known = Path.home() / ".ssh" / "known_hosts"
        if not known.exists():
            raise ValueError("請先在終端機用 ssh 登入伺服器並核對主機指紋。")
        opts = [
            "host",
            host,
            "user",
            user,
            "port",
            port,
            "known_hosts_file",
            str(known),
        ]
        if password:
            opts += ["pass", run("obscure", "-", data=password), "--no-obscure"]
        else:
            opts += ["key_use_agent", "true"]
    run("config", "create", name, provider, *opts, "--no-output", timeout=240)


def options(fast):
    return [
        "--vfs-cache-mode",
        "full",
        "--cache-dir",
        str(HOME / "cache"),
        "--vfs-cache-max-size",
        "10G",
        "--vfs-cache-max-age",
        "48h",
        "--dir-cache-time",
        "10m" if fast else "15s",
        "--poll-interval",
        "1m" if fast else "10s",
        "--vfs-write-back",
        "2s",
        "--buffer-size",
        "512K",
        "--vfs-read-ahead",
        "4M",
        "--vfs-read-chunk-size",
        "4M",
        "--vfs-read-chunk-size-limit",
        "64M",
    ]


class Mount:
    def __init__(self, name, path, fast, readonly):
        self.name = name
        self.source = name + ":" + path
        if WIN:
            # Avoid probing sleeping disks and disconnected network shares.
            import ctypes

            mask = ctypes.windll.kernel32.GetLogicalDrives()
            if not mask:
                raise OSError("無法取得可用磁碟")
            drives = {chr(65 + i) for i in range(26) if mask & (1 << i)}
        self.target = (
            next(
                (c + ":" for c in "RSTUVWXYZQPONMLKJIHGFED" if c not in drives),
                None,
            )
            if WIN
            else str(Path.home() / "RideDrive" / name)
        )
        if not self.target:
            raise ValueError("沒有可用磁碟代號")
        self.args = options(fast) + (["--read-only"] if readonly else [])
        self.log = HOME / (name + ".log")
        self.proc = None

    def start(self):
        if not WIN:
            folder = Path(self.target)
            folder.mkdir(parents=True, exist_ok=True)
            if any(folder.iterdir()):
                raise ValueError("掛載資料夾必須為空")
        if not json.loads(run("lsjson", self.source, "--stat"))["IsDir"]:
            raise ValueError("請選擇資料夾。")
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.addr = "127.0.0.1:" + str(s.getsockname()[1])
        self.key = secrets.token_urlsafe(32)
        env = dict(os.environ, RCLONE_RC_USER="ride", RCLONE_RC_PASS=self.key)
        with self.log.open("wb") as log:
            self.proc = subprocess.Popen(
                BASE
                + ["mount", self.source, self.target, "--rc", "--rc-addr", self.addr]
                + self.args,
                env=env,
                stdout=log,
                stderr=log,
                stdin=subprocess.DEVNULL,
                creationflags=FLAGS,
            )
        for _ in range(100):
            time.sleep(0.15)
            if self.proc.poll() is not None:
                raise RuntimeError(
                    self.log.read_text(errors="replace")[-500:]
                    + "\n請檢查 WinFsp 或 macFUSE 是否已安裝。"
                )
            try:
                self.call("vfs/stats")
                if (
                    os.path.exists(self.target + "\\")
                    if WIN
                    else os.path.ismount(self.target)
                ):
                    return
            except OSError:
                pass
        self.proc.terminate()
        raise RuntimeError("啟動逾時，請檢查掛載狀態")

    def call(self, path):
        token = base64.b64encode(("ride:" + self.key).encode()).decode()
        conn = http.client.HTTPConnection(self.addr, timeout=4)
        try:
            conn.request(
                "POST",
                "/" + path,
                b"{}",
                {"Authorization": "Basic " + token, "Content-Type": "application/json"},
            )
            response = conn.getresponse()
            if response.status != 200:
                raise OSError(f"磁碟控制服務回應 {response.status}")
            return json.load(response)
        except http.client.HTTPException as e:
            raise OSError("磁碟控制服務連線失敗") from e
        finally:
            conn.close()

    def stats(self):
        d = self.call("vfs/stats")["diskCache"]
        pending = d["uploadsQueued"] + d["uploadsInProgress"]
        if d["erroredFiles"] or d["outOfSpace"]:
            raise RuntimeError("快取或上傳出錯，請檢查磁碟空間及連線。")
        return pending, d["bytesUsed"] / 1048576

    def stop(self):
        if self.stats()[0]:
            raise RuntimeError("仍有檔案等待上傳，請稍後再試。")
        self.call("core/quit")
        self.proc.wait(timeout=10)
