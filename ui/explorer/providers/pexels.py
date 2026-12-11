"""Pexels — needs the user's own API key (BYOK). Credit the photographer and link to Pexels."""

from __future__ import annotations

from collections.abc import Mapping
from urllib.parse import urlencode

from ui.explorer.models import (
    ImageItem, ProviderError, Request, base_headers, https_url, load_json, parse_items,
    positive_int, text, with_query,
)

ID = "pexels"
LABEL = "Pexels"
NEEDS_KEY = True
HOME_URL = "https://www.pexels.com"
CATEGORY_QUERIES = {
    "nature": "nature", "architecture": "architecture", "people": "people", "animals": "animals",
    "space": "space", "textures": "texture", "urban": "city street", "technology": "technology",
    "art": "art", "vintage": "vintage",
}
_API = "https://api.pexels.com/v1"
_LICENSE_URL = "https://www.pexels.com/license/"


def build_search(category, query, page, per_page, credentials: Mapping[str, str]) -> Request:
    key = credentials.get("key", "")
    if not key:
        raise ProviderError("a Pexels API key is required")
    headers = base_headers((("Authorization", key),))
    term = query or CATEGORY_QUERIES.get(category or "")
    if term:
        return Request(f"{_API}/search?" + urlencode({"query": term, "page": page, "per_page": per_page}), headers)
    return Request(f"{_API}/curated?" + urlencode({"page": page, "per_page": per_page}), headers)


def _build(raw: dict) -> ImageItem | None:
    item_id, src = raw["id"], raw["src"]
    original, thumb, preview = https_url(src.get("original")), https_url(src.get("medium")), https_url(src.get("large"))
    page = https_url(raw.get("url"))
    width, height = positive_int(raw.get("width")), positive_int(raw.get("height"))
    if not (isinstance(item_id, int) and original and thumb and preview and page and width and height):
        return None
    author = text(raw.get("photographer")) or "Unknown"
    return ImageItem(
        source_id=ID, item_id=str(item_id), title=text(raw.get("alt")) or f"Photo {item_id}",
        author=author, author_url=https_url(raw.get("photographer_url")) or "", page_url=page,
        license_name="Pexels License", license_url=_LICENSE_URL, thumb_url=thumb,
        preview_url=preview, full_url=original, width=width, height=height,
        credit_text=f"Photo by {author} on Pexels",
    )


def parse_search(body: bytes) -> list[ImageItem]:
    data = load_json(body)
    if not isinstance(data, dict):
        raise ProviderError("unexpected response shape")
    return parse_items(data.get("photos"), _build)


def full_request(item: ImageItem, max_side: int) -> Request:
    url = item.full_url
    if max_side < max(item.width, item.height):
        url = with_query(url, auto="compress", cs="tinysrgb", w=max_side if item.width >= item.height else max(1, round(max_side * item.width / item.height)))
    return Request(url, base_headers())
