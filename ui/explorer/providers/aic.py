"""Art Institute of Chicago — public-domain artworks, no key. IIIF images need ``AIC-User-Agent``."""

from __future__ import annotations

from collections.abc import Mapping
from urllib.parse import urlencode

from ui.explorer.models import (
    USER_AGENT, ImageItem, ProviderError, Request, base_headers, load_json, parse_items,
    positive_int, text,
)

ID = "aic"
LABEL = "Art Institute of Chicago"
NEEDS_KEY = False
HOME_URL = "https://www.artic.edu/collection"
CATEGORY_QUERIES = {
    "art": "painting", "nature": "landscape", "animals": "animals", "people": "portrait",
    "architecture": "architecture", "urban": "city", "vintage": "antique",
}
IMAGE_HEADERS = (("AIC-User-Agent", USER_AGENT),)
MAX_IIIF_WIDTH = 3000
# The AIC image server only serves a few fixed widths to anonymous clients: anything else
# (1000, 2000, 6000, "full", "max") is a 403. Measured 2026-12-10 (Fatti #64).
IIIF_WIDTHS = (3000, 1686, 843)
_IIIF = "https://www.artic.edu/iiif/2"
_SEARCH = "https://api.artic.edu/api/v1/artworks/search"


def _iiif(image_id: str, width: int) -> str:
    return f"{_IIIF}/{image_id}/full/{width},/0/default.jpg"


def build_search(category, query, page, per_page, credentials: Mapping[str, str]) -> Request:
    # `thumbnail` (not in the plan's field list) carries the original width/height.
    params = {
        "query[term][is_public_domain]": "true",
        "fields": "id,title,artist_display,image_id,thumbnail",
        "page": page, "limit": per_page,
    }
    term = query or CATEGORY_QUERIES.get(category or "", "")
    if term:
        params["q"] = term
    return Request(f"{_SEARCH}?{urlencode(params)}", base_headers(IMAGE_HEADERS))


def _build(raw: dict) -> ImageItem | None:
    image_id = raw.get("image_id")
    thumb = raw.get("thumbnail")
    if not isinstance(image_id, str) or not image_id or "/" in image_id or not isinstance(thumb, dict):
        return None
    width, height = positive_int(thumb.get("width")), positive_int(thumb.get("height"))
    artwork_id = raw["id"]
    if width is None or height is None or not isinstance(artwork_id, int):
        return None
    title = text(raw.get("title")) or "Untitled"
    artist = text(raw.get("artist_display")).split("\n")[0] or "Unknown artist"
    return ImageItem(
        source_id=ID, item_id=str(artwork_id), title=title, author=artist, author_url="",
        page_url=f"https://www.artic.edu/artworks/{artwork_id}", license_name="CC0 (public domain)",
        license_url="https://creativecommons.org/publicdomain/zero/1.0/",
        thumb_url=_iiif(image_id, 400), preview_url=_iiif(image_id, 843),
        full_url=_iiif(image_id, iiif_width(width, MAX_IIIF_WIDTH)), width=width, height=height,
        credit_text=f"{title} — {artist}. Art Institute of Chicago (CC0)",
    )


def parse_search(body: bytes) -> list[ImageItem]:
    data = load_json(body)
    if not isinstance(data, dict):
        raise ProviderError("unexpected response shape")
    return parse_items(data.get("data"), _build)


def iiif_width(original: int, max_side: int) -> int:
    """The largest width the server accepts that fits both the original and ``max_side``."""
    limit = min(original, max_side)
    return next((w for w in IIIF_WIDTHS if w <= limit), IIIF_WIDTHS[-1])


def full_request(item: ImageItem, max_side: int) -> Request:
    image_id = item.full_url.split("/iiif/2/")[1].split("/")[0]
    return Request(_iiif(image_id, iiif_width(item.width, max_side)), base_headers(IMAGE_HEADERS))
