from __future__ import annotations

import math
import re
from html import unescape

from .models import SearchCandidate


def rank_candidates(ocr_text: str, candidates: list[SearchCandidate]) -> list[SearchCandidate]:
    tokens = _tokens(ocr_text)
    ranked: list[SearchCandidate] = []

    for candidate in candidates:
        haystack_title = _normalize(candidate.title)
        haystack_all = _normalize(" ".join([candidate.title, candidate.author, candidate.description]))
        title_hits = sum(1 for token in tokens if token in haystack_title)
        all_hits = sum(1 for token in tokens if token in haystack_all)
        title_bonus = 1.5 * title_hits
        coverage = all_hits / max(len(tokens), 1)
        length_penalty = min(len(haystack_title) / 80, 1.0)
        score = (coverage * 10) + title_bonus - (0.2 * length_penalty)
        reason = f"命中 {all_hits}/{len(tokens)} 个 OCR 关键词"
        ranked.append(
            SearchCandidate(
                title=candidate.title,
                bvid=candidate.bvid,
                url=candidate.url,
                author=candidate.author,
                description=candidate.description,
                duration=candidate.duration,
                play_count=candidate.play_count,
                cover_url=candidate.cover_url,
                score=round(score, 3),
                reason=reason,
            )
        )

    return sorted(ranked, key=lambda item: (-item.score, item.title))


def _tokens(text: str) -> list[str]:
    normalized = _normalize(text)
    raw = re.findall(r"[\u4e00-\u9fff]{2,}|[a-z0-9]{2,}", normalized)
    result: list[str] = []
    seen: set[str] = set()
    for token in raw:
        if token in seen:
            continue
        seen.add(token)
        result.append(token)
    return result[:40]


def _normalize(text: str) -> str:
    text = unescape(text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = text.lower()
    text = re.sub(r"\s+", " ", text)
    return text.strip()
