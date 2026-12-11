"""Wikimedia Commons — no key; User-Agent is mandatory; per-file licence filtering."""

from __future__ import annotations

import html
import re
from collections.abc import Mapping
from urllib.parse import urlencode

from ui.explorer.models import (
    ImageItem, ProviderError, Request, base_headers, https_url, load_json, parse_items,
    positive_int, text,
)

ID = "wikimedia"
LABEL = "Wikimedia Commons"
NEEDS_KEY = False
HOME_URL = "https://commons.wikimedia.org"
CATEGORY_QUERIES = {
    "nature": "landscape", "architecture": "architecture", "people": "portrait",
    "animals": "animal", "space": "astronomy", "textures": "texture", "urban": "street city",
    "technology": "technology", "art": "painting", "vintage": "vintage",
}
FEATURED_QUERY = 'incategory:"Featured pictures on Wikimedia Commons"'
ALLOWED_MIME = ("image/jpeg", "image/png", "image/webp", "image/tiff")
THUMB_WIDTH = 640
_API = "https://commons.wikimedia.org/w/api.php"
_CC = re.compile(r"^CC BY(-SA)? \d(\.\d)?$")
_TAGS = re.compile(r"<[^>]*>")
_HREF = re.compile(r'href="([^"]+)"')


def license_allowed(short_name: str) -> bool:
    """Only CC0, public domain, CC BY and CC BY-SA (any version) — everything else is dropped."""
    name = short_name.strip().upper()
    return bool(
        name.startswith("CC0") or name.startswith("PUBLIC DOMAIN") or name == "PD"
        or name.startswith("PD-") or name.startswith("PD ") or _CC.match(name)
    )


def build_search(category, query, page, per_page, credentials: Mapping[str, str]) -> Request:
    term = query or CATEGORY_QUERIES.get(category or "") or ""
    search = f"{term} filetype:bitmap" if term else f"{FEATURED_QUERY} filetype:bitmap"
    params = {
        "action": "query", "format": "json", "generator": "search", "gsrnamespace": 6,
        "gsrsearch": search, "gsrlimit": per_page, "gsroffset": (page - 1) * per_page,
        "prop": "imageinfo", "iiprop": "url|size|mime|extmetadata", "iiurlwidth": THUMB_WIDTH,
    }
    return Request(f"{_API}?{urlencode(params)}", base_headers())


def _meta(extmetadata: dict, key: str) -> str:
    entry = extmetadata.get(key)
    return entry.get("value", "") if isinstance(entry, dict) and isinstance(entry.get("value"), str) else ""


def _artist(html_value: str) -> tuple[str, str]:
    href = _HREF.search(html_value)
    url = href.group(1) if href else ""
    if url.startswith("//"):
        url = "https:" + url
    return html.unescape(_TAGS.sub("", html_value)).strip()[:200], https_url(url) or ""


def _build(raw: dict) -> ImageItem | None:
    info = raw["imageinfo"][0]
    meta = info["extmetadata"]
    license_name = _meta(meta, "LicenseShortName")
    if not license_allowed(license_name) or info.get("mime") not in ALLOWED_MIME:
        return None
    full, thumb, page_url = https_url(info.get("url")), https_url(info.get("thumburl")), https_url(info.get("descriptionurl"))
    width, height = positive_int(info.get("width")), positive_int(info.get("height"))
    page_id = raw["pageid"]
    if not (full and thumb and page_url and width and height) or not isinstance(page_id, int):
        return None
    author, author_url = _artist(_meta(meta, "Artist"))
    author = author or "Unknown author"
    title = text(_meta(meta, "ObjectName")) or text(raw.get("title")).removeprefix("File:")
    credit = f"{title} — {author} / Wikimedia Commons, {license_name}"
    return ImageItem(
        source_id=ID, item_id=str(page_id), title=title, author=author, author_url=author_url,
        page_url=page_url, license_name=license_name,
        license_url=https_url(_meta(meta, "LicenseUrl")) or "", thumb_url=thumb, preview_url=thumb,
        full_url=full, width=width, height=height, credit_text=credit,
    )


def parse_search(body: bytes) -> list[ImageItem]:
    data = load_json(body)
    try:
        pages = data["query"]["pages"]
    except (KeyError, TypeError):
        # A search with no hits has no "query" key at all: that is an empty page, not an error.
        if isinstance(data, dict) and "query" not in data and "error" not in data:
            return []
        raise ProviderError("unexpected response shape") from None
    if not isinstance(pages, dict):
        raise ProviderError("unexpected response shape")
    ordered = sorted((p for p in pages.values() if isinstance(p, dict)), key=lambda p: p.get("index", 0) if isinstance(p.get("index"), int) else 0)
    return parse_items(ordered, _build)


def full_request(item: ImageItem, max_side: int) -> Request:
    return Request(item.full_url, base_headers())
