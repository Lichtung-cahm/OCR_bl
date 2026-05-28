from PIL import Image

from bilibili_image_downloader.ocr import (
    OcrLine,
    _pair_title_author_lines,
    build_search_queries,
    clean_ocr_text,
    prepare_ocr_images,
)


def test_clean_ocr_text_removes_urls_and_extra_space():
    assert clean_ocr_text("  标题  https://example.com  ABC  ") == "标题 ABC"


def test_build_search_queries_returns_compact_queries():
    queries = build_search_queries("原神 新角色 演示 视频 bilibili UP 主 标题 文案")
    assert queries
    assert len(queries) <= 4
    assert all(len(query) <= 80 for query in queries)


def test_build_search_queries_filters_long_screenshot_noise():
    queries = build_search_queries("18:21 12 78 65 离线缓存 已缓存视频 打爆拖延 任务拆解大法 拖延克星")
    assert queries[0].startswith("打爆拖延")
    assert "离线缓存" not in queries[0]
    assert "18" not in queries[0]


def test_prepare_ocr_images_splits_narrow_long_screenshot(tmp_path):
    path = tmp_path / "long.png"
    Image.new("RGB", (540, 3200), "black").save(path)

    prepared = prepare_ocr_images(path)

    try:
        assert len(prepared) > 2
    finally:
        for item in prepared:
            item.unlink(missing_ok=True)


def test_pair_title_author_lines_combines_title_and_uploader():
    lines = [
        OcrLine("打爆拖延，任务拆解大法", 160, 100, 260, 22, 0.9),
        OcrLine("UP主 超级比鲁斯13", 160, 132, 160, 18, 0.9),
        OcrLine("AI知识库方法很好用", 160, 220, 260, 22, 0.9),
        OcrLine("UP主 Next蔡蔡", 160, 252, 160, 18, 0.9),
    ]

    pairs = _pair_title_author_lines(lines)

    assert pairs[0] == ("打爆拖延，任务拆解大法", "超级比鲁斯13")
    assert pairs[1] == ("AI知识库方法很好用", "Next蔡蔡")


def test_pair_title_author_lines_uses_stat_line_to_segment_cards():
    lines = [
        OcrLine("打爆拖延，任务拆解大法，利用", 225, 199, 260, 21, 0.9),
        OcrLine("逃逸路径推进主线任务", 225, 230, 260, 21, 0.9),
        OcrLine("超级比鲁斯13", 225, 258, 160, 21, 0.9),
        OcrLine("37 0M", 225, 286, 80, 18, 0.9),
        OcrLine("AI知识库", 225, 334, 120, 23, 0.9),
        OcrLine("Next蔡蔡", 225, 395, 120, 21, 0.9),
        OcrLine("57 3M", 225, 422, 80, 18, 0.9),
    ]

    pairs = _pair_title_author_lines(lines)

    assert pairs[0] == ("打爆拖延，任务拆解大法，利用 逃逸路径推进主线任务", "超级比鲁斯13")
    assert pairs[1] == ("AI知识库", "Next蔡蔡")
