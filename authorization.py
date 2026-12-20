"""Drive a loopback OAuth session from Qt, without logging browser links."""

import re
import time

from PySide6.QtCore import QProcess, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QPushButton, QVBoxLayout

import diagnostics
import engine

LINK = re.compile(rb"http://127\.0\.0\.1:53682/auth\?state=[A-Za-z0-9%_=.+~-]+(?=\s)")


class Login(QDialog):
    def __init__(self, parent, name, provider, reconnect=False):
        super().__init__(parent)
        self.name = name
        self.provider = provider
        self.setWindowTitle("RideDrive · 瀏覽器授權")
        self.setMinimumWidth(450)
        self.setLayout(QVBoxLayout())
        self.message = QLabel("準備登入…")
        self.message.setWordWrap(True)
        self.layout().addWidget(self.message)
        self.launch = QPushButton("重新開啟登入頁")
        self.copy = QPushButton("複製登入連結")
        self.cancel = QPushButton("取消")
        for b in (self.launch, self.copy, self.cancel):
            self.layout().addWidget(b)
        self.launch.setEnabled(False)
        self.copy.setEnabled(False)
        self.cancel.clicked.connect(self.reject)
        self.launch.clicked.connect(self.open_link)
        self.copy.clicked.connect(lambda: QApplication.clipboard().setText(self.url))
        self.proc = QProcess(self)
        self.proc.setProcessChannelMode(QProcess.MergedChannels)
        self.proc.readyReadStandardOutput.connect(self.output)
        self.proc.finished.connect(self.complete)
        self.proc.errorOccurred.connect(self.failed)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.timeout)
        self.url = ""
        self.buffer = b""
        self.ended = False
        self.start = time.monotonic()
        options = (
            ["update", name, "config_refresh_token", "true"]
            if reconnect
            else ["create", name, provider]
        )
        self.proc.start(
            engine.BASE[0],
            engine.BASE[1:]
            + [
                "config",
                *options,
                "config_auth_no_browser",
                "true",
                "config_is_local",
                "true",
                "--no-output",
            ],
        )
        self.timer.start(300000)

    def output(self):
        self.buffer = (self.buffer + bytes(self.proc.readAllStandardOutput()))[-8192:]
        match = LINK.search(self.buffer)
        if not self.ended and not self.url and match:
            self.url = match[0].decode("ascii")
            self.launch.setEnabled(True)
            self.copy.setEnabled(True)
            self.open_link()

    def open_link(self):
        ok = QDesktopServices.openUrl(QUrl(self.url))
        if not ok:
            diagnostics.record("browser", self.provider, "browser", self.start)
        self.message.setText(
            ("請在瀏覽器完成登入。" if ok else "無法開啟瀏覽器。")
            + "若未開啟，請複製連結至同一台電腦的瀏覽器。請勿分享連結。保持視窗開啟，並確認代理允許 127.0.0.1:53682。連結五分鐘內有效。"
        )

    def failed(self, error):
        if error == QProcess.FailedToStart:
            self.fail("無法啟動授權程式。")

    def timeout(self):
        self.fail("登入逾時。請確認瀏覽器可連接本機回呼地址，然後重新授權。")

    def complete(self, code, status):
        if self.ended:
            return
        self.output()
        if code == 0 and status == QProcess.NormalExit:
            self.ended = True
            self.timer.stop()
            self.accept()
            return
        raw = self.buffer.decode("utf8", "replace").lower()
        if any(
            s in raw
            for s in (
                "address already in use",
                "bind:",
                "failed to start auth webserver",
            )
        ):
            self.fail(
                "本機授權埠 53682 無法使用。請關閉其他登入視窗或正在授權的程式後重試。"
            )
        else:
            self.fail("授權失敗，請重試並查閱錯誤日誌。", raw)

    def fail(self, msg, reason=None):
        if self.ended:
            return
        diagnostics.record(
            "callback" if self.url else "login",
            self.provider,
            reason or msg,
            self.start,
        )
        self.stop()
        self.launch.setDisabled(True)
        self.copy.setDisabled(True)
        self.cancel.setText("關閉")
        self.message.setText(msg)

    def stop(self):
        self.ended = True
        self.timer.stop()
        if self.proc.state() != QProcess.NotRunning:
            self.proc.kill()
            self.proc.waitForFinished(2000)
        self.buffer = b""

    def reject(self):
        self.stop()
        super().reject()
