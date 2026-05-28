import csv

from bilibili_image_downloader.candidate_io import (
    CandidateCsvRow,
    export_candidate_rows_csv,
    load_confirmed_candidates,
)
from bilibili_image_downloader.models import SearchCandidate


def test_export_candidates_csv_leaves_confirmation_column_blank(tmp_path):
    path = export_candidate_rows_csv(
        image_path="image.png",
        ocr_text="测试 OCR",
        rows=[
            CandidateCsvRow(
                source_title="识别标题",
                source_author="识别UP",
                source_query="识别标题 识别UP",
                candidate=SearchCandidate(
                    title="视频标题",
                    bvid="BV123",
                    url="https://www.bilibili.com/video/BV123",
                ),
            )
        ],
        output_dir=str(tmp_path),
    )

    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.reader(handle))

    assert rows[0][1] == "用户确认填写列_正确视频填YES或正确"
    assert "可填写多行" in rows[1][1]
    assert rows[2][1] == ""
    assert rows[2][2] == "识别标题"
    assert rows[2][6] == "视频标题"


def test_load_confirmed_candidates_uses_second_column(tmp_path):
    path = tmp_path / "confirmed.csv"
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["rank", "用户确认填写列_正确视频填YES或正确", "title", "bvid", "url"])
        writer.writerow(["说明", "请只在正确视频这一行填写 YES", "", "", ""])
        writer.writerow([1, "", "错误视频", "BV111", "https://www.bilibili.com/video/BV111"])
        writer.writerow([2, "正确", "正确视频", "BV222", "https://www.bilibili.com/video/BV222"])
        writer.writerow([3, "YES", "另一个正确视频", "BV333", "https://www.bilibili.com/video/BV333"])

    candidates = load_confirmed_candidates(path)

    assert [candidate.bvid for candidate in candidates] == ["BV222", "BV333"]


def test_load_confirmed_candidates_accepts_gb18030_and_yea(tmp_path):
    path = tmp_path / "confirmed_gbk.csv"
    content = "\n".join(
        [
            "rank,用户确认填写列_正确视频填YES或正确,title,bvid,url",
            "1,yea,正确视频,BV222,https://www.bilibili.com/video/BV222",
        ]
    )
    path.write_bytes(content.encode("gb18030"))

    candidates = load_confirmed_candidates(path)

    assert candidates[0].bvid == "BV222"
