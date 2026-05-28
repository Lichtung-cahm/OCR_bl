from bilibili_image_downloader.models import SearchCandidate
from bilibili_image_downloader.ranker import rank_candidates


def test_rank_candidates_prefers_title_keyword_match():
    candidates = [
        SearchCandidate(title="无关视频", bvid="BV1", url="https://www.bilibili.com/video/BV1"),
        SearchCandidate(title="原神 新角色 演示", bvid="BV2", url="https://www.bilibili.com/video/BV2"),
    ]

    ranked = rank_candidates("原神 新角色 演示", candidates)

    assert ranked[0].bvid == "BV2"
