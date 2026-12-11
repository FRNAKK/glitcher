"""Pixabay — needs the user's own API key (BYOK). Terms: cache API responses 24 h, no hotlinking
(thumbnails and images are downloaded locally). ``largeImageURL`` is 1280 px; full resolution
needs approved access, which the UI must say."""

from __future__ import annotations

from collections.abc import Mapping
from urllib.parse import urlencode

from ui.explorer.models import (
    ImageItem, ProviderError, Request, base_headers, https_url, load_json, parse_items,
    positive_int, text,
)

ID = "pixabay"
LABEL = "Pixabay"
NEEDS_KEY = True
HOME_URL = "https://pixabay.com"
MIN_CACHE_HOURS = 24
LARGE_SIDE = 1280
# Pixabay filters by its own `category` parameter, not by free text: values are categories here.
CATEGORY_QUERIES = {
    "nature": "nature", "architecture": "buildings", "people": "people", "animals": "animals",
    "space": "science", "textures": "backgrounds", "urban": "places", "technology": "computer",
}
_API = "https://pixabay.com/api/"
_LICENSE_URL = "https://pixabay.com/service/license-summary/"


def build_search(category, query, page, per_page, credentials: Mapping[str, str]) -> Request:
    key = credentials.get("key", "")
    if not key:
        raise ProviderError("a Pixabay API key is required")
    params: dict[str, object] = {
        "key": key, "image_type": "photo",
        "safesearch": "false" if credentials.get("safe_search") == "0" else "true", "page": page,
        "per_page": max(3, per_page),
    }
    if query:
        params["q"] = query
    elif category in CATEGORY_QUERIES:
        params["category"] = CATEGORY_QUERIES[category]
    else:
        params["editors_choice"] = "true"
    return Request(f"{_API}?{urlencode(params)}", base_headers())


def _build(raw: dict) -> ImageItem | None:
    item_id = raw["id"]
    large, web, page = https_url(raw.get("largeImageURL")), https_url(raw.get("webformatURL")), https_url(raw.get("pageURL"))
    width, height = positive_int(raw.get("imageWidth")), positive_int(raw.get("imageHeight"))
    if not (isinstance(item_id, int) and large and web and page and width and height):
        return None
    scale = min(1.0, LARGE_SIDE / max(width, height))  # what largeImageURL really delivers
    author = text(raw.get("user")) or "Unknown"
    user_id = raw.get("user_id")
    return ImageItem(
        source_id=ID, item_id=str(item_id), title=text(raw.get("tags")) or f"Image {item_id}",
        author=author,
        author_url=f"https://pixabay.com/users/{author}-{user_id}/" if isinstance(user_id, int) and author.replace("-", "").replace("_", "").isalnum() else "",
        page_url=page, license_name="Pixabay Content License", license_url=_LICENSE_URL,
        thumb_url=web, preview_url=web, full_url=large, width=round(width * scale),
        height=round(height * scale), credit_text=f"Image by {author} from Pixabay",
    )


def parse_search(body: bytes) -> list[ImageItem]:
    data = load_json(body)
    if not isinstance(data, dict):
        raise ProviderError("unexpected response shape")
    return parse_items(data.get("hits"), _build)


def full_request(item: ImageItem, max_side: int) -> Request:
    return Request(item.full_url, base_headers())
