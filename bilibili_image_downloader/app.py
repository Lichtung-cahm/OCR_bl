from __future__ import annotations

import traceback
from pathlib import Path

import requests
from PySide6.QtCore import QObject, QThread, Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QComboBox,
    QProgressBar,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from .config import AppConfig, bin_dir, log_path
from .cookie_store import CookieStoreError, EncryptedCookieStore
from .candidate_io import CandidateCsvRow, export_candidate_rows_csv, load_confirmed_candidates
from .downloader import DownloadError, DownloadPaused, DownloadTerminated, YtDlpDownloader
from .login_dialog import LoginDialog
from .models import DownloadTask, QUALITY_LABELS, SearchCandidate, VideoQuality
from .ocr import OcrError, extract_video_search_items
from .ranker import rank_candidates
from .search import BilibiliSearchClient, SearchError


IMAGE_FILTER = "Images (*.png *.jpg *.jpeg *.webp *.bmp)"


class DropImageFrame(QFrame):
    imageDropped = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.setAcceptDrops(True)
        self.setMinimumHeight(260)
        self.setFrameShape(QFrame.StyledPanel)
        self.setStyleSheet("QFrame { border: 1px dashed #8a8f98; border-radius: 8px; }")
        layout = QVBoxLayout(self)
        self.preview = QLabel("拖入图片，或点击“选择图片”")
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setWordWrap(True)
        layout.addWidget(self.preview, 1)

    def set_image(self, path: str) -> None:
        pixmap = QPixmap(path)
        if pixmap.isNull():
            self.preview.setText(Path(path).name)
            return
        self.preview.setPixmap(
            pixmap.scaled(520, 260, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        )

    def dragEnterEvent(self, event) -> None:  # noqa: N802 - Qt override.
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:  # noqa: N802 - Qt override.
        for url in event.mimeData().urls():
            path = url.toLocalFile()
            if path and Path(path).suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".bmp"}:
                self.imageDropped.emit(path)
                return


class RecognitionWorker(QObject):
    log = Signal(str)
    progress = Signal(int, str)
    ocrText = Signal(str)
    candidateFound = Signal(object)
    exportWritten = Signal(str)
    finished = Signal()
    failed = Signal(str)

    def __init__(self, image_path: str, download_dir: str, cookie_store: EncryptedCookieStore) -> None:
        super().__init__()
        self.image_path = image_path
        self.download_dir = download_dir
        self.cookie_store = cookie_store

    def run(self) -> None:
        try:
            self.progress.emit(3, "开始 OCR")
            text, items = extract_video_search_items(self.image_path)
            self.ocrText.emit(text)
            self.log.emit(f"OCR：{text}")

            if not items:
                raise OcrError("没有足够的 OCR 关键词用于搜索。")
            self.log.emit(f"识别到 {len(items)} 个视频文本，开始逐个搜索第一候选。")
            self.progress.emit(18, "搜索 Bilibili")

            search_client = BilibiliSearchClient(self.cookie_store.as_cookie_header())
            rows: list[CandidateCsvRow] = []
            first_candidate: SearchCandidate | None = None
            for index, item in enumerate(items, start=1):
                self.progress.emit(18 + int(index / max(len(items), 1) * 70), f"搜索 {index}/{len(items)}：{item.title}")
                try:
                    candidates = search_client.search_many(item.queries, max_results=6)
                    ranked = rank_candidates(" ".join([item.title, item.author]), candidates)
                    candidate = ranked[0] if ranked else None
                except SearchError as exc:
                    self.log.emit(f"搜索失败：{item.title}，{exc}")
                    candidate = None

                if candidate and first_candidate is None:
                    first_candidate = candidate
                    self.candidateFound.emit(candidate)
                rows.append(
                    CandidateCsvRow(
                        source_title=item.title,
                        source_author=item.author,
                        source_query=item.queries[0] if item.queries else item.title,
                        candidate=candidate,
                        status="matched" if candidate else "not_found",
                    )
                )

            if not rows:
                raise SearchError("没有生成任何 CSV 行。")
            if first_candidate:
                self.log.emit(f"第一条匹配：{first_candidate.title} ({first_candidate.bvid})")

            export_path = export_candidate_rows_csv(
                image_path=self.image_path,
                ocr_text=text,
                rows=rows,
                output_dir=self.download_dir,
            )
            self.exportWritten.emit(str(export_path))
            self.progress.emit(100, "识别完成，已导出 CSV，等待用户确认下载。")
            self.finished.emit()
        except (OcrError, SearchError, DownloadError, CookieStoreError) as exc:
            self.failed.emit(str(exc))
        except Exception as exc:  # noqa: BLE001 - keep GUI alive and log details.
            self.failed.emit(f"{exc}\n{traceback.format_exc()}")


class DownloadWorker(QObject):
    log = Signal(str)
    progress = Signal(int, str)
    finished = Signal()
    paused = Signal(str)
    terminated = Signal(str)
    failed = Signal(str)
    completedWithFailures = Signal(str)

    def __init__(self, tasks: list[DownloadTask], cookie_store: EncryptedCookieStore) -> None:
        super().__init__()
        self.tasks = tasks
        self.cookie_store = cookie_store
        self.downloader: YtDlpDownloader | None = None

    def run(self) -> None:
        failures: list[str] = []
        try:
            total = len(self.tasks)
            for index, task in enumerate(self.tasks, start=1):
                self.log.emit(f"开始下载 {index}/{total}：{task.candidate.title}")
                self.downloader = YtDlpDownloader(self.cookie_store)
                try:
                    self.downloader.download(
                        task,
                        on_progress=lambda percent, line, index=index, total=total: self._task_progress(index, total, percent, line),
                        on_line=self.log.emit,
                    )
                except (DownloadPaused, DownloadTerminated):
                    raise
                except (DownloadError, CookieStoreError) as exc:
                    message = f"{index}/{total} 下载失败，已跳过：{task.candidate.title} ({task.candidate.bvid}) - {exc}"
                    failures.append(message)
                    self.log.emit(message)
                    continue
            if failures:
                self.completedWithFailures.emit(f"下载完成，但有 {len(failures)} 个失败；其余任务已继续下载。")
            else:
                self.finished.emit()
        except DownloadPaused as exc:
            self.paused.emit(str(exc))
        except DownloadTerminated as exc:
            self.terminated.emit(str(exc))
        except (DownloadError, CookieStoreError) as exc:
            self.failed.emit(str(exc))
        except Exception as exc:  # noqa: BLE001 - keep GUI alive and log details.
            self.failed.emit(f"{exc}\n{traceback.format_exc()}")

    def pause(self) -> None:
        if self.downloader:
            self.downloader.pause()

    def terminate(self) -> None:
        if self.downloader:
            self.downloader.terminate()

    def _task_progress(self, index: int, total: int, percent: int, line: str) -> None:
        overall = int(((index - 1) + (percent / 100)) / max(total, 1) * 100)
        self.progress.emit(overall, f"{index}/{total} {line}")


class UpdateYtDlpWorker(QObject):
    log = Signal(str)
    finished = Signal()
    failed = Signal(str)

    def run(self) -> None:
        url = "https://github.com/yt-dlp/yt-dlp-nightly-builds/releases/latest/download/yt-dlp.exe"
        target = bin_dir() / "yt-dlp.exe"
        temp = target.with_suffix(".exe.part")
        try:
            self.log.emit("开始下载 yt-dlp nightly...")
            with requests.get(url, stream=True, timeout=60) as response:
                response.raise_for_status()
                with temp.open("wb") as handle:
                    for chunk in response.iter_content(chunk_size=1024 * 512):
                        if chunk:
                            handle.write(chunk)
            temp.replace(target)
            self.log.emit(f"yt-dlp 已更新：{target}")
            self.finished.emit()
        except Exception as exc:  # noqa: BLE001 - report update failure in GUI.
            temp.unlink(missing_ok=True)
            self.failed.emit(str(exc))


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Bilibili 图片识别下载器")
        self.config = AppConfig.load()
        self.cookie_store = EncryptedCookieStore()
        self.current_image: str | None = None
        self.current_csv: str | None = None
        self.current_candidate: SearchCandidate | None = None
        self.confirmed_candidates: list[SearchCandidate] = []
        self.current_task: DownloadTask | None = None
        self.worker_thread: QThread | None = None
        self.worker: RecognitionWorker | None = None
        self.download_thread: QThread | None = None
        self.download_worker: DownloadWorker | None = None
        self.update_thread: QThread | None = None
        self.update_worker: UpdateYtDlpWorker | None = None

        self._build_ui()
        self._refresh_cookie_status()

    def _build_ui(self) -> None:
        root = QWidget()
        self.setCentralWidget(root)
        layout = QGridLayout(root)
        layout.setColumnStretch(0, 2)
        layout.setColumnStretch(1, 3)

        self.drop_frame = DropImageFrame()
        self.drop_frame.imageDropped.connect(self._set_image)
        layout.addWidget(self.drop_frame, 0, 0, 1, 1)

        controls = QGroupBox("任务")
        controls_layout = QVBoxLayout(controls)

        self.select_button = QPushButton("选择图片")
        self.select_button.clicked.connect(self._select_image)
        controls_layout.addWidget(self.select_button)

        self.quality_combo = QComboBox()
        for quality in VideoQuality:
            self.quality_combo.addItem(quality.label, quality.value)
        default_index = max(0, self.quality_combo.findData(self.config.default_quality))
        self.quality_combo.setCurrentIndex(default_index)
        controls_layout.addWidget(QLabel("本次下载质量"))
        controls_layout.addWidget(self.quality_combo)

        self.start_button = QPushButton("开始识别")
        self.start_button.clicked.connect(self._start_recognition)
        controls_layout.addWidget(self.start_button)

        self.import_csv_button = QPushButton("导入确认 CSV")
        self.import_csv_button.clicked.connect(self._import_confirmed_csv)
        controls_layout.addWidget(self.import_csv_button)

        download_buttons = QHBoxLayout()
        self.download_button = QPushButton("开始下载")
        self.download_button.clicked.connect(self._start_download)
        self.download_button.setEnabled(False)
        download_buttons.addWidget(self.download_button)

        self.pause_button = QPushButton("暂停下载")
        self.pause_button.clicked.connect(self._pause_download)
        self.pause_button.setEnabled(False)
        download_buttons.addWidget(self.pause_button)

        self.terminate_button = QPushButton("终止下载")
        self.terminate_button.clicked.connect(self._terminate_download)
        self.terminate_button.setEnabled(False)
        download_buttons.addWidget(self.terminate_button)
        controls_layout.addLayout(download_buttons)

        self.progress = QProgressBar()
        controls_layout.addWidget(self.progress)

        layout.addWidget(controls, 0, 1, 1, 1)

        settings = QGroupBox("设置")
        settings_layout = QGridLayout(settings)
        settings_layout.addWidget(QLabel("下载目录"), 0, 0)
        self.download_dir = QLineEdit(self.config.download_dir)
        settings_layout.addWidget(self.download_dir, 0, 1)
        browse_button = QPushButton("浏览")
        browse_button.clicked.connect(self._browse_download_dir)
        settings_layout.addWidget(browse_button, 0, 2)

        settings_layout.addWidget(QLabel("默认质量"), 1, 0)
        self.default_quality_combo = QComboBox()
        for quality in VideoQuality:
            self.default_quality_combo.addItem(quality.label, quality.value)
        self.default_quality_combo.setCurrentIndex(default_index)
        self.default_quality_combo.currentIndexChanged.connect(self._save_default_quality)
        settings_layout.addWidget(self.default_quality_combo, 1, 1, 1, 2)

        settings_layout.addWidget(QLabel("Cookie 状态"), 2, 0)
        self.cookie_status = QLabel("")
        settings_layout.addWidget(self.cookie_status, 2, 1)

        relogin_button = QPushButton("重新登录")
        relogin_button.clicked.connect(self._login)
        settings_layout.addWidget(relogin_button, 3, 0)

        clear_login_button = QPushButton("清除登录状态")
        clear_login_button.clicked.connect(self._clear_login)
        settings_layout.addWidget(clear_login_button, 3, 1)

        update_ytdlp_button = QPushButton("更新 yt-dlp")
        update_ytdlp_button.clicked.connect(self._update_ytdlp)
        settings_layout.addWidget(update_ytdlp_button, 3, 2)

        layout.addWidget(settings, 1, 0, 1, 2)

        info = QGroupBox("识别与候选")
        info_layout = QGridLayout(info)
        info_layout.addWidget(QLabel("OCR 文本"), 0, 0)
        self.ocr_text = QTextEdit()
        self.ocr_text.setReadOnly(True)
        info_layout.addWidget(self.ocr_text, 1, 0)

        info_layout.addWidget(QLabel("自动选中视频"), 0, 1)
        self.candidate_text = QTextEdit()
        self.candidate_text.setReadOnly(True)
        info_layout.addWidget(self.candidate_text, 1, 1)
        layout.addWidget(info, 2, 0, 1, 2)

        self.log = QTextEdit()
        self.log.setReadOnly(True)
        layout.addWidget(self.log, 3, 0, 1, 2)

    def _select_image(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "选择图片", "", IMAGE_FILTER)
        if path:
            self._set_image(path)

    def _set_image(self, path: str) -> None:
        self.current_image = path
        self.current_csv = None
        self.current_candidate = None
        self.confirmed_candidates = []
        self.current_task = None
        self.drop_frame.set_image(path)
        self.candidate_text.clear()
        self.download_button.setEnabled(False)
        self._append_log(f"已导入图片：{path}")

    def _browse_download_dir(self) -> None:
        directory = QFileDialog.getExistingDirectory(self, "选择下载目录", self.download_dir.text())
        if directory:
            self.download_dir.setText(directory)
            self.config.download_dir = directory
            self.config.save()

    def _save_default_quality(self, *_args) -> None:
        quality = self.default_quality_combo.currentData()
        self.config.default_quality = quality
        self.config.download_dir = self.download_dir.text()
        self.config.save()

    def _refresh_cookie_status(self) -> None:
        self.cookie_status.setText("已登录" if self.cookie_store.is_logged_in() else "未登录或已失效")

    def _login(self) -> bool:
        try:
            dialog = LoginDialog(self.cookie_store, self)
        except RuntimeError as exc:
            QMessageBox.critical(self, "无法登录", str(exc))
            return False
        if dialog.exec() == LoginDialog.Accepted:
            self._refresh_cookie_status()
            self._append_log("登录状态已保存。")
            return True
        self._refresh_cookie_status()
        return False

    def _clear_login(self) -> None:
        self.cookie_store.clear()
        self._refresh_cookie_status()
        self._append_log("已清除登录状态。")

    def _update_ytdlp(self) -> None:
        if self.update_thread is not None:
            return
        self.update_thread = QThread(self)
        self.update_worker = UpdateYtDlpWorker()
        self.update_worker.moveToThread(self.update_thread)
        self.update_thread.started.connect(self.update_worker.run)
        self.update_worker.log.connect(self._append_log)
        self.update_worker.finished.connect(self._update_finished)
        self.update_worker.failed.connect(self._update_failed)
        self.update_worker.finished.connect(self.update_thread.quit)
        self.update_worker.failed.connect(self.update_thread.quit)
        self.update_thread.finished.connect(self.update_worker.deleteLater)
        self.update_thread.finished.connect(self.update_thread.deleteLater)
        self.update_thread.finished.connect(self._update_stopped)
        self.update_thread.start()

    def _start_recognition(self) -> None:
        if not self.current_image:
            QMessageBox.warning(self, "缺少图片", "请先选择或拖入一张图片。")
            return
        if not self.cookie_store.is_logged_in() and not self._login():
            return

        self.config.download_dir = self.download_dir.text()
        self.config.save()

        self.start_button.setEnabled(False)
        self.download_button.setEnabled(False)
        self.progress.setValue(0)
        self.ocr_text.clear()
        self.candidate_text.clear()
        self.current_candidate = None
        self.confirmed_candidates = []
        self.current_task = None

        self.worker_thread = QThread(self)
        self.worker = RecognitionWorker(
            image_path=self.current_image,
            download_dir=self.download_dir.text(),
            cookie_store=self.cookie_store,
        )
        self.worker.moveToThread(self.worker_thread)
        self.worker_thread.started.connect(self.worker.run)
        self.worker.log.connect(self._append_log)
        self.worker.progress.connect(self._set_progress)
        self.worker.ocrText.connect(self.ocr_text.setPlainText)
        self.worker.candidateFound.connect(self._show_candidate)
        self.worker.exportWritten.connect(self._show_export_path)
        self.worker.finished.connect(self._recognition_finished)
        self.worker.failed.connect(self._recognition_failed)
        self.worker.finished.connect(self.worker_thread.quit)
        self.worker.failed.connect(self.worker_thread.quit)
        self.worker_thread.finished.connect(self.worker.deleteLater)
        self.worker_thread.finished.connect(self.worker_thread.deleteLater)
        self.worker_thread.finished.connect(self._worker_stopped)
        self.worker_thread.start()

    def _start_download(self) -> None:
        if not self.current_candidate:
            QMessageBox.warning(self, "缺少候选", "请先导入确认 CSV 或完成识别后确认候选视频。")
            return
        if self.download_thread is not None:
            return
        if not self.cookie_store.is_logged_in() and not self._login():
            return

        self.config.download_dir = self.download_dir.text()
        self.config.save()
        quality = VideoQuality(self.quality_combo.currentData())
        candidates = self.confirmed_candidates or [self.current_candidate]
        tasks = [
            DownloadTask(
                image_path=self.current_image or self.current_csv or "",
                quality=quality,
                candidate=candidate,
                output_dir=self.download_dir.text(),
            )
            for candidate in candidates
        ]
        self.current_task = tasks[0]

        self.download_button.setEnabled(False)
        self.pause_button.setEnabled(True)
        self.terminate_button.setEnabled(True)
        self.start_button.setEnabled(False)
        self.progress.setValue(0)

        self.download_thread = QThread(self)
        self.download_worker = DownloadWorker(tasks, self.cookie_store)
        self.download_worker.moveToThread(self.download_thread)
        self.download_thread.started.connect(self.download_worker.run)
        self.download_worker.log.connect(self._append_log)
        self.download_worker.progress.connect(self._set_progress)
        self.download_worker.finished.connect(self._download_finished)
        self.download_worker.completedWithFailures.connect(self._download_completed_with_failures)
        self.download_worker.paused.connect(self._download_paused)
        self.download_worker.terminated.connect(self._download_terminated)
        self.download_worker.failed.connect(self._download_failed)
        self.download_worker.finished.connect(self.download_thread.quit)
        self.download_worker.completedWithFailures.connect(self.download_thread.quit)
        self.download_worker.paused.connect(self.download_thread.quit)
        self.download_worker.terminated.connect(self.download_thread.quit)
        self.download_worker.failed.connect(self.download_thread.quit)
        self.download_thread.finished.connect(self.download_worker.deleteLater)
        self.download_thread.finished.connect(self.download_thread.deleteLater)
        self.download_thread.finished.connect(self._download_stopped)
        self.download_thread.start()

    def _import_confirmed_csv(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "导入确认 CSV", self.download_dir.text(), "CSV (*.csv)")
        if not path:
            return
        try:
            candidates = load_confirmed_candidates(path)
        except ValueError as exc:
            QMessageBox.critical(self, "CSV 无效", str(exc))
            return
        self.confirmed_candidates = candidates
        self.current_candidate = candidates[0]
        self.current_csv = path
        self._show_candidate(candidates[0])
        self.download_button.setEnabled(True)
        self._append_log(f"已按确认 CSV 选择 {len(candidates)} 个视频，点击“开始下载”将依次下载。")

    def _pause_download(self) -> None:
        if self.download_worker:
            self.pause_button.setEnabled(False)
            self._append_log("正在暂停下载...")
            self.download_worker.pause()

    def _terminate_download(self) -> None:
        if self.download_worker:
            self.pause_button.setEnabled(False)
            self.terminate_button.setEnabled(False)
            self._append_log("正在终止下载...")
            self.download_worker.terminate()

    def _set_progress(self, value: int, message: str) -> None:
        self.progress.setValue(value)
        if message:
            self._append_log(message)

    def _show_candidate(self, candidate: SearchCandidate) -> None:
        self.current_candidate = candidate
        self.candidate_text.setPlainText(
            "\n".join(
                [
                    f"标题：{candidate.title}",
                    f"UP 主：{candidate.author}",
                    f"BV 号：{candidate.bvid}",
                    f"链接：{candidate.url}",
                    f"时长：{candidate.duration}",
                    f"播放：{candidate.play_count}",
                    f"匹配：{candidate.reason}",
                    f"得分：{candidate.score}",
                ]
            )
        )

    def _show_export_path(self, path: str) -> None:
        self._append_log(f"候选结果 CSV 已导出：{path}")

    def _recognition_finished(self) -> None:
        self.start_button.setEnabled(True)
        self.download_button.setEnabled(False)
        self.progress.setValue(100)
        self._append_log("识别完成。请在 CSV 第二列标记正确行，然后点击“导入确认 CSV”。")

    def _recognition_failed(self, message: str) -> None:
        self.start_button.setEnabled(True)
        self.download_button.setEnabled(False)
        self._append_log("识别失败：" + message)
        QMessageBox.critical(self, "识别失败", message)

    def _download_finished(self) -> None:
        self.progress.setValue(100)
        self._append_log("下载完成。")
        self.start_button.setEnabled(True)
        self.download_button.setEnabled(self.current_candidate is not None)
        self.pause_button.setEnabled(False)
        self.terminate_button.setEnabled(False)

    def _download_completed_with_failures(self, message: str) -> None:
        self.progress.setValue(100)
        self._append_log(message)
        self.start_button.setEnabled(True)
        self.download_button.setEnabled(self.current_candidate is not None)
        self.pause_button.setEnabled(False)
        self.terminate_button.setEnabled(False)
        QMessageBox.warning(self, "下载完成但有失败", message)

    def _download_paused(self, message: str) -> None:
        self._append_log(message)
        self.start_button.setEnabled(True)
        self.download_button.setEnabled(self.current_candidate is not None)
        self.pause_button.setEnabled(False)
        self.terminate_button.setEnabled(False)

    def _download_terminated(self, message: str) -> None:
        self._append_log(message)
        self.start_button.setEnabled(True)
        self.download_button.setEnabled(self.current_candidate is not None)
        self.pause_button.setEnabled(False)
        self.terminate_button.setEnabled(False)

    def _download_failed(self, message: str) -> None:
        self._append_log("下载失败：" + message)
        self.start_button.setEnabled(True)
        self.download_button.setEnabled(self.current_candidate is not None)
        self.pause_button.setEnabled(False)
        self.terminate_button.setEnabled(False)
        QMessageBox.critical(self, "下载失败", message)

    def _worker_stopped(self) -> None:
        self.worker = None
        self.worker_thread = None

    def _download_stopped(self) -> None:
        self.download_worker = None
        self.download_thread = None

    def _update_finished(self) -> None:
        QMessageBox.information(self, "更新完成", "yt-dlp 已更新到 bin 目录。")

    def _update_failed(self, message: str) -> None:
        self._append_log("更新 yt-dlp 失败：" + message)
        QMessageBox.critical(self, "更新失败", message)

    def _update_stopped(self) -> None:
        self.update_worker = None
        self.update_thread = None

    def _append_log(self, text: str) -> None:
        self.log.append(text)
        try:
            log_path().parent.mkdir(parents=True, exist_ok=True)
            with log_path().open("a", encoding="utf-8") as handle:
                handle.write(text + "\n")
        except OSError:
            pass
