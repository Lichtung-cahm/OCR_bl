from __future__ import annotations

import html
import re
import uuid
from urllib.parse import quote
from typing import Iterable

import requests

from .models import SearchCandidate


SEARCH_URL = "https://api.bilibili.com/x/web-interface/search/type"
SEARCH_PAGE_URL = "https://search.bilibili.com/video"


class SearchError(RuntimeError):
    pass


class BilibiliSearchClient:
    def __init__(self, cookie_header: str = "") -> None:
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/124.0 Safari/537.36"
                ),
                "Referer": "https://search.bilibili.com/",
                "Accept": "application/json, text/plain, */*",
            }
        )
        self.session.headers["Cookie"] = _with_search_cookie(cookie_header)

    def search_many(self, queries: Iterable[str], max_results: int = 12) -> list[SearchCandidate]:
        merged: dict[str, SearchCandidate] = {}
        last_error = ""
        for query in queries:
            try:
                for candidate in self.search(query, max_results=max_results):
                    key = candidate.bvid or candidate.url
                    if key and key not in merged:
                        merged[key] = candidate
            except SearchError as exc:
                last_error = str(exc)

            if len(merged) >= max_results:
                break

        if not merged and last_error:
            raise SearchError(last_error)
        return list(merged.values())[:max_results]

    def search(self, query: str, max_results: int = 10) -> list[SearchCandidate]:
        params = {
            "Search_key": query,
            "search_type": "video",
            "keyword": query,
            "page": 1,
            "context": "",
            "duration": 0,
            "tids_2": "",
            "__refresh__": "true",
            "tids": 0,
            "highlight": 1,
        }
        response = self.session.get(SEARCH_URL, params=params, timeout=20)
        if response.status_code != 200:
            return self._search_html(query, max_results=max_results)

        data = response.json()
        if data.get("code") not in (0, None):
            return self._search_html(query, max_results=max_results)

        result = data.get("data", {}).get("result") or []
        candidates: list[SearchCandidate] = []
        for item in result[:max_results]:
            bvid = item.get("bvid") or ""
            arcurl = item.get("arcurl") or (f"https://www.bilibili.com/video/{bvid}" if bvid else "")
            if not arcurl:
                continue
            candidates.append(
                SearchCandidate(
                    title=_clean_html(item.get("title", "")),
                    bvid=bvid,
                    url=arcurl,
                    author=_clean_html(item.get("author", "")),
                    description=_clean_html(item.get("description", "")),
                    duration=str(item.get("duration", "")),
                    play_count=str(item.get("play", "")),
                    cover_url=_normalize_cover_url(str(item.get("pic", ""))),
                )
            )
        return candidates

    def _search_html(self, query: str, max_results: int = 10) -> list[SearchCandidate]:
        response = self.session.get(
            f"{SEARCH_PAGE_URL}?keyword={quote(query)}",
            headers={"Accept": "text/html,application/xhtml+xml"},
            timeout=20,
        )
        if response.status_code != 200:
            raise SearchError(f"Bilibili 搜索失败：HTTP {response.status_code}")

        text = response.text
        matches = re.finditer(
            r'href="(?P<url>(?:https:)?//www\.bilibili\.com/video/(?P<bvid>BV[a-zA-Z0-9]+)[^"]*)".{0,500}?title="(?P<title>[^"]+)"',
            text,
            flags=re.S,
        )
        candidates: list[SearchCandidate] = []
        seen: set[str] = set()
        for match in matches:
            bvid = match.group("bvid")
            if bvid in seen:
                continue
            seen.add(bvid)
            url = match.group("url")
            if url.startswith("//"):
                url = "https:" + url
            candidates.append(
                SearchCandidate(
                    title=_clean_html(match.group("title")),
                    bvid=bvid,
                    url=url,
                )
            )
            if len(candidates) >= max_results:
                break

        if not candidates:
            raise SearchError("Bilibili 搜索页没有返回可解析的视频候选。")
        return candidates


def _clean_html(value: str) -> str:
    value = re.sub(r"<[^>]+>", "", value or "")
    return html.unescape(value).strip()


def _normalize_cover_url(value: str) -> str:
    if value.startswith("//"):
        return "https:" + value
    return value


def _with_search_cookie(cookie_header: str) -> str:
    cookie_header = cookie_header.strip()
    if "buvid3=" in cookie_header:
        return cookie_header
    search_cookie = f"buvid3={uuid.uuid4().hex}infoc"
    if not cookie_header:
        return search_cookie
    return f"{cookie_header}; {search_cookie}"
