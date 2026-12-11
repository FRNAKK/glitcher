"""Disk cache for the explorer (pure stdlib): API responses with TTL, thumbnails with an LRU size
cap, and downloaded images plus a credits ledger. Every write is atomic (tmp + rename), a corrupt
entry is ignored (and removed), and file names derive only from sanitised ids or hashes."""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
import uuid
from collections.abc import Callable
from pathlib import Path

from ui.explorer.models import ImageItem, safe_id

DEFAULT_ROOT = Path.home() / ".image_glitcher" / "explorer"
EXTENSIONS = {
    "image/jpeg": "jpg", "image/png": "png", "image/webp": "webp", "image/tiff": "tif",
    "image/gif": "gif", "image/bmp": "bmp",
}


def default_root(configured: str = "") -> Path:
    return Path(configured).expanduser() if configured.strip() else DEFAULT_ROOT


REPLACE_RETRIES = 8
_CREDITS_LOCK = threading.Lock()


def _replace(tmp: Path, path: Path) -> None:
    """``os.replace`` that survives Windows: a file just written is often held for a moment by
    the antivirus/indexer, or read by another thread, and the rename fails with "Access denied"
    (WinError 5/32). That was the "access denied" on Open Image (Fatti #64). Retry briefly."""
    for attempt in range(REPLACE_RETRIES):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if attempt == REPLACE_RETRIES - 1:
                raise
            time.sleep(0.05 * (attempt + 1))


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # Unique per call: downloads, thumbnails and the credits ledger are written from pool
    # threads of the same process, and a pid-only name made two writers share one temp file.
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp")
    try:
        tmp.write_bytes(data)
        _replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def response_key(source: str, category: str | None, query: str | None, page: int) -> str:
    return "\0".join((source, category or "", query or "", str(page)))


class ExplorerCache:
    def __init__(self, root: Path, thumb_limit_mb: int = 300, clock: Callable[[], float] = time.time) -> None:
        self.root = Path(root)
        self.thumb_limit = int(thumb_limit_mb) * 1024 * 1024
        self._clock = clock

    # ------------------------------------------------------------ responses

    def _response_path(self, key: str) -> Path:
        source = safe_id(key.split("\0", 1)[0])
        return self.root / "responses" / source / (hashlib.sha256(key.encode()).hexdigest()[:32] + ".json")

    def get_response(self, key: str, ttl_hours: float) -> bytes | None:
        path = self._response_path(key)
        try:
            entry = json.loads(path.read_text("utf-8"))
            saved_at, body = float(entry["saved_at"]), entry["body"]
            if not isinstance(body, str):
                raise TypeError("body")
        except FileNotFoundError:
            return None
        except (OSError, ValueError, KeyError, TypeError):
            path.unlink(missing_ok=True)  # corrupt: forget it
            return None
        if self._clock() - saved_at > ttl_hours * 3600:
            return None
        return body.encode("utf-8")

    def put_response(self, key: str, body: bytes) -> None:
        envelope = {"saved_at": self._clock(), "body": body.decode("utf-8", errors="replace")}
        _atomic_write(self._response_path(key), json.dumps(envelope).encode("utf-8"))

    # --------------------------------------------------------------- thumbs

    def _thumb_path(self, item: ImageItem) -> Path:
        return self.root / "thumbs" / safe_id(item.source_id) / f"{item.file_stem}.bin"

    def get_thumb(self, item: ImageItem) -> bytes | None:
        path = self._thumb_path(item)
        try:
            data = path.read_bytes()
            os.utime(path, (self._clock(), self._clock()))  # touch = most recently used
        except OSError:
            return None
        return data or None

    def put_thumb(self, item: ImageItem, data: bytes) -> None:
        _atomic_write(self._thumb_path(item), data)
        self.prune_thumbs()

    def prune_thumbs(self) -> int:
        """Delete least-recently-used thumbnails until under the cap; returns bytes freed."""
        files = []
        for path in (self.root / "thumbs").glob("*/*.bin"):
            try:
                st = path.stat()
            except OSError:
                continue
            files.append((st.st_mtime, st.st_size, path))
        total, freed = sum(f[1] for f in files), 0
        for _mtime, size, path in sorted(files):
            if total <= self.thumb_limit:
                break
            path.unlink(missing_ok=True)
            total -= size
            freed += size
        return freed

    # ------------------------------------------------------------ downloads

    def download_path(self, item: ImageItem, extension: str) -> Path:
        return self.root / "downloads" / safe_id(item.source_id) / f"{item.file_stem}.{safe_id(extension)}"

    def find_download(self, item: ImageItem) -> Path | None:
        folder = self.root / "downloads" / safe_id(item.source_id)
        for ext in EXTENSIONS.values():
            path = folder / f"{item.file_stem}.{ext}"
            if path.is_file():
                return path
        return None

    def save_download(self, item: ImageItem, data: bytes, extension: str) -> Path:
        path = self.download_path(item, extension)
        _atomic_write(path, data)
        try:
            self._add_credit(path, item.credit_text)
        except OSError:
            pass  # the ledger is a convenience: the layer carries its own credit (D69)
        return path

    def credits(self) -> dict[str, str]:
        try:
            raw = json.loads((self.root / "credits.json").read_text("utf-8"))
        except (OSError, ValueError):
            return {}
        return {k: v for k, v in raw.items() if isinstance(k, str) and isinstance(v, str)} if isinstance(raw, dict) else {}

    def _add_credit(self, path: Path, credit: str) -> None:
        # Read-modify-write from pool threads: serialised, or two downloads lose a credit.
        with _CREDITS_LOCK:
            merged = {**self.credits(), str(path): credit}
            _atomic_write(self.root / "credits.json", json.dumps(merged, indent=1, ensure_ascii=False).encode("utf-8"))

    # ---------------------------------------------------------------- clear

    def clear(self) -> int:
        """Remove cached responses and thumbnails (never the user's downloads); returns files removed."""
        removed = 0
        for pattern in ("responses/*/*.json", "thumbs/*/*.bin"):
            for path in self.root.glob(pattern):
                path.unlink(missing_ok=True)
                removed += 1
        return removed
