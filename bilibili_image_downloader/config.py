from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

from .models import VideoQuality


APP_DIR_NAME = "BilibiliImageDownloader"


def app_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1]


def data_dir() -> Path:
    portable = app_root() / "data"
    portable.mkdir(parents=True, exist_ok=True)
    return portable


def bin_dir() -> Path:
    directory = app_root() / "bin"
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def default_download_dir() -> Path:
    downloads = Path(os.environ.get("USERPROFILE", str(Path.home()))) / "Downloads"
    target = downloads / APP_DIR_NAME
    target.mkdir(parents=True, exist_ok=True)
    return target


@dataclass
class AppConfig:
    download_dir: str
    default_quality: str = VideoQuality.BEST.value

    @classmethod
    def load(cls) -> "AppConfig":
        path = config_path()
        if not path.exists():
            return cls(download_dir=str(default_download_dir()))

        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return cls(download_dir=str(default_download_dir()))

        download_dir = raw.get("download_dir") or str(default_download_dir())
        default_quality = raw.get("default_quality") or VideoQuality.BEST.value
        if default_quality not in {item.value for item in VideoQuality}:
            default_quality = VideoQuality.BEST.value
        return cls(download_dir=download_dir, default_quality=default_quality)

    def save(self) -> None:
        path = config_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(asdict(self), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )


def config_path() -> Path:
    return data_dir() / "config.json"


def cookie_path() -> Path:
    return data_dir() / "cookies.dpapi"


def log_path() -> Path:
    return data_dir() / "tasks.log"
