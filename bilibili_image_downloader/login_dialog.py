from __future__ import annotations

import time
from io import BytesIO

import qrcode
import requests
from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from .cookie_store import CookieRecord, EncryptedCookieStore


GENERATE_URL = "https://passport.bilibili.com/x/passport-login/web/qrcode/generate"
POLL_URL = "https://passport.bilibili.com/x/passport-login/web/qrcode/poll"


class LoginDialog(QDialog):
    def __init__(self, cookie_store: EncryptedCookieStore, parent=None) -> None:
        super().__init__(parent)
        self.cookie_store = cookie_store
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/124.0 Safari/537.36"
                ),
                "Referer": "https://www.bilibili.com/",
                "Accept": "application/json, text/plain, */*",
            }
        )
        self.qrcode_key = ""

        self.setWindowTitle("扫码登录 Bilibili")
        self.resize(460, 560)

        layout = QVBoxLayout(self)
        self.status = QLabel("请使用 Bilibili 手机客户端扫描二维码登录。")
        self.status.setAlignment(Qt.AlignCenter)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        self.qr_label = QLabel()
        self.qr_label.setAlignment(Qt.AlignCenter)
        self.qr_label.setMinimumSize(320, 320)
        layout.addWidget(self.qr_label, 1)

        controls = QHBoxLayout()
        self.refresh_button = QPushButton("刷新二维码")
        self.refresh_button.clicked.connect(self._generate_qrcode)
        controls.addWidget(self.refresh_button)

        controls.addStretch(1)
        self.cancel_button = QPushButton("取消")
        self.cancel_button.clicked.connect(self.reject)
        controls.addWidget(self.cancel_button)
        layout.addLayout(controls)

        self.poll_timer = QTimer(self)
        self.poll_timer.setInterval(2000)
        self.poll_timer.timeout.connect(self._poll)

        self._generate_qrcode()

    def _generate_qrcode(self) -> None:
        self.poll_timer.stop()
        self.status.setText("正在生成登录二维码...")
        self.qr_label.clear()
        try:
            response = self.session.get(
                GENERATE_URL,
                params={"source": "main-fe-header"},
                timeout=20,
            )
            response.raise_for_status()
            data = response.json()
            if data.get("code") != 0:
                raise RuntimeError(data.get("message") or "生成二维码失败")
            payload = data["data"]
            self.qrcode_key = payload["qrcode_key"]
            self._show_qr(payload["url"])
            self.status.setText("请使用 Bilibili 手机客户端扫码，并在手机上确认登录。")
            self.poll_timer.start()
        except Exception as exc:  # noqa: BLE001 - display clear GUI error.
            self.status.setText(f"生成二维码失败：{exc}")

    def _show_qr(self, url: str) -> None:
        image = qrcode.make(url).resize((300, 300))
        buffer = BytesIO()
        image.save(buffer, format="PNG")
        pixmap = QPixmap()
        pixmap.loadFromData(buffer.getvalue(), "PNG")
        self.qr_label.setPixmap(pixmap)

    def _poll(self) -> None:
        if not self.qrcode_key:
            return
        try:
            response = self.session.get(
                POLL_URL,
                params={"qrcode_key": self.qrcode_key, "source": "main-fe-header"},
                timeout=20,
            )
            response.raise_for_status()
            data = response.json()
            if data.get("code") != 0:
                self.status.setText(data.get("message") or "扫码状态检查失败")
                return

            state = data.get("data", {})
            state_code = state.get("code")
            message = state.get("message", "")
            if state_code == 0:
                self.poll_timer.stop()
                self._save_cookies()
                self.accept()
            elif state_code == 86038:
                self.poll_timer.stop()
                self.status.setText("二维码已过期，请刷新二维码。")
            elif state_code == 86090:
                self.status.setText("已扫码，请在手机上确认登录。")
            elif state_code == 86101:
                self.status.setText("等待扫码...")
            else:
                self.status.setText(message or f"扫码状态：{state_code}")
        except Exception as exc:  # noqa: BLE001 - keep polling recoverable.
            self.status.setText(f"扫码状态检查失败：{exc}")

    def _save_cookies(self) -> None:
        now = int(time.time())
        cookies = []
        for cookie in self.session.cookies:
            expires = int(cookie.expires or 0)
            if expires and expires <= now:
                continue
            cookies.append(
                CookieRecord(
                    name=cookie.name,
                    value=cookie.value,
                    domain=cookie.domain or ".bilibili.com",
                    path=cookie.path or "/",
                    expires=expires,
                    secure=bool(cookie.secure),
                    http_only=bool(cookie.has_nonstandard_attr("HttpOnly")),
                )
            )

        names = {cookie.name for cookie in cookies}
        if not {"SESSDATA", "DedeUserID"}.issubset(names):
            raise RuntimeError("扫码成功，但没有拿到完整登录 Cookie。请刷新二维码重试。")
        self.cookie_store.save(cookies)

    def reject(self) -> None:
        self.poll_timer.stop()
        super().reject()
