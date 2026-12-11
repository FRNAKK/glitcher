"""API credentials for the keyed image sources, read from a user-owned JSON file (no Qt).

Never stored in QSettings. A missing or malformed file simply means "no credentials"; values
are never logged. ``last_error()`` says why the file was rejected, without quoting its content.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path

log = logging.getLogger("ui.explorer")

ENV_VAR = "IMAGE_GLITCHER_KEYS_FILE"
KEY_NAMES = ("unsplash", "pexels", "pixabay", "openverse_client_id", "openverse_client_secret")
# QSettings keys used before the file existed -> name in the file (migrated once, then removed).
LEGACY_SETTINGS = {
    "explorer/unsplash_key": "unsplash",
    "explorer/pexels_key": "pexels",
    "explorer/pixabay_key": "pixabay",
    "explorer/openverse_client_id": "openverse_client_id",
    "explorer/openverse_client_secret": "openverse_client_secret",
}

_Signature = tuple[Path, int, int, int]  # path, st_mtime_ns, st_size, st_ino
_cache: tuple[_Signature, dict[str, str], str | None] | None = None
_last_error: str | None = None


def keys_path() -> Path:
    override = os.environ.get(ENV_VAR)
    return Path(override).expanduser() if override else Path.home() / ".image_glitcher" / "explorer_keys.json"


def last_error() -> str | None:
    """Why the last ``load_keys()`` found the file unusable (None when fine or absent)."""
    return _last_error


def _parse(text: str) -> tuple[dict[str, str], str | None]:
    try:
        raw = json.loads(text)
    except ValueError as exc:
        line = getattr(exc, "lineno", None)
        return {}, f"the file is not valid JSON (line {line})" if line else "the file is not valid JSON"
    if not isinstance(raw, dict):
        return {}, "the file must contain a JSON object"
    return {n: raw[n].strip() if isinstance(raw.get(n), str) else "" for n in KEY_NAMES}, None


def load_keys() -> dict[str, str]:
    """Stripped credentials by name; every name is present, empty when unset/invalid. New dict each call."""
    global _cache, _last_error
    path = keys_path()
    try:
        st = path.stat()
        signature = (path, st.st_mtime_ns, st.st_size, st.st_ino)
        if _cache is None or _cache[0] != signature:
            loaded, error = _parse(path.read_text("utf-8"))
            if error:
                log.warning("API keys file %s: %s", path, error)
            _cache = (signature, loaded, error)
    except (OSError, UnicodeDecodeError):  # transient or absent: report empty, cache nothing
        _cache, _last_error = None, None
        return dict.fromkeys(KEY_NAMES, "")
    _last_error = _cache[2]
    return {**dict.fromkeys(KEY_NAMES, ""), **_cache[1]}


def ensure_template() -> Path:
    """Create the file with every key empty and mode 0600 if absent; never overwrites."""
    path = keys_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return path
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(dict.fromkeys(KEY_NAMES, ""), handle, indent=2)
        handle.write("\n")
    return path


def merge_legacy(legacy: dict[str, str]) -> bool:
    """Write non-empty legacy values missing from the file (never overwriting). True when it is
    safe to forget the legacy values; False when the file could not be updated (kept for retry)."""
    wanted = {n: v.strip() for n, v in legacy.items() if n in KEY_NAMES and isinstance(v, str) and v.strip()}
    if not wanted:
        return True
    try:
        path = ensure_template()
        raw = json.loads(path.read_text("utf-8"))
        if not isinstance(raw, dict):  # never clobber a file the user is mid-way through fixing
            return False
        merged = {**raw, **{n: v for n, v in wanted.items() if not (isinstance(raw.get(n), str) and raw[n].strip())}}
        if merged != raw:
            tmp = path.with_name(path.name + ".tmp")
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(merged, handle, indent=2)
                handle.write("\n")
            os.replace(tmp, path)
        return True
    except (OSError, ValueError):
        return False
