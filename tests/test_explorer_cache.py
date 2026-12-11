"""Explorer disk cache and rate limiter. No network, no sleeping (injected clocks)."""

from __future__ import annotations

import json

from ui.explorer.cache import ExplorerCache, response_key
from ui.explorer.models import ImageItem
from ui.explorer.ratelimit import BUDGETS, RateLimiter


class Clock:
    def __init__(self, now: float = 1_800_000_000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


def item(item_id: str = "42", source: str = "aic", credit: str = "Credit") -> ImageItem:
    return ImageItem(source, item_id, "T", "A", "", "https://x/p", "CC0", "", "https://x/t", "https://x/v",
                     "https://x/f", 100, 100, credit)


# ----------------------------------------------------------------- cache


def test_response_ttl(tmp_path):
    clock = Clock()
    cache = ExplorerCache(tmp_path, clock=clock)
    key = response_key("aic", "art", None, 1)
    assert cache.get_response(key, 6) is None
    cache.put_response(key, b'{"a": "\xc3\xa9"}')
    assert cache.get_response(key, 6) == b'{"a": "\xc3\xa9"}'
    clock.now += 5 * 3600
    assert cache.get_response(key, 6) is not None
    clock.now += 2 * 3600
    assert cache.get_response(key, 6) is None  # expired after 7 h at a 6 h TTL
    assert cache.get_response(key, 24) is not None  # but fine under Pixabay's 24 h minimum


def test_responses_are_keyed_by_source_category_query_page(tmp_path):
    cache = ExplorerCache(tmp_path)
    cache.put_response(response_key("aic", "art", None, 1), b"1")
    assert cache.get_response(response_key("aic", "art", None, 2), 6) is None
    assert cache.get_response(response_key("aic", "nature", None, 1), 6) is None
    assert cache.get_response(response_key("nasa", "art", None, 1), 6) is None


def test_corrupt_response_is_ignored_and_removed(tmp_path):
    cache = ExplorerCache(tmp_path)
    key = response_key("aic", None, None, 1)
    cache.put_response(key, b"{}")
    path = cache._response_path(key)
    path.write_text("not json {{{")
    assert cache.get_response(key, 6) is None and not path.exists()
    path.write_text(json.dumps({"saved_at": "nan?", "body": 5}))
    assert cache.get_response(key, 6) is None


def test_thumb_lru_evicts_least_recently_used(tmp_path):
    clock = Clock()
    cache = ExplorerCache(tmp_path, thumb_limit_mb=1, clock=clock)
    blob = b"x" * 400_000
    for name in ("a", "b"):
        clock.now += 10
        cache.put_thumb(item(name), blob)
    clock.now += 10
    assert cache.get_thumb(item("a")) == blob  # touch a: b is now the oldest
    clock.now += 10
    cache.put_thumb(item("c"), blob)  # 1.2 MB > 1 MB cap
    assert cache.get_thumb(item("b")) is None
    assert cache.get_thumb(item("a")) == blob and cache.get_thumb(item("c")) == blob


def test_download_names_come_from_ids_not_titles_and_credit_is_recorded(tmp_path):
    cache = ExplorerCache(tmp_path)
    evil = ImageItem("aic", "../../etc/passwd", "../../../evil", "A", "", "https://x/p", "CC0", "", "https://x/t",
                     "https://x/v", "https://x/f", 1, 1, "Evil credit")
    path = cache.save_download(evil, b"data", "jpg")
    assert path.parent == tmp_path / "downloads" / "aic" and path.is_file()
    assert ".." not in path.name and "/" not in path.name
    assert cache.credits() == {str(path): "Evil credit"}
    assert cache.find_download(evil) == path
    other = cache.save_download(item("7", credit="Second"), b"d", "png")
    assert cache.credits()[str(other)] == "Second" and str(path) in cache.credits()


def test_no_tmp_files_left_after_writes(tmp_path):
    cache = ExplorerCache(tmp_path)
    cache.put_thumb(item(), b"abc")
    cache.save_download(item(), b"abc", "jpg")
    assert not list(tmp_path.rglob("*.tmp"))


def test_clear_keeps_downloads(tmp_path):
    cache = ExplorerCache(tmp_path)
    cache.put_thumb(item(), b"abc")
    cache.put_response(response_key("aic", None, None, 1), b"{}")
    path = cache.save_download(item(), b"img", "jpg")
    assert cache.clear() == 2
    assert cache.get_thumb(item()) is None and path.is_file()


# ----------------------------------------------------------- rate limiter


def test_budget_blocks_then_recovers():
    clock = Clock()
    limiter = RateLimiter(clock=clock)
    limit, window = BUDGETS["openverse"]
    for _ in range(limit):
        assert limiter.can_request("openverse")
        limiter.record_request("openverse")
    assert not limiter.can_request("openverse")
    assert 0 < limiter.wait_seconds("openverse") <= window
    clock.now += window + 1
    assert limiter.can_request("openverse")
    assert limiter.can_request("aic")  # budgets are per source


def test_headers_override_budget():
    clock = Clock()
    limiter = RateLimiter(clock=clock)
    limiter.record_request("pexels")
    limiter.record_response("pexels", 200, {"X-Ratelimit-Remaining": "0", "X-Ratelimit-Reset": str(int(clock.now) + 120)})
    assert 100 < limiter.wait_seconds("pexels") <= 120
    clock.now += 121
    assert limiter.can_request("pexels")
    limiter.record_response("pixabay", 200, {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "30"})  # relative
    assert 25 < limiter.wait_seconds("pixabay") <= 30
    limiter.record_response("openverse", 200, {"X-RateLimit-Available-anon_burst": "0"})
    assert limiter._get("openverse").remaining == 0


def test_exponential_backoff_and_reset():
    clock = Clock()
    limiter = RateLimiter(clock=clock)
    waits = []
    for _ in range(3):
        limiter.record_response("unsplash", 429)
        waits.append(round(limiter.wait_seconds("unsplash")))
    assert waits == [10, 20, 40]
    limiter.record_response("unsplash", 503)
    assert round(limiter.wait_seconds("unsplash")) == 80
    limiter.record_response("unsplash", 200)
    assert limiter.can_request("unsplash")
    limiter.record_response("unsplash", 429, {"Retry-After": "300"})
    assert round(limiter.wait_seconds("unsplash")) == 300


def test_4xx_other_than_429_does_not_back_off():
    limiter = RateLimiter(clock=Clock())
    limiter.record_response("aic", 404)
    assert limiter.can_request("aic")


def test_not_before_persists():
    clock = Clock()
    first = RateLimiter(clock=clock)
    first.record_response("aic", 429)
    saved = json.loads(json.dumps(first.to_dict()))
    second = RateLimiter(saved, clock=clock)
    assert not second.can_request("aic")
    clock.now += 11
    assert second.can_request("aic")
    assert RateLimiter({"x": "junk", "y": {"not_before": "no"}}, clock=clock).can_request("x")


# --------------------------------------------------------------- settings


def test_every_provider_has_enable_row_and_no_key_lives_in_settings():
    from ui.explorer.providers import PROVIDERS
    from ui.settings import BY_KEY
    for source, module in PROVIDERS.items():
        assert BY_KEY[f"explorer/enable_{source}"].kind == "bool"
        assert f"explorer/{source}_key" not in BY_KEY
    assert not [k for k in BY_KEY if k.startswith("explorer/openverse_client")]
    assert all(BY_KEY[f"explorer/enable_{s}"].default for s in ("unsplash", "pexels", "pixabay"))
    assert BY_KEY["explorer/open_keys_file"].kind == "action"
    assert BY_KEY["explorer/clear_cache"].kind == "action"
    assert BY_KEY["explorer/min_width"].default == 2000 and BY_KEY["explorer/cache_mb"].default == 300
