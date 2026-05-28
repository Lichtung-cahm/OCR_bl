from __future__ import annotations

import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageEnhance, ImageOps


class OcrError(RuntimeError):
    pass


@dataclass(frozen=True)
class OcrLine:
    text: str
    x: float
    y: float
    width: float
    height: float
    score: float


@dataclass(frozen=True)
class RecognizedVideoText:
    title: str
    author: str
    queries: tuple[str, ...]


def extract_text(image_path: str | Path) -> str:
    path = Path(image_path)
    if not path.exists():
        raise OcrError(f"图片不存在：{path}")

    errors: list[str] = []
    prepared_paths: list[Path] = []
    try:
        prepared_paths = prepare_ocr_images(path)
        for engine in (_rapidocr_text, _pytesseract_text):
            try:
                text = engine(prepared_paths)
                text = clean_ocr_text(text)
                if text:
                    return text
            except Exception as exc:  # noqa: BLE001 - try the next optional engine.
                errors.append(str(exc))
    finally:
        for prepared_path in prepared_paths:
            if prepared_path != path:
                prepared_path.unlink(missing_ok=True)

    detail = "；".join(item for item in errors if item)
    if detail:
        raise OcrError(f"OCR 未能提取有效文字：{detail}")
    raise OcrError("OCR 未能提取有效文字。")


def extract_search_queries(image_path: str | Path, limit: int = 4) -> tuple[str, list[str]]:
    text, items = extract_video_search_items(image_path, limit=limit)
    queries: list[str] = []
    for item in items:
        for query in item.queries:
            if query and query not in queries:
                queries.append(query)
    return text, queries[:limit]


def extract_video_search_items(image_path: str | Path, limit: int | None = None) -> tuple[str, list[RecognizedVideoText]]:
    path = Path(image_path)
    with Image.open(path) as original:
        image = ImageOps.exif_transpose(original).convert("RGB")

    if _is_narrow_long_screenshot(image):
        lines = _rapidocr_structured_lines_for_list(image)
        text = clean_ocr_text("\n".join(line.text for line in lines))
        items = _items_from_pairs(_pair_title_author_lines(lines), limit=limit)
        if items:
            return text, items
    else:
        text = extract_text(path)

    fallback = build_search_queries(text, limit=4)
    title = fallback[0] if fallback else text[:80]
    return text, [RecognizedVideoText(title=title, author="", queries=tuple(fallback))]


def extract_bilibili_list_queries(image_path: str | Path, limit: int = 4) -> list[str]:
    path = Path(image_path)
    with Image.open(path) as original:
        image = ImageOps.exif_transpose(original).convert("RGB")

    if not _is_narrow_long_screenshot(image):
        return []

    lines = _rapidocr_structured_lines_for_list(image)
    return _queries_from_pairs(_pair_title_author_lines(lines), limit=limit)


def _is_narrow_long_screenshot(image: Image.Image) -> bool:
    width, height = image.size
    return height >= 2400 and width <= 900


def _queries_from_pairs(pairs: list[tuple[str, str]], limit: int = 4) -> list[str]:
    queries: list[str] = []
    for title, author in pairs:
        for query in (f"{title} {author}".strip(), title):
            cleaned = _clean_query(query)
            if cleaned and cleaned not in queries:
                queries.append(cleaned)
            if len(queries) >= limit:
                return queries
    return queries


def _items_from_pairs(pairs: list[tuple[str, str]], limit: int | None = None) -> list[RecognizedVideoText]:
    items: list[RecognizedVideoText] = []
    seen: set[str] = set()
    for title, author in pairs:
        title = _clean_query(title)
        author = _clean_query(author)
        if not title or title in seen:
            continue
        seen.add(title)
        queries = []
        for query in (f"{title} {author}".strip(), title):
            cleaned = _clean_query(query)
            if cleaned and cleaned not in queries:
                queries.append(cleaned)
        items.append(RecognizedVideoText(title=title, author=author, queries=tuple(queries)))
        if limit is not None and len(items) >= limit:
            break
    return items


def clean_ocr_text(text: str) -> str:
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"[^\w\u4e00-\u9fff\s:：，。！!？?《》【】（）()\-]+", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def build_search_queries(text: str, limit: int = 4) -> list[str]:
    tokens = re.findall(r"[\u4e00-\u9fffA-Za-z0-9]{2,}", clean_ocr_text(text))
    deduped: list[str] = []
    for token in tokens:
        if _is_noise_token(token):
            continue
        lowered = token.lower()
        if lowered not in {item.lower() for item in deduped}:
            deduped.append(token)

    queries: list[str] = []
    if text:
        queries.append(" ".join(deduped[:8]) or text[:60])
    if len(deduped) > 3:
        queries.append(" ".join(deduped[:5]))
    if len(deduped) > 6:
        queries.append(" ".join(deduped[3:9]))

    compact = [query.strip()[:80] for query in queries if query.strip()]
    result: list[str] = []
    for query in compact:
        if query not in result:
            result.append(query)
    return result[:limit]


def _clean_query(query: str) -> str:
    tokens = re.findall(r"[\u4e00-\u9fffA-Za-z0-9]{2,}", clean_ocr_text(query))
    useful = [token for token in tokens if not _is_noise_token(token)]
    return " ".join(useful)[:80].strip()


def _pair_title_author_lines(lines: list[OcrLine]) -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    right_lines = [line for line in lines if line.x >= 190]
    if not right_lines:
        right_lines = lines
    stat_indexes = [index for index, line in enumerate(right_lines) if _is_stat_line(line.text)]

    if stat_indexes:
        previous_stat_index = -1
        for stat_index in stat_indexes:
            stat_line = right_lines[stat_index]
            group = [
                line for line in right_lines[previous_stat_index + 1:stat_index]
                if 0 <= stat_line.y - line.y <= 170 and not _is_stat_line(line.text)
            ]
            previous_stat_index = stat_index
            if not group:
                continue

            useful = [line for line in group if _normalize_title_line(line.text)]
            if not useful:
                continue
            author = _normalize_author_line(useful[-1].text) if len(useful) >= 2 else ""
            title_lines = useful[:-1] if author else useful
            title = clean_ocr_text(" ".join(_normalize_title_line(line.text) for line in title_lines))
            if title:
                pairs.append((title, author))
        if pairs:
            return pairs

    for index, line in enumerate(right_lines):
        title = _normalize_title_line(line.text)
        if not title:
            continue
        author = ""
        for candidate in right_lines[index + 1:index + 5]:
            vertical_gap = candidate.y - line.y
            if vertical_gap < 0 or vertical_gap > max(line.height * 4.5, 95):
                continue
            author_text = _normalize_author_line(candidate.text)
            if author_text:
                author = author_text
                break
        pairs.append((title, author))
    return pairs


def _is_stat_line(text: str) -> bool:
    text = clean_ocr_text(text)
    return bool(re.fullmatch(r"\d+(?:\.\d+)?\s*(?:[KkMmWw])?(?:\s+\d+(?:\.\d+)?\s*[KkMmWw])?", text))


def _normalize_title_line(text: str) -> str:
    text = clean_ocr_text(text)
    text = re.sub(r"^\d{1,2}[:：]\d{2}(?::\d{2})?\s*", "", text)
    text = re.sub(r"\b\d+(?:\.\d+)?[KkMmWw]?\b", " ", text)
    text = clean_ocr_text(text)
    if len(text) < 4:
        return ""
    if _is_noise_token(text):
        return ""
    if re.search(r"up\s*主|UP\s*主|作者|播放|弹幕|缓存", text, re.I):
        return ""
    return text


def _normalize_author_line(text: str) -> str:
    text = clean_ocr_text(text)
    text = re.sub(r"^(up主|UP主|up|UP|作者)[:：\s]*", "", text).strip()
    text = re.sub(r"\b\d+(?:\.\d+)?[KkMmWw]?\b", " ", text)
    text = clean_ocr_text(text)
    if len(text) < 2 or _is_noise_token(text):
        return ""
    return text


def _is_noise_token(token: str) -> bool:
    lowered = token.lower()
    if re.fullmatch(r"\d+", token):
        return True
    if re.fullmatch(r"\d+[kmw]?", lowered):
        return True
    if re.fullmatch(r"\d{1,2}[:：]\d{2}(?::\d{2})?", token):
        return True
    noise_words = {
        "离线缓存",
        "已缓存视频",
        "缓存",
        "播放",
        "弹幕",
        "综合",
        "投稿",
        "私信",
        "关注",
        "首页",
        "热门",
        "我的",
        "视频",
        "bilibili",
    }
    return lowered in noise_words or token in noise_words


def prepare_ocr_images(path: Path) -> list[Path]:
    """Create OCR-friendly image tiles.

    Long mobile screenshots are usually too tall and too dense for one OCR pass.
    We split them into overlapping vertical tiles, upscale each tile, and for
    narrow list screenshots also OCR the right-side text column separately.
    """
    with Image.open(path) as original:
        image = ImageOps.exif_transpose(original).convert("RGB")

    width, height = image.size
    if height <= 2400 and width >= 900:
        return [_enhanced_temp_image(image)]

    tile_height = 1400 if width <= 900 else 1800
    overlap = 140
    scale = 3.0 if width <= 700 else 2.0
    crops: list[Image.Image] = []

    y = 0
    while y < height:
        bottom = min(height, y + tile_height)
        tile = image.crop((0, y, width, bottom))
        crops.append(tile)

        if width <= 900:
            # Bilibili list screenshots place thumbnails on the left and titles
            # on the right. Cropping the text column removes noisy thumbnails.
            left = int(width * 0.28)
            crops.append(image.crop((left, y, width, bottom)))

        if bottom >= height:
            break
        y = max(0, bottom - overlap)

    return [_enhanced_temp_image(crop, scale=scale) for crop in crops]


def _rapidocr_structured_lines_for_list(image: Image.Image) -> list[OcrLine]:
    from rapidocr_onnxruntime import RapidOCR

    width, height = image.size
    engine = RapidOCR()
    tile_height = 1200
    overlap = 90
    left = int(width * 0.28)
    scale = 3.0
    lines: list[OcrLine] = []
    seen: set[tuple[int, str]] = set()

    y = 0
    while y < height:
        bottom = min(height, y + tile_height)
        crop = image.crop((left, y, width, bottom))
        enhanced = ImageOps.autocontrast(crop)
        enhanced = ImageEnhance.Contrast(enhanced).enhance(1.5)
        enhanced = ImageEnhance.Sharpness(enhanced).enhance(1.6)
        enhanced = enhanced.resize(
            (int(enhanced.width * scale), int(enhanced.height * scale)),
            Image.Resampling.LANCZOS,
        )
        temp_path = _enhanced_temp_image(enhanced, scale=1)
        try:
            result, _ = engine(str(temp_path))
        finally:
            temp_path.unlink(missing_ok=True)

        if result:
            for item in result:
                if len(item) < 3:
                    continue
                score = float(item[2])
                if score < 0.28:
                    continue
                text = clean_ocr_text(str(item[1]))
                if not text:
                    continue
                box = item[0]
                xs = [float(point[0]) / scale + left for point in box]
                ys = [float(point[1]) / scale + y for point in box]
                line = OcrLine(
                    text=text,
                    x=min(xs),
                    y=min(ys),
                    width=max(xs) - min(xs),
                    height=max(ys) - min(ys),
                    score=score,
                )
                key = (round(line.y / 8), line.text)
                if key not in seen:
                    seen.add(key)
                    lines.append(line)

        if bottom >= height:
            break
        y = max(0, bottom - overlap)

    lines.sort(key=lambda item: (item.y, item.x))
    return lines


def _enhanced_temp_image(image: Image.Image, scale: float = 2.0) -> Path:
    image = ImageOps.autocontrast(image)
    image = ImageEnhance.Contrast(image).enhance(1.7)
    image = ImageEnhance.Sharpness(image).enhance(1.8)
    if scale != 1:
        size = (int(image.width * scale), int(image.height * scale))
        image = image.resize(size, Image.Resampling.LANCZOS)

    handle = tempfile.NamedTemporaryFile(delete=False, suffix=".png")
    handle.close()
    output = Path(handle.name)
    image.save(output)
    return output


def _rapidocr_text(paths: list[Path]) -> str:
    from rapidocr_onnxruntime import RapidOCR

    engine = RapidOCR()
    lines: list[str] = []
    seen: set[str] = set()
    for path in paths:
        result, _ = engine(str(path))
        if not result:
            continue
        for item in result:
            if len(item) >= 3 and float(item[2]) >= 0.3:
                line = clean_ocr_text(str(item[1]))
                if line and line not in seen:
                    seen.add(line)
                    lines.append(line)
    return "\n".join(lines)


def _pytesseract_text(paths: list[Path]) -> str:
    import pytesseract

    lines: list[str] = []
    for path in paths:
        with Image.open(path) as image:
            try:
                lines.append(pytesseract.image_to_string(image, lang="chi_sim+eng"))
            except pytesseract.TesseractError:
                lines.append(pytesseract.image_to_string(image))
    return "\n".join(lines)
