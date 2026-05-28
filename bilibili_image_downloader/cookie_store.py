from __future__ import annotations

import base64
import json
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Iterable

from .config import cookie_path


IMPORTANT_COOKIE_NAMES = {
    "SESSDATA",
    "bili_jct",
    "DedeUserID",
    "DedeUserID__ckMd5",
    "sid",
}


@dataclass
class CookieRecord:
    name: str
    value: str
    domain: str
    path: str = "/"
    expires: int = 0
    secure: bool = True
    http_only: bool = False

    @property
    def is_expired(self) -> bool:
        return self.expires > 0 and self.expires <= int(time.time())


class CookieStoreError(RuntimeError):
    pass


class EncryptedCookieStore:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or cookie_path()

    def exists(self) -> bool:
        return self.path.exists()

    def clear(self) -> None:
        self.path.unlink(missing_ok=True)

    def save(self, cookies: Iterable[CookieRecord]) -> None:
        valid = [cookie for cookie in cookies if cookie.name and cookie.value]
        payload = json.dumps([asdict(cookie) for cookie in valid], ensure_ascii=False).encode("utf-8")
        encrypted = _protect(payload)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(base64.b64encode(encrypted).decode("ascii"), encoding="ascii")

    def load(self) -> list[CookieRecord]:
        if not self.path.exists():
            return []
        try:
            encrypted = base64.b64decode(self.path.read_text(encoding="ascii"))
            payload = _unprotect(encrypted)
            raw = json.loads(payload.decode("utf-8"))
        except Exception as exc:  # noqa: BLE001 - surface a clear login action.
            raise CookieStoreError("无法解密已保存的登录状态，请重新登录。") from exc

        cookies = [CookieRecord(**item) for item in raw]
        return [cookie for cookie in cookies if not cookie.is_expired]

    def is_logged_in(self) -> bool:
        try:
            cookies = self.load()
        except CookieStoreError:
            return False
        names = {cookie.name for cookie in cookies if not cookie.is_expired}
        return {"SESSDATA", "DedeUserID"}.issubset(names)

    def write_netscape_tempfile(self) -> str:
        cookies = self.load()
        if not cookies:
            raise CookieStoreError("没有可用的登录 Cookie。")

        handle = NamedTemporaryFile("w", encoding="utf-8", delete=False, suffix=".cookies.txt")
        with handle:
            handle.write("# Netscape HTTP Cookie File\n")
            for cookie in cookies:
                include_subdomains = "TRUE" if cookie.domain.startswith(".") else "FALSE"
                secure = "TRUE" if cookie.secure else "FALSE"
                expires = str(cookie.expires or 0)
                handle.write(
                    "\t".join(
                        [
                            cookie.domain or ".bilibili.com",
                            include_subdomains,
                            cookie.path or "/",
                            secure,
                            expires,
                            cookie.name,
                            cookie.value,
                        ]
                    )
                    + "\n"
                )
        return handle.name

    def as_cookie_header(self) -> str:
        cookies = self.load()
        return "; ".join(f"{cookie.name}={cookie.value}" for cookie in cookies if not cookie.is_expired)


def _protect(payload: bytes) -> bytes:
    try:
        import win32crypt
    except ImportError as exc:
        raise CookieStoreError("缺少 pywin32，无法使用 Windows 用户级加密保存 Cookie。") from exc
    return win32crypt.CryptProtectData(payload, "BilibiliImageDownloader", None, None, None, 0)


def _unprotect(payload: bytes) -> bytes:
    try:
        import win32crypt
    except ImportError as exc:
        raise CookieStoreError("缺少 pywin32，无法解密 Cookie。") from exc
    _, data = win32crypt.CryptUnprotectData(payload, None, None, None, 0)
    return data
