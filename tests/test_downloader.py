from pathlib import Path

from bilibili_image_downloader.downloader import _quality_args, _safe_filename, _unique_output_template
from bilibili_image_downloader.models import DownloadTask, SearchCandidate, VideoQuality


def test_quality_args_limit_height():
    args = _quality_args(VideoQuality.P720)
    assert "height<=720" in " ".join(args)
    assert "--merge-output-format" in args


def test_audio_quality_extracts_mp3():
    args = _quality_args(VideoQuality.AUDIO)
    assert "-x" in args
    assert "mp3" in args


def test_safe_filename_removes_windows_reserved_chars():
    assert _safe_filename('a<b>c:"d"/e\\f|g?*.mp4') == "a b c d e f g .mp4"


def test_unique_output_template_adds_suffix(tmp_path: Path):
    candidate = SearchCandidate(
        title="测试视频",
        bvid="BV123",
        url="https://www.bilibili.com/video/BV123",
    )
    task = DownloadTask(
        image_path="image.png",
        quality=VideoQuality.BEST,
        candidate=candidate,
        output_dir=str(tmp_path),
    )
    (tmp_path / "测试视频 - BV123.mp4").write_text("", encoding="utf-8")

    assert str(_unique_output_template(task, tmp_path)).endswith("测试视频 - BV123 (1).%(ext)s")
