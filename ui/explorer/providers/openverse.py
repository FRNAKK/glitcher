"""Openverse — optional client credentials. Anonymous is 5 requests/hour and ~6-11 s per call
(measured), so the service never uses it at launch without credentials (``LAUNCH_NEEDS_KEY``)."""

from __future__ import annotations

from collections.abc import Mapping
from urllib.parse import urlencode

from ui.explorer.models import (
    ImageItem, ProviderError, Request, base_headers, https_url, load_json, parse_items,
    positive_int, safe_id, text,
)

ID = "openverse"
LABEL = "Openverse"
NEEDS_KEY = False  # works anonymously, just badly
LAUNCH_NEEDS_KEY = True
HOME_URL = "https://openverse.org"
CATEGORY_QUERIES = {
    "nature": "nature", "architecture": "architecture", "people": "people", "animals": "animals",
    "space": "space", "textures": "texture", "urban": "city", "technology": "technology",
    "art": "painting", "vintage": "vintage",
}
_API = "https://api.openverse.org/v1/images/"
_TOKEN_URL = "https://api.openverse.org/v1/auth_tokens/token/"
_LICENSE_NAMES = {"cc0": "CC0", "pdm": "Public Domain Mark"}


def build_search(category, query, page, per_page, credentials: Mapping[str, str]) -> Request:
    params = {
        "q": query or CATEGORY_QUERIES.get(category or "", "photo"),
        "license_type": "commercial",
        "mature": "true" if credentials.get("safe_search") == "0" else "false", "page": page, "page_size": per_page,
    }
    extra = ()
    if credentials.get("token"):
        extra = (("Authorization", f"Bearer {credentials['token']}"),)
    return Request(f"{_API}?{urlencode(params)}", base_headers(extra))


def token_request(client_id: str, client_secret: str) -> Request:
    body = urlencode(
        {"grant_type": "client_credentials", "client_id": client_id, "client_secret": client_secret}
    ).encode()
    return Request(
        _TOKEN_URL, base_headers((("Content-Type", "application/x-www-form-urlencoded"),)), body
    )


def parse_token(body: bytes) -> tuple[str, int]:
    """``(access_token, seconds_valid)``."""
    data = load_json(body)
    if not isinstance(data, dict) or not isinstance(data.get("access_token"), str):
        raise ProviderError("unexpected token response")
    return data["access_token"], positive_int(data.get("expires_in")) or 3600


def _license_name(code: str, version: object) -> str:
    if code in _LICENSE_NAMES:
        return _LICENSE_NAMES[code]
    suffix = f" {version}" if isinstance(version, str) and version else ""
    return f"CC {code.upper()}{suffix}"


def _build(raw: dict) -> ImageItem | None:
    item_id = raw["id"]
    full, page_url = https_url(raw.get("url")), https_url(raw.get("foreign_landing_url"))
    thumb = https_url(raw.get("thumbnail")) or full
    code = raw.get("license")
    if not (isinstance(item_id, str) and safe_id(item_id) == item_id and full and page_url and thumb):
        return None
    if not isinstance(code, str) or not code:
        return None
    name = _license_name(code, raw.get("license_version"))
    title = text(raw.get("title")) or "Untitled"
    author = text(raw.get("creator")) or "Unknown"
    credit = text(raw.get("attribution"), 500) or f"\"{title}\" by {author}, {name}"
    return ImageItem(
        source_id=ID, item_id=item_id, title=title, author=author,
        author_url=https_url(raw.get("creator_url")) or "", page_url=page_url, license_name=name,
        license_url=https_url(raw.get("license_url")) or "", thumb_url=thumb, preview_url=thumb,
        full_url=full, width=positive_int(raw.get("width")) or 0,
        height=positive_int(raw.get("height")) or 0, credit_text=credit,
    )


def parse_search(body: bytes) -> list[ImageItem]:
    data = load_json(body)
    if not isinstance(data, dict):
        raise ProviderError("unexpected response shape")
    return parse_items(data.get("results"), _build)


def full_request(item: ImageItem, max_side: int) -> Request:
    return Request(item.full_url, base_headers())
