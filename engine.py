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
        known = known_file()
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
    def __init__(self, name, path, fast, readonly, letter=""):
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
            drive_target(letter, drives)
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
        check_directory(self.name, self.source)
        cache = connection(self.name).get("ride_cache", "")
        if re.fullmatch("[a-f0-9]{24}", cache):
            self.args[self.args.index("--cache-dir") + 1] = str(HOME / "cache" / cache)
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


def connection(name):
    from configparser import RawConfigParser

    cfg = RawConfigParser(strict=False)
    cfg.read(BASE[-1], encoding="utf-8-sig")
    if not cfg.has_section(name):
        raise ValueError("找不到連線設定")
    return dict(cfg[name])


def protocol(c):
    if c["type"] == "ftp":
        for mode in ("explicit_tls", "tls"):
            if c.get(mode) == "true":
                return mode
    return c["type"]


def update(name, provider, host, user, port, password, agent=False):
    old = connection(name)
    if protocol(old) != provider:
        raise ValueError("服務設定已改變，請重新開啟。")
    if old["type"] not in ("sftp", "ftp"):
        return
    changed = (host, user, port) != (old["host"], old["user"], old["port"])
    opts = ["host", host, "user", user, "port", port]
    if provider == "sftp" and agent:
        opts += ["key_use_agent", "true", "pass", ""]
    elif password:
        opts += ["pass", run("obscure", "-", data=password), "--no-obscure"]
        if provider == "sftp":
            opts += ["key_use_agent", "false"]
    elif changed:
        raise ValueError("變更主機、連接埠或帳戶時，請重新輸入密碼或使用 SSH Agent。")
    elif old.get("key_use_agent") == "true":
        raise ValueError("請輸入新密碼或使用 SSH Agent。")
    if changed:
        opts += ["ride_cache", secrets.token_hex(12)]
        if provider == "sftp":
            opts += ["host_key_algorithms", "", "known_hosts_file", str(known_file())]
    run("config", "update", name, *opts, "--no-output")


def known_file():
    known = Path.home() / ".ssh" / "known_hosts"
    if not known.exists():
        known = HOME / "known_hosts"
        known.touch(mode=0o600, exist_ok=True)
    return known


def drive_target(letter, used):
    if letter:
        if not re.fullmatch("[A-Z]:", letter):
            raise ValueError("無效磁碟代號")
        if letter[0] in used:
            raise ValueError(f"{letter} 已被佔用，請換一個代號或選擇自動。")
        return letter
    return next((c + ":" for c in "RSTUVWXYZQPONMLKJIHGFED" if c not in used), None)


class UnknownHost(RuntimeError):
    def __init__(self, name, c, key):
        self.name = name
        self.c = c
        self.key = key
        super().__init__(
            f"{c['host']}  ·  {c['port']}\n{key.get_name()}\n{key.fingerprint}"
        )

    def trust(self):
        c = self.c
        if connection(self.name) != c:
            raise ValueError("設定已變更，請重試。")
        host = c["host"].strip("[]")
        if not re.fullmatch(r"[\w.:%-]+", host):
            raise ValueError("主機地址無效")
        address = (
            f"[{host}]:{c['port']}"
            if int(c["port"]) != 22
            else f"[{host}]"
            if ":" in host
            else host
        )
        path = Path(c["known_hosts_file"])
        with path.open("a", encoding="utf8", newline="\n") as file:
            file.write(f"\n{address} {self.key.get_name()} {self.key.get_base64()}\n")
        algo = self.key.get_name()
        if algo == "ssh-rsa":
            algo = "rsa-sha2-512 rsa-sha2-256"
        run("config", "update", self.name, "host_key_algorithms", algo, "--no-output")


def host_identity(name, c):
    import paramiko

    try:
        with (
            socket.create_connection((c["host"], int(c["port"])), timeout=10) as sock,
            paramiko.Transport(sock) as transport,
        ):
            transport.start_client(timeout=10)
            return UnknownHost(name, c, transport.get_remote_server_key())
    except paramiko.SSHException as e:
        raise RuntimeError("無法讀取 SSH 主機金鑰，請檢查地址和連接埠。") from e


def check_directory(name, source):
    try:
        info = json.loads(
            run(
                "lsjson", source, "--stat", "--low-level-retries", "1", "--retries", "1"
            )
        )
    except RuntimeError as exc:
        reason = str(exc)
        if "knownhosts: key mismatch" in reason:
            raise RuntimeError(
                "伺服器金鑰與已信任記錄不符。已停止連線，請向管理員核對。"
            ) from exc
        if "knownhosts: key is unknown" in reason:
            c = connection(name)
            if c["type"] == "sftp":
                raise host_identity(name, c) from exc
        raise
    if not info["IsDir"]:
        raise ValueError("請選擇資料夾。")
