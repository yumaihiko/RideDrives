import re
import subprocess
import sys
import time

from PySide6.QtCore import (
    QLockFile,
    QSettings,
    QSignalBlocker,
    QThreadPool,
    QTimer,
    QUrl,
    Signal,
)
from PySide6.QtGui import QDesktopServices, QIcon, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

import diagnostics
import drivers
import engine
import login_item
from engine import HOME, ROOT, WIN, Mount, create, remotes

STYLE = """
QWidget {background:#f4f7fb;color:#112341;font-size:15px}
QLabel {background:transparent}
#title {font-size:27px;font-weight:700}
#side {background:#030532;border-radius:18px}
#side QLabel {color:white}
#side #mint {color:#38f3cc;font-weight:700}
QPushButton,QLineEdit,QComboBox {background:white;border:1px solid #d9e2ed;border-radius:9px;padding:10px}
QPushButton {font-weight:600}
QPushButton:hover {background:#e0edff}
#primary {background:#0d4660;color:white;padding:14px}
#primary:hover {background:#126b79}
QPushButton:disabled,QComboBox:disabled,QLineEdit:disabled {color:#8594a9;background:#e9eff6}
#status {background:#d8f7ef;color:#07574b;border-radius:10px;padding:14px}
"""


def button(text, fn, primary=False):
    b = QPushButton(text)
    b.clicked.connect(fn)
    if primary:
        b.setObjectName("primary")
    return b


def label(text, name=""):
    w = QLabel(text)
    w.setObjectName(name)
    w.setWordWrap(True)
    return w


def edit(hint):
    w = QLineEdit()
    w.setPlaceholderText(hint)
    return w


class Account(QDialog):
    def __init__(self, parent, existing=None):
        super().__init__(parent)
        self.existing = existing
        self.setWindowTitle("編輯連線" if existing else "新增連線")
        self.setMinimumWidth(440)
        f = QFormLayout(self)
        f.setContentsMargins(26, 26, 26, 26)
        self.kind = QComboBox()
        self.kind.addItems(
            [
                "Google Drive",
                "SFTP",
                "OneDrive",
                "Dropbox",
                "FTPS（顯式 TLS）",
                "FTPS（隱式 TLS）",
                "FTP（未加密）",
            ]
        )
        f.addRow("服務", self.kind)
        self.name = edit("例如 Studio 或 Work-01")
        f.addRow("顯示名稱" if existing else "連線名稱", self.name)
        self.host, self.port, self.user, self.password = map(
            edit, ["server.example.com", "22", "SSH 使用者", "留空使用 SSH Agent"]
        )
        self.password.setEchoMode(QLineEdit.Password)
        for title, w in zip(
            ["主機", "連接埠", "帳戶", "密碼"],
            [self.host, self.port, self.user, self.password],
        ):
            f.addRow(title, w)
        tip = label("")
        f.addRow(tip)

        def change(i):
            for j in range(2, 6):
                f.setRowVisible(j, i == 1 or i >= 4)
            self.password.clear()
            self.port.clear()
            self.port.setPlaceholderText("22" if i == 1 else "990" if i == 5 else "21")
            self.user.setPlaceholderText("SSH 使用者" if i == 1 else "FTP 使用者")
            self.password.setPlaceholderText(
                "留空使用 SSH Agent" if i == 1 else "FTP 密碼"
            )
            tip.setText(
                "首次掛載時請向管理員核對主機指紋。密碼以可還原格式保存在本機，建議使用 SSH Agent。"
                if i == 1
                else "FTP 會以明文傳送帳戶、密碼及檔案。建議使用 FTPS。"
                if i == 6
                else "FTPS 會驗證伺服器憑證。密碼以可還原格式儲存在本機。"
                if i >= 4
                else "繼續後請在瀏覽器登入並授權。授權資料只儲存在這部電腦。"
            )
            self.adjustSize()

        self.kind.currentIndexChanged.connect(change)
        change(0)
        if existing:
            c = engine.connection(existing)
            index = [
                "drive",
                "sftp",
                "onedrive",
                "dropbox",
                "explicit_tls",
                "tls",
                "ftp",
            ].index(engine.protocol(c))
            self.kind.setCurrentIndex(index)
            self.kind.setEnabled(False)
            self.name.setText(parent.box.currentText())
            self.host.setText(c.get("host", ""))
            self.port.setText(c.get("port", ""))
            self.user.setText(c.get("user", ""))
            self.password.setPlaceholderText("留空保留原密碼")
            self.agent = QCheckBox("使用 SSH Agent")
            if index == 1:
                f.addRow(self.agent)
                self.agent.toggled.connect(self.password.setDisabled)
                self.agent.setChecked(c.get("key_use_agent") == "true")
            if index in (0, 2, 3):
                tip.setText("重新授權請使用原帳戶。要使用其他帳戶，請新增連線。")
                f.addRow(
                    button(
                        "重新授權",
                        lambda: parent.authorize(existing, c["type"], True, self),
                    )
                )
            else:
                tip.setText(
                    "更換主機、連接埠或帳戶前，請確認檔案已上傳完成。變更後需要重新輸入密碼或使用 SSH Agent。"
                )
            self.folder = edit("留空使用預設目錄")
            self.folder.setText(parent.path.text())
            f.addRow("遠端資料夾", self.folder)
        f.addRow(button("儲存" if existing else "繼續", self.validate, True))

    def validate(self):
        name = self.name.text().strip()
        port = self.port.text() or self.port.placeholderText()
        if self.existing:
            if (
                not name
                or len(name) > 48
                or any(
                    name.casefold() == self.parent().box.itemText(i).casefold()
                    and self.parent().box.itemData(i) != self.existing
                    for i in range(self.parent().box.count())
                )
            ):
                return QMessageBox.warning(self, "名稱無效", "請輸入不重複的顯示名稱。")
            self.alias = name
            name = self.existing
        elif not re.fullmatch("[A-Za-z][A-Za-z0-9_-]{1,30}", name) or name.lower() in [
            s.lower()
            for s in self.parent().names
            + [self.parent().box.itemText(i) for i in range(self.parent().box.count())]
        ]:
            return QMessageBox.warning(
                self,
                "名稱無效",
                "請用 2 至 31 個英文字母、數字、- 或 _，以字母開頭且不可重複。",
            )
        if self.kind.currentIndex() in (1, 4, 5, 6) and not (
            self.host.text().strip()
            and self.user.text().strip()
            and re.fullmatch("[0-9]{1,5}", port)
            and 0 < int(port) < 65536
        ):
            return QMessageBox.warning(
                self, "資料不完整", "請填寫主機、帳戶和有效連接埠。"
            )
        if (
            not self.existing
            and self.kind.currentIndex() >= 4
            and not self.password.text()
        ):
            return QMessageBox.warning(self, "資料不完整", "請輸入 FTP 密碼。")
        if (
            self.kind.currentIndex() == 6
            and QMessageBox.warning(
                self,
                "未加密的 FTP",
                "密碼與資料將以明文傳送，仍要繼續嗎？",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            != QMessageBox.Yes
        ):
            return
        self.values = (
            name,
            ["drive", "sftp", "onedrive", "dropbox", "explicit_tls", "tls", "ftp"][
                self.kind.currentIndex()
            ],
            self.host.text().strip(),
            self.user.text().strip(),
            port,
            self.password.text(),
        )
        self.accept()


class Window(QWidget):
    done = Signal(object, object)

    def __init__(self):
        super().__init__()
        self.setWindowTitle("RideDrive")
        self.resize(825, 550)
        self.setWindowIcon(QIcon(str(ROOT / "RideDrive.ico")))
        self.settings = QSettings("RideDrive", "RideDrive")
        self.active = {}
        self.busy = False
        self.names = []
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        side = QFrame()
        side.setObjectName("side")
        side.setFixedWidth(268)
        left = QVBoxLayout(side)
        left.setContentsMargins(22, 28, 22, 28)
        left.addWidget(label("RideDrive", "title"))
        left.addWidget(label("騎上硬碟，隨處開發。", "mint"))
        left.addStretch()
        logo = QLabel()
        logo.setPixmap(self.windowIcon().pixmap(224, 224))
        left.addWidget(logo)
        left.addStretch()
        self.count = label("", "mint")
        left.addWidget(self.count)
        self.driver_status = label("")
        left.addWidget(self.driver_status)
        self.setup = button("安裝 " + drivers.NAME, self.setup_driver)
        left.addWidget(self.setup)
        left.addWidget(button("錯誤日誌", self.show_logs))
        self.driver_state()
        if (
            getattr(sys, "frozen", False)
            and "--self-test" not in sys.argv
            and not drivers.installed()
        ):
            QTimer.singleShot(600, self.setup_driver)
        layout.addWidget(side)
        right = QVBoxLayout()
        right.setContentsMargins(24, 18, 24, 18)
        right.setSpacing(12)
        layout.addLayout(right, 1)
        right.addWidget(label("我的磁碟", "title"))
        row = QHBoxLayout()
        self.box = QComboBox()
        self.box.setPlaceholderText("新增第一個雲端連線")
        self.plus = button("＋ 新增連線", self.add)
        row.addWidget(self.box, 1)
        self.edit_button = button("編輯連線", self.edit_account)
        self.test_button = button("測試連線", self.test_connection)
        row.addWidget(self.edit_button)
        row.addWidget(self.plus)
        right.addLayout(row)
        right.addWidget(label("遠端資料夾"))
        self.path = edit("留空掛載預設目錄，或輸入 projects/app")
        right.addWidget(self.path)
        self.letter = QComboBox()
        if WIN:
            self.letter.addItem("自動", "")
            for code in range(90, 64, -1):
                drive = chr(code) + ":"
                self.letter.addItem(drive, drive)
            row = QHBoxLayout()
            row.addWidget(label("磁碟代號"))
            row.addWidget(self.letter, 1)
            right.addLayout(row)
            self.letter.activated.connect(self.save_letter)
        self.mode = QComboBox()
        self.mode.addItems(
            ["開發加速  ·  目錄快取 10 分鐘", "多人協作  ·  目錄快取 15 秒"]
        )
        self.access = QComboBox()
        self.access.addItems(["讀寫", "唯讀"])
        row = QHBoxLayout()
        row.addWidget(self.mode, 1)
        row.addWidget(self.access)
        right.addLayout(row)
        right.addWidget(
            label("常用檔案會保留在本機。其他人修改後，可按「重新整理」更新目錄。")
        )
        row = QHBoxLayout()
        self.login = QCheckBox("登入時啟動 RideDrive")
        self.login.setChecked(login_item.enabled())
        self.login.clicked.connect(self.configure_login)
        self.auto = QCheckBox("啟動時自動掛載此連線")
        self.auto.clicked.connect(self.save_auto)
        row.addWidget(self.login)
        row.addWidget(self.auto)
        right.addLayout(row)
        right.addStretch()
        self.status = label("", "status")
        right.addWidget(self.status)
        self.mount = button("掛載磁碟", self.toggle, True)
        right.addWidget(self.mount)
        row = QHBoxLayout()
        self.open = button("開啟資料夾", self.browse)
        self.refresh = button("重新整理", self.forget)
        row.addWidget(self.test_button)
        row.addWidget(self.open)
        row.addWidget(self.refresh)
        right.addLayout(row)
        self.path.textEdited.connect(self.save_preferences)
        self.mode.activated.connect(self.save_preferences)
        self.access.activated.connect(self.save_preferences)
        self.box.currentIndexChanged.connect(self.select)
        self.done.connect(self.finish)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.setInterval(3000)
        self.reload(self.settings.value("last", ""))

    def configure_login(self, on):
        try:
            login_item.configure(on)
        except OSError as e:
            self.login.setChecked(login_item.enabled())
            QMessageBox.warning(self, "RideDrive", str(e))

    def save_auto(self, on):
        n = self.box.currentData()
        if n:
            self.settings.setValue(n + "/auto", int(on))

    def save_preferences(self):
        n = self.box.currentData()
        if n and n not in self.active:
            self.settings.setValue(n + "/path", self.path.text())
            self.settings.setValue(n + "/mode", self.mode.currentIndex())
            self.settings.setValue(n + "/access", self.access.currentIndex())

    def startup(self):
        self.tray = None
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray = QSystemTrayIcon(self.windowIcon(), self)
            self.tray.setToolTip("RideDrive")
            menu = QMenu(self)
            menu.addAction("開啟 RideDrive", self.restore_window)
            menu.addAction("隱藏視窗", self.hide)
            self.tray.setContextMenu(menu)
            self.tray.activated.connect(self.tray_clicked)
            self.tray.show()
        self.pending = [
            n for n in self.names if self.settings.value(n + "/auto", 0, type=int)
        ]
        if "--login" in sys.argv and self.tray and drivers.installed():
            self.hide()
        if self.pending and drivers.installed():
            QTimer.singleShot(0, self.next_mount)

    def tray_clicked(self, reason):
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self.restore_window()

    def restore_window(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def next_mount(self):
        if not self.pending:
            return
        if not self.busy and not QApplication.activeModalWidget():
            name = self.pending.pop(0)
            if name not in self.active and self.settings.value(
                name + "/auto", 0, type=int
            ):
                self.box.setCurrentIndex(self.box.findData(name))
                self.toggle()
        if self.pending:
            QTimer.singleShot(500, self.next_mount)

    def driver_state(self):
        ready = drivers.installed()
        self.driver_status.setText(drivers.NAME + (" 已安裝" if ready else " 尚未安裝"))
        self.setup.setVisible(not ready)

    def setup_driver(self):
        msg = (
            "將從官方下載並安裝 WinFsp。需要網絡及管理員批准。"
            if WIN
            else "將開啟內附的 macFUSE 安裝程式。完成後請關閉安裝程式，並按系統提示批准驅動。"
        )
        if (
            QMessageBox.question(self, "安裝磁碟驅動", msg + " 現在繼續？")
            == QMessageBox.Yes
        ):

            def complete(result):
                self.driver_state()
                self.status.setText(result)

            self.task(
                drivers.install, complete, "正在準備磁碟驅動，請完成系統安裝提示…"
            )

    def reload(self, name):
        self.names = remotes()
        guard = QSignalBlocker(self.box)
        self.box.clear()
        for n in self.names:
            self.box.addItem(self.settings.value(n + "/alias", n), n)
        if self.names:
            self.box.setCurrentIndex(
                self.names.index(name) if name in self.names else 0
            )
        guard.unblock()
        self.select()

    def save_letter(self):
        n = self.box.currentData()
        if n:
            self.settings.setValue(n + "/letter", self.letter.currentData())

    def edit_account(self):
        n = self.box.currentData()
        if not n or n in self.active:
            return
        try:
            dlg = Account(self, n)
        except (ValueError, OSError, KeyError) as exc:
            return QMessageBox.warning(self, "RideDrive", str(exc))
        if dlg.exec():
            values = dlg.values
            alias = dlg.alias
            folder = dlg.folder.text()
            agent = dlg.agent.isChecked()
            dlg.password.clear()
            del dlg.values

            def saved(_):
                self.settings.setValue(n + "/alias", alias)
                self.settings.setValue(n + "/path", folder)
                self.box.setItemText(self.box.currentIndex(), alias)
                self.path.setText(folder)
                self.status.setText("連線設定已儲存")

            self.task(lambda: engine.update(*values, agent=agent), saved, "儲存設定中…")
        dlg.deleteLater()

    def select(self):
        n = self.box.currentData() or ""
        self.auto.setEnabled(bool(n))
        self.auto.setChecked(
            bool(self.settings.value(n + "/auto", 0, type=int)) if n else False
        )
        if WIN:
            self.letter.setCurrentIndex(
                max(
                    0,
                    self.letter.findData(
                        self.settings.value(n + "/letter", "") if n else ""
                    ),
                )
            )
        self.path.setText(self.settings.value(n + "/path", "") if n else "")
        for key, w in [("mode", self.mode), ("access", self.access)]:
            w.setCurrentIndex(int(self.settings.value(n + "/" + key, 0)) if n else 0)
        self.status.setText(
            "尚未掛載" if n else "按「新增連線」選擇雲端服務、SFTP 或 FTP。"
        )
        self.update_controls()
        if n in self.active:
            self.poll()

    def update_controls(self):
        n = self.box.currentData() or ""
        mounted = n in self.active
        if not self.active:
            self.timer.stop()
        elif not self.timer.isActive():
            self.timer.start()
        self.count.setText(f"●   {len(self.active)} 個磁碟已掛載")
        for w in [self.path, self.mode, self.access, self.edit_button, self.letter]:
            w.setEnabled(bool(n) and not mounted)
        self.test_button.setEnabled(bool(n) and not mounted)
        self.mount.setEnabled(bool(n))
        self.mount.setText("卸載磁碟" if mounted else "掛載磁碟")
        self.open.setEnabled(mounted)
        self.refresh.setEnabled(mounted)

    def show_logs(self):
        from PySide6.QtWidgets import QPlainTextEdit

        dlg = QDialog(self)
        dlg.setWindowTitle("RideDrive · 錯誤日誌")
        dlg.resize(670, 370)
        layout = QVBoxLayout(dlg)
        layout.addWidget(
            label("最近的錯誤摘要。只需分享相關行，請勿分享帳戶設定或登入連結。")
        )
        box = QPlainTextEdit(diagnostics.read())
        box.setReadOnly(True)
        layout.addWidget(box)
        layout.addWidget(
            button(
                "複製日誌", lambda: QApplication.clipboard().setText(box.toPlainText())
            )
        )
        dlg.exec()
        dlg.deleteLater()

    def authorize(self, name, provider, reconnect=False, parent=None):
        from authorization import Login

        dialog = Login(parent or self, name, provider, reconnect)
        if dialog.exec():
            if reconnect:
                QMessageBox.information(parent, "RideDrive", "已完成重新授權。")
            else:
                self.reload(name)
                self.status.setText("授權完成，可測試連線。")
        dialog.deleteLater()

    def task(self, fn, success, msg="", retry=None, provider=None):
        if self.busy:
            if msg:
                QMessageBox.information(self, "RideDrive", "正在更新狀態，請稍後重試。")
            return
        self.busy = True
        self.operation_start = time.monotonic()
        self.operation_provider = provider
        self.operation_name = self.box.currentData()
        self.operation = next(
            (
                v
                for k, v in [
                    ("檢查連線", "test"),
                    ("掛載", "mount"),
                    ("上傳狀態", "disconnect"),
                    ("驅動", "driver"),
                    ("刷新", "refresh"),
                    ("金鑰", "verify"),
                    ("儲存", "settings"),
                    ("新增", "connect"),
                ]
                if k in msg
            ),
            "status",
        )
        self.callback = success
        self.retry = retry
        if msg:
            self.setEnabled(False)
            self.status.setText(msg)

        def worker():
            try:
                self.done.emit(fn(), None)
            except (
                ValueError,
                OSError,
                RuntimeError,
                subprocess.SubprocessError,
                KeyError,
            ) as e:
                self.done.emit(None, e)

        QThreadPool.globalInstance().start(worker)

    def finish(self, result, error):
        quiet = self.isEnabled()
        self.setEnabled(True)
        self.busy = False
        callback, self.callback = self.callback, None
        if error and not quiet and not self.isVisible():
            self.restore_window()
        retry = self.retry or self.toggle
        if isinstance(error, engine.UnknownHost):
            self.status.setText("尚未信任此伺服器")
            if (
                QMessageBox.question(
                    self,
                    "首次連線 · 核對 SSH 指紋",
                    str(error)
                    + "\n\n請向管理員核對 SHA256 指紋。確認相符後才按 Yes，將金鑰存入下列檔案並重試。\n"
                    + error.c["known_hosts_file"],
                    QMessageBox.Yes | QMessageBox.No,
                    QMessageBox.No,
                )
                == QMessageBox.Yes
            ):
                self.task(error.trust, lambda _: retry(), "正在儲存已核對的金鑰…")
            return
        if error:
            provider = self.operation_provider
            if not provider and self.operation_name:
                try:
                    provider = engine.connection(self.operation_name).get("type")
                except (OSError, ValueError):
                    pass
            diagnostics.record(self.operation, provider, error, self.operation_start)
            self.status.setText("請檢查連線及快取" if quiet else "操作失敗")
            if not quiet:
                detail = (
                    "操作逾時，請確認網絡及連線設定。"
                    if isinstance(error, subprocess.TimeoutExpired)
                    else str(error)[-650:]
                )
                if "invalid_grant" in detail.lower():
                    detail = "授權已失效，請到「編輯連線」重新授權。"
                QMessageBox.warning(
                    self, "RideDrive", detail + "\n\n可從左側「錯誤日誌」複製診斷摘要。"
                )
        else:
            callback(result)
        if not quiet and not self.busy:
            self.update_controls()

    def add(self):
        dlg = Account(self)
        if dlg.exec():
            args = dlg.values
            del dlg.values
            dlg.password.clear()
            if args[1] in ("drive", "onedrive", "dropbox"):
                dlg.deleteLater()
                self.authorize(args[0], args[1])
                return
            self.task(
                lambda: create(*args),
                lambda _: self.reload(args[0]),
                "正在新增連線…",
                provider=args[1],
            )
        dlg.deleteLater()

    def test_connection(self):
        n = self.box.currentData()
        source = n + ":" + self.path.text()
        self.task(
            lambda: engine.check_directory(n, source),
            lambda _: self.status.setText("連線成功，已確認遠端資料夾。"),
            "正在檢查連線與遠端資料夾…",
            retry=self.test_connection,
        )

    def toggle(self):
        n = self.box.currentData() or ""
        if n in self.active:
            if (
                QMessageBox.question(
                    self, "卸載", "請先儲存並關閉磁碟內的檔案。現在卸載？"
                )
                != QMessageBox.Yes
            ):
                return

            def stopped(_):
                self.active.pop(n)
                self.select()

            self.task(self.active[n].stop, stopped, "檢查上傳狀態…")
            return
        self.settings.setValue("last", n)
        for key, v in [
            ("path", self.path.text()),
            ("mode", self.mode.currentIndex()),
            ("access", self.access.currentIndex()),
        ]:
            self.settings.setValue(n + "/" + key, v)
        try:
            m = Mount(
                n,
                self.path.text(),
                self.mode.currentIndex() == 0,
                self.access.currentIndex() == 1,
                self.letter.currentData() if WIN else "",
            )
        except (ValueError, OSError) as e:
            diagnostics.record("mount", "app", e, time.monotonic())
            self.restore_window()
            return QMessageBox.warning(self, "RideDrive", str(e))

        def started(_):
            self.active[n] = m
            self.status.setText("已掛載  ·  " + m.target)

        self.task(m.start, started, "正在連接並掛載…")

    def poll(self):
        n = self.box.currentData() or ""
        if self.busy:
            return
        dead = [key for key, m in self.active.items() if m.proc.poll() is not None]
        if dead:
            diagnostics.record("status", "app", "連線中斷", time.monotonic())
            for key in dead:
                self.active.pop(key)
            self.update_controls()
            self.status.setText(
                "、".join(dead) + " 連線中斷，請重新掛載原路徑以恢復上傳。"
            )
            return
        if n not in self.active or self.isMinimized():
            return
        m = self.active[n]

        def show(val):
            if (self.box.currentData() or "") == n:
                self.status.setText(
                    f"{m.target}  ·  快取 {val[1]:.1f} MB  ·  待上傳 {val[0]}"
                )

        self.task(m.stats, show)

    def browse(self):
        path = self.active[(self.box.currentData() or "")].target
        QDesktopServices.openUrl(QUrl.fromLocalFile(path + ("/" if WIN else "")))

    def forget(self):
        m = self.active[(self.box.currentData() or "")]
        self.task(
            lambda: m.call("vfs/forget"),
            lambda _: self.status.setText("目錄已刷新，請重新開啟資料夾。"),
            "刷新中…",
        )

    def closeEvent(self, event):
        if self.active or self.busy:
            event.ignore()
            if self.active and getattr(self, "tray", None) and self.isVisible():
                self.hide()
                return
            self.restore_window()
            QMessageBox.information(
                self, "RideDrive", "請等待操作完成並逐一卸載磁碟，才可退出。"
            )


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    testing = "--self-test" in sys.argv
    lock = QLockFile(str(HOME / "app.lock"))
    if not lock.tryLock(0):
        if testing:
            sys.exit(2)
        QMessageBox.information(None, "RideDrive", "程式已在執行或無法鎖定設定資料夾。")
        sys.exit()
    app.setWindowIcon(QIcon(str(ROOT / "RideDrive.ico")))
    window = Window()
    window.show()
    if not testing:
        window.startup()
    if testing:
        import paramiko

        assert paramiko.Transport
        from engine import run

        app.processEvents()
        if not window.isVisible() or QPixmap(str(ROOT / "RideDrive.ico")).isNull():
            sys.exit(3)
        if QLockFile(str(HOME / "app.lock")).tryLock(0):
            sys.exit(4)
        run("version")
        QTimer.singleShot(0, window.close)
    code = app.exec()
    lock.unlock()
    sys.exit(code)
