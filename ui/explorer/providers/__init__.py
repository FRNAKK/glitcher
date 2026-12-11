"""Provider registry. Each module is pure (stdlib only): ID, LABEL, NEEDS_KEY, HOME_URL,
CATEGORY_QUERIES, build_search, parse_search, full_request."""

from __future__ import annotations

from types import ModuleType

from ui.explorer.models import Request, base_headers
from ui.explorer.providers import aic, nasa, openverse, pexels, picsum, pixabay, unsplash, wikimedia

# Display order; keyless first.
PROVIDERS: dict[str, ModuleType] = {
    m.ID: m for m in (aic, nasa, wikimedia, picsum, openverse, unsplash, pexels, pixabay)
}


def image_request(provider: ModuleType, url: str) -> Request:
    """A GET for a thumbnail/preview URL of ``provider`` (adds e.g. AIC-User-Agent)."""
    return Request(url, base_headers(getattr(provider, "IMAGE_HEADERS", ())))


def launch_eligible(provider: ModuleType) -> bool:
    """Whether the launch-time ``fetch_featured`` may call it (never anonymous Openverse)."""
    return not getattr(provider, "LAUNCH_NEEDS_KEY", False)
