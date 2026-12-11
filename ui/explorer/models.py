"""Plain data types shared by the explorer providers, cache and service (no Qt, no network)."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from dataclasses import dataclass, field

from glitcher import __version__

REPO_URL = "https://github.com/b4t1st4/image_glitcher"
# Never put an email or any personal data here (user rule, WP6).
USER_AGENT = f"ImageGlitcher/{__version__} ({REPO_URL})"

# (id, label)
CATEGORIES: tuple[tuple[str, str], ...] = (
    ("nature", "Nature"),
    ("architecture", "Architecture"),
    ("people", "People"),
    ("animals", "Animals"),
    ("space", "Space"),
    ("textures", "Textures & Abstract"),
    ("urban", "Urban"),
    ("technology", "Technology"),
    ("art", "Art"),
    ("vintage", "Vintage"),
)
CATEGORY_IDS = tuple(c for c, _ in CATEGORIES)

_SAFE = re.compile(r"[^A-Za-z0-9_-]")


def safe_id(value: object) -> str:
    """A filesystem-safe token from an external id (never from a title)."""
    text = _SAFE.sub("_", str(value))[:80].strip(".")
    return text or "_"


@dataclass(frozen=True)
class ImageItem:
    source_id: str
    item_id: str
    title: str
    author: str
    author_url: str
    page_url: str
    license_name: str
    license_url: str
    thumb_url: str
    preview_url: str
    full_url: str
    width: int
    height: int
    credit_text: str
    download_ping_url: str | None = None
    persist_thumbs: bool = True

    @property
    def key(self) -> str:
        return f"{self.source_id}:{self.item_id}"

    @property
    def file_stem(self) -> str:
        return safe_id(self.item_id)


@dataclass(frozen=True, repr=False)
class Request:
    url: str
    headers: tuple[tuple[str, str], ...] = field(default_factory=tuple)
    body: bytes | None = None  # present = POST (only the Openverse token request)

    def __repr__(self) -> str:  # never leak a key through a log line or a traceback
        return f"Request({redact(self.url)!r}, {redact(headers_text(self.headers))!r})"


class ProviderError(Exception):
    """A response that is not usable at all (not JSON, wrong shape). Bad *items* never raise."""


def base_headers(extra: tuple[tuple[str, str], ...] = ()) -> tuple[tuple[str, str], ...]:
    return (("User-Agent", USER_AGENT), ("Accept", "application/json")) + extra


def https_url(value: object) -> str | None:
    """``value`` if it is an https URL string, else None (HTTP-only links are dropped)."""
    if isinstance(value, str) and value.startswith("https://") and len(value) < 2048:
        return value
    return None


def positive_int(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = int(value)
    return number if number > 0 else None


def text(value: object, limit: int = 300) -> str:
    return value.strip()[:limit] if isinstance(value, str) else ""


_REDACT = re.compile(
    r"(?i)((?:api_?)?key|client_secret|client_id|access_token|authorization)(=|:\s*|\"\s*:\s*\")"
    r"(?:Client-ID |Bearer )?[^&\s\"]+"
)


def redact(value: str) -> str:
    """``value`` with key/secret/Authorization material replaced — use on every logged URL/header."""
    return _REDACT.sub(lambda m: f"{m.group(1)}{m.group(2)}***", value)


def load_json(body: bytes) -> object:
    try:
        return json.loads(body)
    except (ValueError, TypeError) as exc:
        raise ProviderError("response is not JSON") from exc


def parse_items(raws: object, build: Callable[[dict], ImageItem | None]) -> list[ImageItem]:
    """Every well-formed item of ``raws``; a malformed one is dropped, never raised."""
    if not isinstance(raws, list):
        raise ProviderError("unexpected response shape")
    items: list[ImageItem] = []
    for raw in raws:
        if not isinstance(raw, dict):
            continue
        try:
            item = build(raw)
        except (KeyError, TypeError, ValueError, AttributeError, IndexError):
            continue
        if item is not None:
            items.append(item)
    return items


def with_query(url: str, **params: object) -> str:
    """``url`` with ``params`` set (replacing existing ones of the same name)."""
    parts = urlsplit(url)
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    query.update({k: str(v) for k, v in params.items()})
    return urlunsplit(parts._replace(query=urlencode(query)))


def headers_text(headers: tuple[tuple[str, str], ...]) -> str:
    return "; ".join(f"{k}: {v}" for k, v in headers)
