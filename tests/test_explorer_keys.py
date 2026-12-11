"""The API-keys file loader: strict validation, mtime reload, 0600 template, no key in logs."""

from __future__ import annotations

import json
import logging
import os
import stat

import pytest

from ui.explorer import keys

EMPTY = dict.fromkeys(keys.KEY_NAMES, "")


@pytest.fixture
def path(tmp_path, monkeypatch):
    p = tmp_path / "sub" / "keys.json"
    monkeypatch.setenv(keys.ENV_VAR, str(p))
    return p


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    st = path.stat()  # force a distinct mtime so the cache cannot mask a rewrite
    os.utime(path, (st.st_atime, st.st_mtime + write.tick))
    write.tick += 1


write.tick = 1


def test_missing_file_gives_empty_credentials(path):
    assert keys.load_keys() == EMPTY


@pytest.mark.parametrize("text", ["{broken", "[]", '"x"', "null", ""])
def test_broken_or_non_dict_json_gives_empty_credentials(path, text):
    write(path, text)
    assert keys.load_keys() == EMPTY


def test_non_string_values_are_dropped_per_key(path):
    write(path, json.dumps({"unsplash": 123, "pexels": ["a"], "pixabay": None, "openverse_client_id": " ok "}))
    loaded = keys.load_keys()
    assert loaded["unsplash"] == loaded["pexels"] == loaded["pixabay"] == ""
    assert loaded["openverse_client_id"] == "ok"


def test_whitespace_is_stripped_and_unknown_keys_ignored(path):
    write(path, json.dumps({"pexels": "  abc \n", "other": "x"}))
    loaded = keys.load_keys()
    assert loaded["pexels"] == "abc" and "other" not in loaded


def test_returns_a_new_dict_and_reloads_when_mtime_changes(path):
    write(path, json.dumps({"pexels": "one"}))
    first = keys.load_keys()
    first["pexels"] = "mutated"
    assert keys.load_keys()["pexels"] == "one"
    write(path, json.dumps({"pexels": "two"}))
    assert keys.load_keys()["pexels"] == "two"


def test_template_is_created_0600_with_all_keys_and_never_overwritten(path):
    assert keys.ensure_template() == path
    assert json.loads(path.read_text()) == EMPTY
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    path.write_text(json.dumps({"pexels": "mine"}))
    keys.ensure_template()
    assert json.loads(path.read_text()) == {"pexels": "mine"}


def test_loading_never_logs_a_key(path, caplog):
    write(path, json.dumps({"pexels": "TOPSECRET"}))
    with caplog.at_level(logging.DEBUG):
        keys.load_keys()
    assert "TOPSECRET" not in caplog.text


def test_broken_json_reports_line_warns_without_content(path, caplog):
    write(path, '{\n  "pexels": "TOPSECRET",\n  oops\n}')
    with caplog.at_level(logging.WARNING):
        assert keys.load_keys() == EMPTY
    assert keys.last_error() == "the file is not valid JSON (line 3)"
    assert "TOPSECRET" not in caplog.text and "not valid JSON" in caplog.text
    write(path, "[]")
    keys.load_keys()
    assert "JSON object" in keys.last_error()
    write(path, "{}")
    keys.load_keys()
    assert keys.last_error() is None


def test_cache_sees_a_same_mtime_rewrite_of_a_different_size(path):
    write(path, json.dumps({"pexels": "a"}))
    keys.load_keys()
    stamp = path.stat().st_mtime_ns
    path.write_text(json.dumps({"pexels": "longer-value"}))
    os.utime(path, ns=(stamp, stamp))
    assert keys.load_keys()["pexels"] == "longer-value"


def test_read_error_is_not_cached(path, monkeypatch):
    write(path, json.dumps({"pexels": "a"}))
    real = type(path).read_text

    def boom(self, *a, **k):
        raise PermissionError("denied")

    monkeypatch.setattr(type(path), "read_text", boom)
    assert keys.load_keys() == EMPTY
    monkeypatch.setattr(type(path), "read_text", real)
    assert keys.load_keys()["pexels"] == "a"  # same file signature, but nothing was cached


def test_merge_legacy_fills_gaps_never_overwrites(path):
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"pexels": "file-wins", "custom": "kept"}))
    assert keys.merge_legacy({"pexels": "old", "unsplash": " u ", "pixabay": ""})
    assert json.loads(path.read_text()) == {"pexels": "file-wins", "custom": "kept", "unsplash": "u"}
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_merge_legacy_creates_file_and_refuses_a_broken_one(path):
    assert keys.merge_legacy({"pixabay": "p"})
    assert json.loads(path.read_text())["pixabay"] == "p"
    path.write_text("{broken")
    assert keys.merge_legacy({"pexels": "x"}) is False
    assert path.read_text() == "{broken"


def test_settings_startup_move_takes_legacy_keys_out_of_qsettings(path, tmp_path):
    from PySide6.QtCore import QSettings

    from ui import settings
    store = QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat)
    store.setValue("explorer/pexels_key", "old-pexels")
    store.setValue("explorer/openverse_client_id", "cid")
    store.setValue("explorer/min_width", 3000)
    settings.migrate_legacy_keys(store)
    assert keys.load_keys()["pexels"] == "old-pexels" and keys.load_keys()["openverse_client_id"] == "cid"
    assert not store.contains("explorer/pexels_key") and not store.contains("explorer/openverse_client_id")
    assert store.value("explorer/min_width") == 3000


def test_settings_startup_move_keeps_legacy_when_file_unusable(path, tmp_path):
    from PySide6.QtCore import QSettings

    from ui import settings
    path.parent.mkdir(parents=True)
    path.write_text("{broken")
    store = QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat)
    store.setValue("explorer/pexels_key", "old")
    settings.migrate_legacy_keys(store)
    assert store.value("explorer/pexels_key") == "old"
