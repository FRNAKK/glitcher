"""NASA Images — no key. The original file is found through the per-item asset manifest."""

from __future__ import annotations

from collections.abc import Mapping
from urllib.parse import quote, urlencode

from ui.explorer.models import (
    ImageItem, ProviderError, Request, base_headers, https_url, load_json, parse_items, safe_id,
    text,
)

ID = "nasa"
LABEL = "NASA Images"
NEEDS_KEY = False
HOME_URL = "https://images.nasa.gov"
CATEGORY_QUERIES = {
    "space": "galaxy", "nature": "earth from space", "technology": "rocket launch",
    "people": "astronaut", "urban": "city lights", "vintage": "apollo", "architecture": "space station",
    "textures": "nebula",
}
FEATURED_QUERY = "hubble"
_SEARCH = "https://images-api.nasa.gov/search"
_ASSET = "https://images-api.nasa.gov/asset/"
_ASSETS_HOST = "https://images-assets.nasa.gov/"
_LICENSE_URL = "https://www.nasa.gov/nasa-brand-center/images-and-media/"


def build_search(category, query, page, per_page, credentials: Mapping[str, str]) -> Request:
    term = query or CATEGORY_QUERIES.get(category or "", FEATURED_QUERY)
    params = {"media_type": "image", "q": term, "page": page, "page_size": per_page}
    return Request(f"{_SEARCH}?{urlencode(params)}", base_headers())


def _build(raw: dict) -> ImageItem | None:
    data = raw["data"][0]
    nasa_id = data["nasa_id"]
    if data.get("media_type") != "image" or not isinstance(nasa_id, str) or safe_id(nasa_id) != nasa_id:
        return None
    thumb = preview = None
    for link in raw.get("links", []):
        href = https_url(link.get("href"))
        rel = link.get("rel")
        if href and rel == "preview":
            thumb = href
        elif href and rel == "alternate" and "~medium" in href:
            preview = href
    if thumb is None:
        return None
    title = text(data.get("title")) or nasa_id
    author = text(data.get("secondary_creator")) or text(data.get("center")) or "NASA"
    return ImageItem(
        source_id=ID, item_id=nasa_id, title=title, author=author, author_url="",
        page_url=f"https://images.nasa.gov/details/{quote(nasa_id)}", license_name="NASA media",
        license_url=_LICENSE_URL, thumb_url=thumb, preview_url=preview or thumb,
        full_url=_ASSET + quote(nasa_id),  # a manifest: resolve_full() picks the real file
        width=0, height=0,  # not in search results: unknown until downloaded
        credit_text=f"{title} — {author}, NASA. NASA media is not an endorsement.",
    )


def parse_search(body: bytes) -> list[ImageItem]:
    data = load_json(body)
    try:
        items = data["collection"]["items"]
    except (KeyError, TypeError) as exc:
        raise ProviderError("unexpected response shape") from exc
    return parse_items(items, _build)


def full_request(item: ImageItem, max_side: int) -> Request:
    return Request(item.full_url, base_headers())


def resolve_full(body: bytes) -> str:
    """The best downloadable file in an asset manifest: ``~orig`` jpg/png, else the largest
    smaller rendition. Raises ProviderError when there is none."""
    data = load_json(body)
    try:
        hrefs = [i["href"] for i in data["collection"]["items"]]
    except (KeyError, TypeError) as exc:
        raise ProviderError("unexpected asset manifest") from exc
    urls = [u.replace("http://", "https://", 1) if isinstance(u, str) else "" for u in hrefs]
    urls = [u for u in urls if u.startswith(_ASSETS_HOST) and u.lower().endswith((".jpg", ".jpeg", ".png"))]
    for tag in ("~orig", "~large", "~medium"):
        for url in urls:
            if tag in url:
                return url
    raise ProviderError("no downloadable image in the asset manifest")
