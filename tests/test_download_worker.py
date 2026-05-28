from bilibili_image_downloader.app import DownloadWorker
from bilibili_image_downloader.downloader import DownloadError
from bilibili_image_downloader.models import DownloadTask, SearchCandidate, VideoQuality


def _task(bvid: str) -> DownloadTask:
    return DownloadTask(
        image_path="image.png",
        quality=VideoQuality.BEST,
        candidate=SearchCandidate(
            title=f"视频 {bvid}",
            bvid=bvid,
            url=f"https://www.bilibili.com/video/{bvid}",
        ),
        output_dir=".",
    )


def test_download_worker_continues_after_single_task_failure(monkeypatch):
    calls = []

    class FakeDownloader:
        def __init__(self, _cookie_store):
            pass

        def download(self, task, on_progress=None, on_line=None):
            calls.append(task.candidate.bvid)
            if task.candidate.bvid == "BV2":
                raise DownloadError("权限不足")

    monkeypatch.setattr("bilibili_image_downloader.app.YtDlpDownloader", FakeDownloader)
    worker = DownloadWorker([_task("BV1"), _task("BV2"), _task("BV3")], cookie_store=object())
    messages = []
    finished = []

    worker.log.connect(messages.append)
    worker.completedWithFailures.connect(messages.append)
    worker.finished.connect(lambda: finished.append(True))

    worker.run()

    assert calls == ["BV1", "BV2", "BV3"]
    assert not finished
    assert any("已跳过" in message for message in messages)
    assert any("有 1 个失败" in message for message in messages)
