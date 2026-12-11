"""ExplorerService behaviour that needs no network: cache hits, gating, verification, safety."""

from __future__ import annotations

import io
import json
import time
from pathlib import Path

import pytest
from PIL import Image

from ui import settings
from ui.explorer import service as svc
from ui.explorer.cache import ExplorerCache, response_key
from ui.explorer.models import ImageItem
from ui.explorer.providers import aic

FIX = Path(__file__).parent / "fixtures" / "explorer"


@pytest.fixture(autouse=True)
def keys_file(tmp_path, monkeypatch):
    """Never read the real ~/.image_glitcher/explorer_keys.json; tests write this one instead."""
    path = tmp_path / "keys.json"
    monkeypatch.setenv("IMAGE_GLITCHER_KEYS_FILE", str(path))
    return path


def png_bytes(size=(8, 6)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, (200, 30, 30)).save(buf, "PNG")
    return buf.getvalue()


def make_service(tmp_path, **overrides):
    values = {s.key: s.default for s in settings.SETTINGS if s.kind != "action"}
    values.update(overrides)
    cache = ExplorerCache(tmp_path / "cache")
    return svc.ExplorerService(get_setting=values.__getitem__, cache=cache), cache


def pump(qapp, cond, timeout=10.0):
    end = time.time() + timeout
    while not cond() and time.time() < end:
        qapp.processEvents()
        time.sleep(0.005)
    return cond()


def test_verify_image_accepts_png_and_rejects_garbage_and_bombs(monkeypatch):
    assert svc.verify_image(png_bytes()) == ("PNG", 8, 6)
    with pytest.raises(ValueError):
        svc.verify_image(b"<html>not an image</html>")
    monkeypatch.setattr(svc, "MAX_PIXELS", 10)
    with pytest.raises(ValueError):
        svc.verify_image(png_bytes())


def test_source_gating_by_enable_and_key(qapp, tmp_path, keys_file):
    service, _ = make_service(tmp_path, **{"explorer/enable_nasa": False})
    ready = service.ready_sources()
    assert "aic" in ready and "nasa" not in ready
    assert not {"unsplash", "pexels", "pixabay"} & set(ready)  # keyed sources need the user's key
    assert "openverse" not in ready  # off by default
    keys_file.write_text(json.dumps({"pexels": " k "}))
    keyed, _ = make_service(tmp_path)
    assert "pexels" in keyed.ready_sources() and "unsplash" not in keyed.ready_sources()
    assert keyed._credentials("pexels")["key"] == "k"
    off, _ = make_service(tmp_path, **{"explorer/enable_pexels": False})
    assert "pexels" not in off.ready_sources()  # a key alone is not enough: the toggle must be on


def test_fetch_featured_never_calls_anonymous_openverse(qapp, tmp_path, keys_file):
    service, _ = make_service(tmp_path, **{"explorer/enable_openverse": True})
    calls = []
    service.search = lambda source, *a, **k: calls.append(source)
    service.fetch_featured()
    assert "openverse" not in calls and "aic" in calls
    keys_file.write_text(json.dumps({"openverse_client_id": "i", "openverse_client_secret": "s"}))
    with_creds, _ = make_service(tmp_path, **{"explorer/enable_openverse": True})
    calls.clear()
    with_creds.search = lambda source, *a, **k: calls.append(source)
    with_creds.fetch_featured()
    assert "openverse" in calls


def test_search_served_from_cache_without_network(qapp, tmp_path):
    service, cache = make_service(tmp_path)
    cache.put_response(response_key("aic", "art", None, 1), (FIX / "aic_search.json").read_bytes())
    got = []
    service.itemsReady.connect(lambda source, key, items: got.append((source, key, items)))
    service.search("aic", "art", None, 1)
    assert pump(qapp, lambda: got)
    source, key, items = got[0]
    assert source == "aic" and key == svc.result_key("aic", "art", None, 1) and len(items) == 3


def test_min_width_filters_but_keeps_unknown_sizes(qapp, tmp_path):
    service, cache = make_service(tmp_path, **{"explorer/min_width": 3000})
    body = json.loads((FIX / "aic_search.json").read_bytes())
    widths = [i["thumbnail"]["width"] for i in body["data"]]
    cache.put_response(response_key("aic", None, None, 1), json.dumps(body).encode())
    got = []
    service.itemsReady.connect(lambda s, k, items: got.append(items))
    service.search("aic")
    assert pump(qapp, lambda: got)
    assert len(got[0]) == sum(w >= 3000 for w in widths)
    nasa_cache = json.loads((FIX / "nasa_search.json").read_bytes())
    cache.put_response(response_key("nasa", None, None, 1), json.dumps(nasa_cache).encode())
    got.clear()
    service.search("nasa")
    assert pump(qapp, lambda: got) and len(got[0]) == 3  # NASA reports no size: never filtered out


def test_keyed_source_without_key_fails_with_a_clear_message(qapp, tmp_path, keys_file):
    service, _ = make_service(tmp_path)
    errors = []
    service.failed.connect(lambda source, message: errors.append((source, message)))
    service.search("unsplash")
    assert errors and errors[0][0] == "unsplash" and "key" in errors[0][1].lower() \
        and str(keys_file) in errors[0][1] and "Settings" not in errors[0][1]


def test_garbage_cached_response_reports_failure_not_exception(qapp, tmp_path):
    service, cache = make_service(tmp_path)
    cache.put_response(response_key("picsum", None, None, 1), b"<html>")
    errors = []
    service.failed.connect(lambda s, m: errors.append(m))
    service.search("picsum")
    assert pump(qapp, lambda: errors)


def test_existing_download_is_reused(qapp, tmp_path):
    service, cache = make_service(tmp_path)
    item = aic.parse_search((FIX / "aic_search.json").read_bytes())[0]
    path = cache.save_download(item, png_bytes(), "png")
    done = []
    service.downloadFinished.connect(lambda key, p: done.append((key, p)))
    service.download(item)
    assert pump(qapp, lambda: done) and done[0] == (item.key, str(path))


def test_cached_thumb_is_decoded_in_worker_and_emitted(qapp, tmp_path):
    service, cache = make_service(tmp_path)
    item = aic.parse_search((FIX / "aic_search.json").read_bytes())[0]
    cache.put_thumb(item, png_bytes((20, 10)))
    got = []
    service.thumbReady.connect(lambda key, image: got.append((key, image.width(), image.height())))
    service.request_thumb(item)
    assert pump(qapp, lambda: got) and got[0] == (item.key, 20, 10)


def test_corrupt_cached_thumb_is_dropped_silently(qapp, tmp_path):
    service, cache = make_service(tmp_path)
    item = aic.parse_search((FIX / "aic_search.json").read_bytes())[0]
    cache.put_thumb(item, b"definitely not an image")
    got, errors = [], []
    service.thumbReady.connect(lambda *a: got.append(a))
    service.failed.connect(lambda *a: errors.append(a))
    service.request_thumb(item)
    pump(qapp, lambda: False, timeout=0.3)
    assert not got and not errors and f"thumb:{item.key}" not in service._inflight


def test_non_https_is_refused_without_a_request(qapp, tmp_path):
    service, _ = make_service(tmp_path)
    results = []
    job = svc._Job("api", "aic", svc.Request("http://example.com/x"), 10,
                   on_done=lambda *r: results.append(r))
    service._start(job)
    assert results == [(0, {}, b"", "refused a non-HTTPS URL")] and service._active == 0


def test_rate_limited_api_job_fails_fast(qapp, tmp_path):
    service, _ = make_service(tmp_path)
    service._limiter.record_response("aic", 429)
    results = []
    service._enqueue(svc._Job("api", "aic", svc.Request("https://api.artic.edu/x"), 10,
                              on_done=lambda *r: results.append(r)))
    assert results and "rate limited" in results[0][3] and service._active == 0


def test_error_messages_never_contain_a_key(qapp, tmp_path):
    service, _ = make_service(tmp_path)
    message = service._friendly("pixabay", "bad url https://pixabay.com/api/?key=TOPSECRET&q=x")
    assert "TOPSECRET" not in message


def test_unavailable_messages_distinguish_disabled_missing_key_and_broken_file(qapp, tmp_path, keys_file):
    service, _ = make_service(tmp_path, **{"explorer/enable_pexels": False})
    errors = []
    service.failed.connect(lambda source, message: errors.append(message))
    service.search("pexels")
    assert "disabled in Settings" in errors[-1] and "key" not in errors[-1].lower()
    service.search("unsplash")
    assert "needs an API key" in errors[-1] and str(keys_file) in errors[-1]
    keys_file.write_text("{\n oops")
    service.search("unsplash")
    assert "not valid JSON (line 2)" in errors[-1] and str(keys_file) in errors[-1]


def test_access_refused_only_mentions_the_key_for_keyed_sources(qapp, tmp_path):
    service, _ = make_service(tmp_path)
    assert "key" not in service._friendly("aic", "HTTP 403").lower()
    assert "key" in service._friendly("pexels", "HTTP 401").lower()


def test_openverse_token_is_dropped_when_credentials_change(qapp, tmp_path, keys_file):
    keys_file.write_text(json.dumps({"openverse_client_id": "i", "openverse_client_secret": "s"}))
    service, _ = make_service(tmp_path, **{"explorer/enable_openverse": True})
    service._token = ("tok", time.time() + 600, ("i", "s"))
    assert service._credentials("openverse")["token"] == "tok"
    keys_file.write_text(json.dumps({"openverse_client_id": "i", "openverse_client_secret": "other"}))
    assert "token" not in service._credentials("openverse")


def test_item_key_and_unknown_source(qapp, tmp_path):
    service, _ = make_service(tmp_path)
    errors = []
    service.failed.connect(lambda s, m: errors.append(s))
    service.search("nonexistent")
    assert errors == ["nonexistent"]
    assert ImageItem("aic", "1", "", "", "", "", "", "", "", "", "", 1, 1, "").key == "aic:1"


def test_cancelled_download_is_silent_and_a_failure_names_its_item(qapp, tmp_path):
    service, _ = make_service(tmp_path)
    item = aic.parse_search((FIX / "aic_search.json").read_bytes())[0]
    failures, other = [], []
    service.downloadFailed.connect(lambda key, message: failures.append((key, message)))
    service.failed.connect(lambda *a: other.append(a))
    service._inflight.add(f"download:{item.key}")
    service._download_done(item, f"download:{item.key}", None, "cancelled")
    assert failures == [] and other == []
    service._inflight.add(f"download:{item.key}")
    service._download_done(item, f"download:{item.key}", None, "HTTP 500")
    assert failures and failures[0][0] == item.key and failures[0][1].startswith("Download failed") and other == []


def test_cancel_download_drops_queued_jobs(qapp, tmp_path):
    service, _ = make_service(tmp_path)
    item = aic.parse_search((FIX / "aic_search.json").read_bytes())[0]
    tag = f"download:{item.key}"
    service._active = svc.MAX_CONCURRENT  # everything stays queued
    service._enqueue(svc._Job("image", "aic", svc.Request("https://x.example/a"), 10, on_done=lambda *a: None, tag=tag))
    service._enqueue(svc._Job("image", "aic", svc.Request("https://x.example/b"), 10, on_done=lambda *a: None, tag="other"))
    service._inflight.add(tag)
    service.cancel_download(item)
    assert [j.tag for j in service._queue] == ["other"] and tag not in service._inflight


def test_download_finishing_after_cancel_is_silent(qapp, tmp_path):
    service, _ = make_service(tmp_path)
    item = aic.parse_search((FIX / "aic_search.json").read_bytes())[0]
    events = []
    service.downloadFinished.connect(lambda *a: events.append(("done", a)))
    service.downloadFailed.connect(lambda *a: events.append(("failed", a)))
    pings = []
    service.ping_download = lambda it: pings.append(it)
    tag = f"download:{item.key}"
    service._inflight.add(tag)
    service.cancel_download(item)  # a job already in the thread pool completes afterwards:
    service._download_done(item, tag, str(tmp_path / "x.png"), None)
    service._download_done(item, tag, None, "HTTP 500")
    assert events == [] and pings == []
