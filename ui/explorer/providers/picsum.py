"""Lorem Picsum — random photos (from Unsplash), no key, no categories."""

from __future__ import annotations

from collections.abc import Mapping
from urllib.parse import urlencode

from ui.explorer.models import (
    ImageItem, ProviderError, Request, base_headers, https_url, load_json, parse_items,
    positive_int, text,
)

ID = "picsum"
LABEL = "Lorem Picsum"
NEEDS_KEY = False
HOME_URL = "https://picsum.photos"
CATEGORY_QUERIES: dict[str, str] = {}  # random only
_LICENSE_URL = "https://unsplash.com/license"


def _sized(item_id: str, width: int, height: int) -> str:
    return f"https://picsum.photos/id/{item_id}/{width}/{height}.jpg"


def build_search(category, query, page, per_page, credentials: Mapping[str, str]) -> Request:
    return Request(
        "https://picsum.photos/v2/list?" + urlencode({"page": page, "limit": per_page}),
        base_headers(),
    )


def _build(raw: dict) -> ImageItem | None:
    item_id = str(raw["id"])
    width, height = positive_int(raw["width"]), positive_int(raw["height"])
    page_url = https_url(raw.get("url"))
    if not item_id.isdigit() or width is None or height is None or page_url is None:
        return None
    author = text(raw.get("author")) or "Unknown"
    return ImageItem(
        source_id=ID, item_id=item_id, title=f"Photo {item_id}", author=author, author_url="",
        page_url=page_url, license_name="Unsplash License", license_url=_LICENSE_URL,
        thumb_url=_sized(item_id, 400, max(1, round(400 * height / width))),
        preview_url=_sized(item_id, 1000, max(1, round(1000 * height / width))),
        full_url=_sized(item_id, width, height), width=width, height=height,
        credit_text=f"Photo by {author} on Unsplash (via Lorem Picsum)",
    )


def parse_search(body: bytes) -> list[ImageItem]:
    data = load_json(body)
    if not isinstance(data, list):
        raise ProviderError("unexpected response shape")
    return parse_items(data, _build)


def full_request(item: ImageItem, max_side: int) -> Request:
    scale = min(1.0, max_side / max(item.width, item.height))
    return Request(
        _sized(item.item_id, max(1, round(item.width * scale)), max(1, round(item.height * scale))),
        base_headers(),
    )
