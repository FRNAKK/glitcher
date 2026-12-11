"""Provider parsing against recorded (keyless) or schema-built (keyed) fixtures. No network."""

from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from ui.explorer.models import USER_AGENT, ProviderError, headers_text, redact, safe_id
from ui.explorer.providers import (
    PROVIDERS, aic, image_request, nasa, openverse, pexels, picsum, pixabay, unsplash, wikimedia,
)

FIX = Path(__file__).parent / "fixtures" / "explorer"


def load(name: str) -> bytes:
    return (FIX / name).read_bytes()


def headers(req) -> dict[str, str]:
    return dict(req.headers)


def test_user_agent_has_no_personal_data():
    assert USER_AGENT.startswith("ImageGlitcher/") and "@" not in USER_AGENT
    assert "github.com/b4t1st4/image_glitcher" in USER_AGENT


@pytest.mark.parametrize("module,fixture,count", [
    (aic, "aic_search.json", 3), (nasa, "nasa_search.json", 3), (wikimedia, "wikimedia_search.json", 3),
    (picsum, "picsum_list.json", 3), (openverse, "openverse_search.json", 3),
    (unsplash, "unsplash_search.json", 1), (pexels, "pexels_search.json", 1),
    (pixabay, "pixabay_search.json", 1),
])
def test_fixture_parses_to_valid_https_items(module, fixture, count):
    items = module.parse_search(load(fixture))
    assert len(items) == count  # malformed extras in keyed fixtures are skipped
    for it in items:
        assert it.source_id == module.ID and it.item_id and it.credit_text and it.title
        for url in (it.thumb_url, it.preview_url, it.full_url, it.page_url):
            assert url.startswith("https://")
        assert safe_id(it.item_id) == it.item_id


@pytest.mark.parametrize("module", list(PROVIDERS.values()))
def test_non_json_and_wrong_shape_raise_typed_error(module):
    with pytest.raises(ProviderError):
        module.parse_search(b"<html>nope</html>")
    with pytest.raises(ProviderError):
        module.parse_search(b'"a string"')


@pytest.mark.parametrize("module", list(PROVIDERS.values()))
def test_garbage_items_are_skipped_not_raised(module):
    shapes = {
        "aic": {"data": [1, None, {"id": "x"}, {"image_id": "../../etc", "id": 1, "thumbnail": {}}]},
        "nasa": {"collection": {"items": [1, {"data": []}, {"data": [{"nasa_id": "a b"}]}]}},
        "wikimedia": {"query": {"pages": {"1": 5, "2": {"imageinfo": []}}}},
        "picsum": [3, {"id": "x"}, {"id": "1", "width": -1, "height": 2, "url": "https://x"}],
        "openverse": {"results": [None, {"id": "a"}, {"id": "../x", "url": "https://x"}]},
        "unsplash": {"results": [None, {"id": "a"}, {"id": "a", "urls": 5, "links": {}, "user": {}}]},
        "pexels": {"photos": [None, {"id": 1}, {"id": 1, "src": 3}]},
        "pixabay": {"hits": [None, {"id": 1}, {"id": 1, "imageWidth": "big"}]},
    }
    assert module.parse_search(json.dumps(shapes[module.ID]).encode()) == []


def test_aic_header_present_on_search_and_images():
    req = aic.build_search("art", None, 1, 12, {})
    assert headers(req)["AIC-User-Agent"] == USER_AGENT
    assert "is_public_domain%5D=true" in req.url and "q=painting" in req.url
    item = aic.parse_search(load("aic_search.json"))[0]
    assert headers(aic.full_request(item, 2000))["AIC-User-Agent"] == USER_AGENT
    assert headers(image_request(aic, item.thumb_url))["AIC-User-Agent"] == USER_AGENT


def test_aic_full_url_never_upscales():
    item = aic.parse_search(load("aic_search.json"))[0]
    assert "/full/3000,/" in item.full_url
    # Only the widths the AIC server accepts (others are a 403 "access refused").
    assert "/full/843,/" in aic.full_request(item, 1000).url
    assert "/full/1686,/" in aic.full_request(item, 2000).url
    assert "/full/3000,/" in aic.full_request(item, 99999).url
    assert aic.iiif_width(500, 6000) == 843 and aic.iiif_width(2500, 6000) == 1686


def test_nasa_resolves_orig_and_upgrades_to_https():
    assert nasa.resolve_full(load("nasa_asset.json")).endswith("PIA14417~orig.jpg")
    assert nasa.resolve_full(load("nasa_asset.json")).startswith("https://images-assets.nasa.gov/")
    with pytest.raises(ProviderError):
        nasa.resolve_full(json.dumps({"collection": {"items": [{"href": "http://evil.example/a~orig.jpg"}]}}).encode())


def test_wikimedia_license_filter():
    for ok in ("CC BY-SA 4.0", "CC BY 3.0", "CC0 1.0", "Public domain", "PD-USGov-NASA", "CC BY-SA 2.5"):
        assert wikimedia.license_allowed(ok), ok
    for bad in ("CC BY-NC 4.0", "CC BY-ND 2.0", "GFDL", "Fair use", "", "CC BY-NC-SA 3.0", "Copyrighted free use"):
        assert not wikimedia.license_allowed(bad), bad


def test_wikimedia_drops_disallowed_license_and_strips_artist_html():
    data = json.loads(load("wikimedia_search.json"))
    pages = data["query"]["pages"]
    first = next(iter(pages.values()))
    bad = json.loads(json.dumps(first))
    bad["imageinfo"][0]["extmetadata"]["LicenseShortName"]["value"] = "CC BY-NC 4.0"
    bad["pageid"] = 999
    pages["999"] = bad
    items = wikimedia.parse_search(json.dumps(data).encode())
    assert len(items) == 3 and all("<" not in i.author and "<" not in i.credit_text for i in items)
    assert any(i.author_url.startswith("https://commons.wikimedia.org/wiki/User:") for i in items)
    assert all("Wikimedia Commons" in i.credit_text for i in items)


def test_wikimedia_no_hits_is_empty():
    assert wikimedia.parse_search(b'{"batchcomplete": ""}') == []


def test_picsum_full_request_scales_down():
    item = picsum.parse_search(load("picsum_list.json"))[0]
    assert item.full_url.endswith("/5000/3333.jpg")
    assert picsum.full_request(item, 2500).url.endswith("/2500/1666.jpg")
    assert "Unsplash" in item.credit_text


def test_unsplash_requires_key_and_builds_auth_without_logging_it():
    with pytest.raises(ProviderError):
        unsplash.build_search("nature", None, 1, 20, {})
    req = unsplash.build_search("nature", None, 1, 20, {"key": "SECRETKEY"})
    assert headers(req)["Authorization"] == "Client-ID SECRETKEY"
    assert "SECRETKEY" not in repr(req) and "SECRETKEY" not in req.url and "SECRETKEY" not in redact(headers_text(req.headers))
    featured = unsplash.build_search(None, None, 1, 20, {"key": "k"})
    assert "/photos?" in featured.url and "order_by=popular" in featured.url


def test_unsplash_credit_utm_hotlink_and_ping():
    item = unsplash.parse_search(load("unsplash_search.json"))[0]
    assert item.credit_text == "Photo by Jane Doe on Unsplash"
    assert item.persist_thumbs is False
    for url in (item.page_url, item.author_url):
        q = parse_qs(urlsplit(url).query)
        assert q["utm_source"] == ["image_glitcher"] and q["utm_medium"] == ["referral"]
    assert item.download_ping_url.startswith("https://api.unsplash.com/photos/")
    ping = unsplash.ping_request(item, {"key": "k"})
    assert ping.url == item.download_ping_url and headers(ping)["Authorization"] == "Client-ID k"
    full = unsplash.full_request(item, 2000).url
    assert full.startswith("https://images.unsplash.com/photo-1?") and "ixid=FAKE" in full and "w=2000" in full


def test_pexels_credit_and_auth():
    with pytest.raises(ProviderError):
        pexels.build_search(None, None, 1, 20, {})
    req = pexels.build_search(None, None, 1, 20, {"key": "K"})
    assert "/curated" in req.url and headers(req)["Authorization"] == "K"
    item = pexels.parse_search(load("pexels_search.json"))[0]
    assert item.credit_text == "Photo by Joey Farina on Pexels" and item.page_url.startswith("https://www.pexels.com/")
    assert "w=1000" in pexels.full_request(item, 1000).url
    assert pexels.full_request(item, 99999).url == item.full_url


def test_pixabay_key_in_query_only_and_real_resolution_reported():
    with pytest.raises(ProviderError):
        pixabay.build_search("nature", None, 1, 20, {})
    req = pixabay.build_search("architecture", None, 1, 20, {"key": "PIXKEY"})
    assert "category=buildings" in req.url and "safesearch=true" in req.url
    assert "PIXKEY" not in redact(req.url)
    item = pixabay.parse_search(load("pixabay_search.json"))[0]
    assert (item.width, item.height) == (1280, 640)  # largeImageURL is 1280 px, not the 4000 original
    assert item.persist_thumbs is True and item.credit_text == "Image by Josch13 from Pixabay"


def test_openverse_token_flow_and_license_names():
    req = openverse.build_search("nature", None, 1, 20, {})
    assert "Authorization" not in headers(req) and "license_type=commercial" in req.url and "mature=false" in req.url
    assert headers(openverse.build_search("nature", None, 1, 20, {"token": "T"}))["Authorization"] == "Bearer T"
    tok = openverse.token_request("id", "secret")
    assert tok.body and b"grant_type=client_credentials" in tok.body
    assert openverse.parse_token(b'{"access_token": "abc", "expires_in": 43200}') == ("abc", 43200)
    with pytest.raises(ProviderError):
        openverse.parse_token(b"{}")
    item = openverse.parse_search(load("openverse_search.json"))[0]
    assert item.license_name == "CC BY-SA 2.0" and "Mountains" in item.credit_text


def test_openverse_is_not_launch_eligible_anonymously():
    assert openverse.LAUNCH_NEEDS_KEY is True


def test_redact_hides_every_secret_form():
    text = ('https://pixabay.com/api/?key=AAA&q=x Authorization: Client-ID BBB '
            'client_secret=CCC {"access_token": "DDD"} Authorization: Bearer EEE')
    out = redact(text)
    for secret in ("AAA", "BBB", "CCC", "DDD", "EEE"):
        assert secret not in out


def test_categories_each_provider_only_maps_known_ids():
    from ui.explorer.models import CATEGORY_IDS
    for module in PROVIDERS.values():
        assert set(module.CATEGORY_QUERIES) <= set(CATEGORY_IDS)
    assert picsum.CATEGORY_QUERIES == {}
