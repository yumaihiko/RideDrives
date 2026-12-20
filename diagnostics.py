"""Only record allow-listed categories. Never persist backend messages or command lines."""

import re
import subprocess
import sys
import time

from engine import HOME

FILE = HOME / "diagnostics.log"


def classify(error):
    if isinstance(error, subprocess.TimeoutExpired):
        return "TIMEOUT"
    msg = str(error).lower()
    for match, reason in [
        ("本機授權埠 53682", "OAUTH_PORT_BUSY"),
        ("browser", "BROWSER_OPEN_FAILED"),
        ("invalid_client", "OAUTH_CLIENT"),
        ("redirect_uri_mismatch", "OAUTH_REDIRECT"),
        ("invalid state", "OAUTH_STATE"),
        ("failed to fetch token", "OAUTH_TOKEN"),
        ("no such host", "DNS_FAILED"),
        ("connection refused", "REFUSED"),
        ("certificate", "CERTIFICATE"),
        ("invalid_grant", "OAUTH_EXPIRED"),
        ("access_denied", "OAUTH_DENIED"),
        ("指紋", "SSH_HOST_KEY"),
        ("金鑰與", "SSH_HOST_KEY_CHANGED"),
        ("knownhosts", "SSH_HOST_KEY"),
        ("登入失敗", "AUTH_FAILED"),
        ("authentication", "AUTH_FAILED"),
        ("無法連接", "HOST_UNREACHABLE"),
        ("目錄逾時", "DIRECTORY_TIMEOUT"),
        ("ssh 回應", "SSH_BANNER_TIMEOUT"),
        ("連接埠", "PORT_OR_PROTOCOL"),
        ("遠端資料夾", "DIRECTORY_ACCESS"),
        ("已被佔用", "DRIVE_IN_USE"),
        ("逾時", "TIMEOUT"),
        ("timeout", "TIMEOUT"),
        ("拒絕", "DENIED"),
        ("permission denied", "DENIED"),
        ("winfsp", "MOUNT_DRIVER"),
        ("中斷", "MOUNT_EXIT"),
        ("上傳", "UPLOAD_PENDING"),
        ("快取", "CACHE_ERROR"),
    ]:
        if match in msg:
            return reason
    code = re.search(r"\b(400|401|403|404|408|429|5\d\d)\b", msg)
    return "HTTP_" + code[1] if code else "BACKEND_ERROR"


def record(stage, provider, error, start):
    if provider not in (
        "drive",
        "sftp",
        "ftp",
        "onedrive",
        "dropbox",
        "tls",
        "explicit_tls",
    ):
        provider = "app"
    if stage not in (
        "login",
        "connect",
        "test",
        "mount",
        "disconnect",
        "status",
        "settings",
        "driver",
        "refresh",
        "verify",
        "browser",
        "callback",
    ):
        stage = "app"
    reason = classify(error)
    try:
        if FILE.exists() and FILE.stat().st_size > 65536:
            FILE.replace(FILE.with_suffix(".old"))
        with FILE.open("a", encoding="utf8") as f:
            f.write(
                f"{time.strftime('%Y-%m-%d %H:%M:%S')} {sys.platform} {provider} {stage} {reason} {int((time.monotonic() - start) * 1000)}ms\n"
            )
    except OSError:
        pass


def read():
    try:
        return FILE.read_text(encoding="utf8")[-12000:]
    except OSError:
        return "未有錯誤紀錄"
