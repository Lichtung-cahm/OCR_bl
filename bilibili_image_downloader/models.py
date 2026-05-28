from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class VideoQuality(str, Enum):
    BEST = "best"
    P1080 = "1080p"
    P720 = "720p"
    P480 = "480p"
    AUDIO = "audio"

    @property
    def label(self) -> str:
        return {
            VideoQuality.BEST: "最佳可用",
            VideoQuality.P1080: "1080P",
            VideoQuality.P720: "720P",
            VideoQuality.P480: "480P",
            VideoQuality.AUDIO: "仅音频",
        }[self]

    @property
    def max_height(self) -> int | None:
        return {
            VideoQuality.BEST: None,
            VideoQuality.P1080: 1080,
            VideoQuality.P720: 720,
            VideoQuality.P480: 480,
            VideoQuality.AUDIO: None,
        }[self]


QUALITY_LABELS = {
    quality.label: quality for quality in VideoQuality
}


@dataclass(frozen=True)
class SearchCandidate:
    title: str
    bvid: str
    url: str
    author: str = ""
    description: str = ""
    duration: str = ""
    play_count: str = ""
    cover_url: str = ""
    score: float = 0.0
    reason: str = ""


@dataclass(frozen=True)
class DownloadTask:
    image_path: str
    quality: VideoQuality
    candidate: SearchCandidate
    output_dir: str
