"""Unsplash — needs the user's own Access Key (BYOK). Terms: hotlink the returned URLs, ping
``download_location`` when the user uses a photo, credit with utm parameters."""

from __future__ import annotations

from collections.abc import Mapping
from urllib.parse import urlencode

from ui.explorer.models import (
    ImageItem, ProviderError, Request, base_headers, https_url, load_json, parse_items,
    positive_int, safe_id, text, with_query,
)

ID = "unsplash"
LABEL = "Unsplash"
NEEDS_KEY = True
HOME_URL = "https://unsplash.com"
CATEGORY_QUERIES = {
    "nature": "nature", "architecture": "architecture", "people": "people", "animals": "animals",
    "space": "space", "textures": "texture abstract", "urban": "street city",
    "technology": "technology", "art": "art", "vintage": "vintage",
}
UTM = {"utm_source": "image_glitcher", "utm_medium": "referral"}
_API = "https://api.unsplash.com"
_LICENSE_URL = "https://unsplash.com/license"


def _auth(credentials: Mapping[str, str]) -> tuple[tuple[str, str], ...]:
    key = credentials.get("key", "")
    if not key:
        raise ProviderError("an Unsplash Access Key is required")
    return (("Authorization", f"Client-ID {key}"), ("Accept-Version", "v1"))


def build_search(category, query, page, per_page, credentials: Mapping[str, str]) -> Request:
    headers = base_headers(_auth(credentials))
    term = query or CATEGORY_QUERIES.get(category or "")
    if term:
        params = {"query": term, "page": page, "per_page": per_page,
                  "content_filter": "low" if credentials.get("safe_search") == "0" else "high"}
        return Request(f"{_API}/search/photos?{urlencode(params)}", headers)
    params = {"order_by": "popular", "page": page, "per_page": per_page}
    return Request(f"{_API}/photos?{urlencode(params)}", headers)


def _build(raw: dict) -> ImageItem | None:
    item_id = raw["id"]
    urls, links, user = raw["urls"], raw["links"], raw["user"]
    raw_url, thumb, preview = https_url(urls.get("raw")), https_url(urls.get("small")), https_url(urls.get("regular"))
    page, ping = https_url(links.get("html")), https_url(links.get("download_location"))
    width, height = positive_int(raw.get("width")), positive_int(raw.get("height"))
    if not (isinstance(item_id, str) and safe_id(item_id) == item_id and raw_url and thumb and preview
            and page and ping and width and height):
        return None
    author = text(user.get("name")) or "Unknown"
    profile = https_url(user.get("links", {}).get("html")) or ""
    author_url = with_query(profile, **UTM) if profile else ""
    return ImageItem(
        source_id=ID, item_id=item_id, title=text(raw.get("description") or raw.get("alt_description")) or "Untitled",
        author=author, author_url=author_url, page_url=with_query(page, **UTM),
        license_name="Unsplash License", license_url=_LICENSE_URL, thumb_url=thumb,
        preview_url=preview, full_url=raw_url, width=width, height=height,
        credit_text=f"Photo by {author} on Unsplash", download_ping_url=ping, persist_thumbs=False,
    )


def parse_search(body: bytes) -> list[ImageItem]:
    data = load_json(body)
    results = data.get("results") if isinstance(data, dict) else data  # search vs /photos
    return parse_items(results, _build)


def full_request(item: ImageItem, max_side: int) -> Request:
    return Request(with_query(item.full_url, w=max_side, fm="jpg", q=90), base_headers())


def ping_request(item: ImageItem, credentials: Mapping[str, str]) -> Request | None:
    """The ``download_location`` call Unsplash requires when the user uses the photo."""
    if not item.download_ping_url:
        return None
    return Request(item.download_ping_url, base_headers(_auth(credentials)))
