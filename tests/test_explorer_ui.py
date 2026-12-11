"""Pure parts of the explorer UI (no QApplication needed)."""

from ui.explorer.page import has_credentials, needs_credentials, source_status

NO_KEYS = {k: "" for k in ("unsplash", "pexels", "pixabay", "openverse_client_id", "openverse_client_secret")}


def test_status_order():
    assert source_status(False, True, False, True, 99)[0] == "off"
    assert source_status(True, True, False, True, 99)[0] == "key"
    assert source_status(True, False, True, True, 600, now=0)[0] == "limit"
    assert source_status(True, False, True, True, 0)[0] == "offline"
    assert source_status(True, False, True, False, 0) == ("ok", "Ready")


def test_credentials():
    assert needs_credentials("unsplash") and not needs_credentials("aic")
    assert has_credentials("aic", NO_KEYS) and not has_credentials("pexels", NO_KEYS)
    assert has_credentials("pexels", {**NO_KEYS, "pexels": "k"})
    assert not has_credentials("openverse", {**NO_KEYS, "openverse_client_id": "x"})
