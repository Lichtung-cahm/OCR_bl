from __future__ import annotations

import os
import re
import shutil
import subprocess
import threading
from pathlib import Path
from typing import Callable

from .config import bin_dir
from .cookie_store import EncryptedCookieStore
from .models import DownloadTask, VideoQuality


ProgressCallback = Callable[[int, str], None]
LineCallback = Callable[[str], None]


class DownloadError(RuntimeError):
    pass


class DownloadPaused(DownloadError):
    pass


class DownloadTerminated(DownloadError):
    pass


class YtDlpDownloader:
    def __init__(self, cookie_store: EncryptedCookieStore | None = None) -> None:
        self.cookie_store = cookie_store or EncryptedCookieStore()
        self._process: subprocess.Popen[str] | None = None
        self._lock = threading.Lock()
        self._pause_requested = False
        self._terminate_requested = False

    def pause(self) -> None:
        self._pause_requested = True
        self._stop_process()

    def terminate(self) -> None:
        self._terminate_requested = True
        self._stop_process()

    def download(
        self,
        task: DownloadTask,
        on_progress: ProgressCallback | None = None,
        on_line: LineCallback | None = None,
    ) -> None:
        yt_dlp = _resolve_binary("yt-dlp.exe", "yt-dlp")
        if not yt_dlp:
            raise DownloadError("找不到 yt-dlp.exe。请放入 bin 目录，或把 yt-dlp 加入 PATH。")

        ffmpeg = _resolve_binary("ffmpeg.exe", "ffmpeg")
        if not ffmpeg:
            raise DownloadError("找不到 ffmpeg.exe。请放入 bin 目录，音视频合并需要它。")

        output_dir = Path(task.output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        cookie_file = self.cookie_store.write_netscape_tempfile()
        output_template = str(_unique_output_template(task, output_dir))

        command = [
            yt_dlp,
            "--newline",
            "--no-playlist",
            "--cookies",
            cookie_file,
            "--ffmpeg-location",
            str(Path(ffmpeg).resolve().parent),
            "--continue",
            "-o",
            output_template,
        ]

        command.extend(_quality_args(task.quality))
        command.append(task.candidate.url)

        try:
            process = subprocess.Popen(
                command,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
            with self._lock:
                self._process = process
            assert process.stdout is not None
            for line in process.stdout:
                line = line.rstrip()
                if on_line and line:
                    on_line(line)
                percent = _parse_percent(line)
                if percent is not None and on_progress:
                    on_progress(percent, line)

            return_code = process.wait()
            if self._pause_requested:
                raise DownloadPaused("下载已暂停。再次点击“开始下载”会从未完成文件续传。")
            if self._terminate_requested:
                raise DownloadTerminated("下载已终止。")
            if return_code != 0:
                raise DownloadError(f"yt-dlp 下载失败，退出码 {return_code}。")
            if on_progress:
                on_progress(100, "下载完成")
        finally:
            with self._lock:
                self._process = None
            try:
                Path(cookie_file).unlink(missing_ok=True)
            except OSError:
                pass

    def _stop_process(self) -> None:
        with self._lock:
            process = self._process
        if process and process.poll() is None:
            process.terminate()


def _quality_args(quality: VideoQuality) -> list[str]:
    if quality == VideoQuality.AUDIO:
        return ["-f", "bestaudio/best", "-x", "--audio-format", "mp3"]
    if quality == VideoQuality.BEST:
        return ["-f", "bestvideo*+bestaudio/best", "--merge-output-format", "mp4"]
    height = quality.max_height
    return [
        "-f",
        f"bestvideo*[height<={height}]+bestaudio/best[height<={height}]/best",
        "--merge-output-format",
        "mp4",
    ]


def _unique_output_template(task: DownloadTask, output_dir: Path) -> Path:
    extension = "mp3" if task.quality == VideoQuality.AUDIO else "mp4"
    base = _safe_filename(f"{task.candidate.title} - {task.candidate.bvid}".strip(" -"))
    if not base:
        base = task.candidate.bvid or "bilibili-video"

    candidate = output_dir / f"{base}.%(ext)s"
    concrete = output_dir / f"{base}.{extension}"
    if not concrete.exists():
        return candidate

    for index in range(1, 1000):
        numbered = output_dir / f"{base} ({index}).{extension}"
        if not numbered.exists():
            return output_dir / f"{base} ({index}).%(ext)s"
    raise DownloadError("无法生成不冲突的输出文件名。")


def _safe_filename(value: str) -> str:
    value = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", value)
    value = re.sub(r"\s+", " ", value).strip()
    reserved = {"CON", "PRN", "AUX", "NUL", "COM1", "COM2", "COM3", "COM4", "LPT1", "LPT2", "LPT3"}
    if value.upper() in reserved:
        value = f"_{value}"
    return value[:180].rstrip(" .")


def _resolve_binary(portable_name: str, path_name: str) -> str | None:
    portable = bin_dir() / portable_name
    if portable.exists():
        return str(portable)
    return shutil.which(path_name)


def _parse_percent(line: str) -> int | None:
    match = re.search(r"(\d+(?:\.\d+)?)%", line)
    if not match:
        return None
    try:
        return max(0, min(100, int(float(match.group(1)))))
    except ValueError:
        return None
