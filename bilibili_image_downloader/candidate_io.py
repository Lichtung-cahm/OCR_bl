from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .models import SearchCandidate


CONFIRM_TRUE_VALUES = {"yes", "yea", "y", "true", "1", "ok", "正确", "是", "对", "下载"}
CONFIRM_COLUMN = "用户确认填写列_正确视频填YES或正确"


@dataclass(frozen=True)
class CandidateCsvRow:
    source_title: str
    source_author: str
    source_query: str
    candidate: SearchCandidate | None
    status: str = "matched"


def export_candidate_rows_csv(
    image_path: str,
    ocr_text: str,
    rows: list[CandidateCsvRow],
    output_dir: str,
) -> Path:
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = directory / f"recognition_results_{timestamp}.csv"
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "rank",
                CONFIRM_COLUMN,
                "source_title",
                "source_author",
                "source_query",
                "match_status",
                "title",
                "bvid",
                "url",
                "author",
                "duration",
                "play_count",
                "score",
                "reason",
            ]
        )
        writer.writerow(
            [
                "说明",
                "请在要下载的视频行填写 YES / 正确 / 是 / 1 / 下载，可填写多行，然后在软件中导入这个 CSV",
                "",
                "",
                "",
                "",
                "",
                "",
                "",
                "",
                "",
                "",
                "",
            ]
        )
        for index, row in enumerate(rows, start=1):
            candidate = row.candidate
            writer.writerow(
                [
                    index,
                    "",
                    row.source_title,
                    row.source_author,
                    row.source_query,
                    row.status,
                    candidate.title if candidate else "",
                    candidate.bvid if candidate else "",
                    candidate.url if candidate else "",
                    candidate.author if candidate else "",
                    candidate.duration if candidate else "",
                    candidate.play_count if candidate else "",
                    candidate.score if candidate else "",
                    candidate.reason if candidate else "",
                ]
            )
    return path


def export_candidates_csv(
    image_path: str,
    ocr_text: str,
    candidates: list[SearchCandidate],
    output_dir: str,
) -> Path:
    rows = [
        CandidateCsvRow(
            source_title=candidate.title,
            source_author=candidate.author,
            source_query=candidate.title,
            candidate=candidate,
        )
        for candidate in candidates
    ]
    return export_candidate_rows_csv(image_path, ocr_text, rows, output_dir)


def load_confirmed_candidates(csv_path: str | Path) -> list[SearchCandidate]:
    path = Path(csv_path)
    candidates: list[SearchCandidate] = []
    with _open_csv_text(path) as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise ValueError("CSV 没有表头。")
        if len(reader.fieldnames) < 2:
            raise ValueError("CSV 至少需要两列，第二列用于确认。")

        confirm_column = reader.fieldnames[1]
        for row in reader:
            if (row.get("rank") or "").strip() == "说明":
                continue
            marker = (row.get(confirm_column) or "").strip().lower()
            if marker not in CONFIRM_TRUE_VALUES:
                continue
            title = (row.get("title") or "").strip()
            bvid = (row.get("bvid") or "").strip()
            url = (row.get("url") or "").strip()
            if not title or not url:
                raise ValueError("已确认行缺少 title 或 url，可能这一行没有搜索到候选。")
            candidates.append(
                SearchCandidate(
                    title=title,
                    bvid=bvid,
                    url=url,
                    author=(row.get("author") or "").strip(),
                    description=(row.get("description") or "").strip(),
                    duration=(row.get("duration") or "").strip(),
                    play_count=(row.get("play_count") or "").strip(),
                    score=_to_float(row.get("score")),
                    reason=(row.get("reason") or "").strip(),
                )
            )

    if not candidates:
        raise ValueError("CSV 第二列没有标记要下载的视频。请在目标行第二列填写 YES、YEA、正确、是、1 或 下载。")
    return candidates


def load_confirmed_candidate(csv_path: str | Path) -> SearchCandidate:
    return load_confirmed_candidates(csv_path)[0]


def _to_float(value: str | None) -> float:
    try:
        return float(value or 0)
    except ValueError:
        return 0.0


def _open_csv_text(path: Path):
    last_error: UnicodeDecodeError | None = None
    for encoding in ("utf-8-sig", "gb18030", "utf-16"):
        try:
            handle = path.open("r", encoding=encoding, newline="")
            handle.read(1024)
            handle.seek(0)
            return handle
        except UnicodeDecodeError as exc:
            last_error = exc
            try:
                handle.close()  # type: ignore[has-type]
            except Exception:
                pass
    if last_error:
        raise ValueError(
            "CSV 编码无法识别。请用 Excel/WPS 另存为 CSV UTF-8 后再导入。"
        ) from last_error
    return path.open("r", encoding="utf-8-sig", newline="")
