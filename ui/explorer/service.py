"""``ExplorerService``: the only Qt/network piece of the explorer (D64). Never blocks the UI.

All requests go through one small queue (max 4 in flight), HTTPS only, 15 s inactivity timeout,
size caps, content-type checks. Anything that decodes untrusted bytes (Pillow verification, file
writes) runs on the global QThreadPool. Keys/secrets are redacted from every log line.
"""

from __future__ import annotations

import io
import json
import logging
import time
from collections import deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QObject, QRunnable, QThreadPool, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QImage
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from ui import settings
from ui.explorer import keys
from ui.explorer.cache import EXTENSIONS, ExplorerCache, default_root, response_key
from ui.explorer.models import ImageItem, ProviderError, Request, redact
from ui.explorer.providers import PROVIDERS, image_request
from ui.explorer.ratelimit import RateLimiter

log = logging.getLogger("ui.explorer")

MAX_CONCURRENT = 4
TIMEOUT_MS = 15_000
MAX_API_BYTES = 5 * 1024 * 1024
MAX_THUMB_BYTES = 10 * 1024 * 1024
MAX_DOWNLOAD_BYTES = 80 * 1024 * 1024
MAX_PIXELS = 150_000_000  # decompression-bomb guard, checked explicitly (the global Pillow limit is left alone)
DEFAULT_MAX_SIDE = 6000
PER_PAGE = 24
_OFFLINE = {
    QNetworkReply.NetworkError.HostNotFoundError, QNetworkReply.NetworkError.ConnectionRefusedError,
    QNetworkReply.NetworkError.TemporaryNetworkFailureError, QNetworkReply.NetworkError.UnknownNetworkError,
    QNetworkReply.NetworkError.NetworkSessionFailedError, QNetworkReply.NetworkError.TimeoutError,
}


def result_key(source: str, category: str | None, query: str | None, page: int) -> str:
    """The ``key`` carried by ``itemsReady`` — what the UI uses to match a result to its request."""
    return f"{source}|{category or ''}|{query or ''}|{page}"


def verify_image(data: bytes) -> tuple[str, int, int]:
    """(format, width, height) of ``data`` if Pillow decodes it and it is not absurdly large;
    raises ValueError otherwise."""
    try:
        with Image.open(io.BytesIO(data)) as probe:
            fmt, (width, height) = probe.format or "", probe.size
            if width * height > MAX_PIXELS:
                raise ValueError("image has too many pixels")
            probe.verify()
    except ValueError:
        raise
    except Exception as exc:  # Pillow raises many types on corrupt input
        raise ValueError(f"not a valid image ({type(exc).__name__})") from exc
    return fmt, width, height


@dataclass
class _Job:
    kind: str  # "api" | "image"
    source: str
    request: Request
    limit: int
    on_done: Callable[[int, Mapping[str, str], bytes, str | None], None]
    on_progress: Callable[[int, int], None] | None = None
    require_image: bool = False
    error: str | None = None
    tag: str | None = None  # "download:<item key>", so cancel_download can find it
    reply: QNetworkReply | None = field(default=None, repr=False)


class _Task(QRunnable):
    def __init__(self, work: Callable[[], object], done: Callable[[object, str | None], None]) -> None:
        super().__init__()
        self._work, self._done = work, done

    def run(self) -> None:
        try:
            result, error = self._work(), None
        except Exception as exc:  # reported to the caller, never raised in the pool
            result, error = None, str(exc) or type(exc).__name__
        self._done(result, error)


class ExplorerService(QObject):
    itemsReady = Signal(str, str, list)  # source, key (see result_key), items
    thumbReady = Signal(str, QImage)  # item key
    downloadProgress = Signal(str, int, int)  # item key, received, total (-1 = unknown)
    downloadFinished = Signal(str, str)  # item key, path
    failed = Signal(str, str)  # source (or "" ), user-readable message (searches, sign-in)
    downloadFailed = Signal(str, str)  # item key, user-readable message (never touches other items)
    offlineChanged = Signal(bool)  # extra to the plan: lets the UI show a status instead of an error
    _poolDone = Signal(object)  # worker thread -> main thread (queued)

    def __init__(
        self,
        get_setting: Callable[[str], object] = settings.get,
        cache: ExplorerCache | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._get = get_setting
        self._nam = QNetworkAccessManager(self)
        self._cache = cache or ExplorerCache(
            default_root(str(self._get("explorer/cache_dir"))), int(self._get("explorer/cache_mb"))
        )
        self._limiter = RateLimiter(self._load_rate_state())
        self._queue: deque[_Job] = deque()
        self._active = 0
        self._running: list[_Job] = []
        self._inflight: set[str] = set()
        self._token: tuple[str, float, tuple[str, str]] | None = None  # Openverse (token, expires_at, (id, secret))
        self.offline = False
        self._poolDone.connect(self._run_callback)

    # ----------------------------------------------------------------- state

    @property
    def cache(self) -> ExplorerCache:
        return self._cache

    def _rate_path(self) -> Path:
        return self._cache.root / "ratelimit.json"

    def _load_rate_state(self) -> dict:
        try:
            return json.loads((self._cache.root / "ratelimit.json").read_text("utf-8"))
        except (OSError, ValueError):
            return {}

    def _save_rate_state(self) -> None:
        try:
            self._rate_path().parent.mkdir(parents=True, exist_ok=True)
            self._rate_path().write_text(json.dumps(self._limiter.to_dict()), "utf-8")
        except OSError:
            log.warning("could not persist rate-limit state")

    def source_ready(self, source: str) -> bool:
        """Enabled in Settings and, when it needs one, a key is present in the keys file."""
        module = PROVIDERS.get(source)
        if module is None or not self._get(f"explorer/enable_{source}"):
            return False
        return not module.NEEDS_KEY or bool(keys.load_keys()[source])

    def rate_wait_seconds(self, source: str) -> float:
        """Seconds until ``source`` may be called again (0 = now); for the UI status dot."""
        return self._limiter.wait_seconds(source)

    def ready_sources(self) -> list[str]:
        return [s for s in PROVIDERS if self.source_ready(s)]

    def _credentials(self, source: str) -> dict[str, str]:
        creds = {"safe_search": "1" if self._get("explorer/safe_search") else "0"}
        if PROVIDERS[source].NEEDS_KEY:
            creds["key"] = keys.load_keys()[source]
        if source == "openverse" and (token := self._valid_token()):
            creds["token"] = token
        return creds

    def _ttl_hours(self, source: str) -> float:
        return max(float(self._get("explorer/refresh_hours")), getattr(PROVIDERS[source], "MIN_CACHE_HOURS", 0))

    def _min_width(self, source: str) -> int:
        # Pixabay never exceeds 1280 px without approved access: do not hide it all.
        return min(int(self._get("explorer/min_width")), getattr(PROVIDERS[source], "LARGE_SIDE", 1 << 30))

    # -------------------------------------------------------------- search

    def fetch_featured(self) -> None:
        """One request per ready source, for the launch: honours the cache TTL and rate limits,
        skips Openverse unless it has credentials, and stays silent when offline."""
        for source in self.ready_sources():
            if source == "openverse" and not self._has_openverse_credentials():
                continue
            self.search(source, None, None, 1, silent=True)

    def search(self, source: str, category: str | None = None, query: str | None = None,
               page: int = 1, silent: bool = False) -> None:
        module = PROVIDERS.get(source)
        if module is None or not self.source_ready(source):
            self.failed.emit(source, self._unavailable_message(source))
            return
        key = result_key(source, category, query, page)
        tag = f"search:{key}"
        if tag in self._inflight:
            return
        cached = self._cache.get_response(response_key(source, category, query, page), self._ttl_hours(source))
        if cached is not None:
            self._inflight.add(tag)
            QTimer.singleShot(0, lambda: self._finish_search(source, key, tag, cached, False, None, category, query, page))
            return
        self._inflight.add(tag)
        self._with_token(source, lambda: self._submit_search(source, key, tag, category, query, page, silent))

    def _submit_search(self, source, key, tag, category, query, page, silent) -> None:
        module = PROVIDERS[source]
        try:
            request = module.build_search(category, query, page, PER_PAGE, self._credentials(source))
        except ProviderError as exc:
            self._inflight.discard(tag)
            self.failed.emit(source, str(exc))
            return
        self._enqueue(_Job(
            "api", source, request, MAX_API_BYTES,
            on_done=lambda status, _h, body, err: self._finish_search(
                source, key, tag, body if status == 200 and not err else None, True, err or f"HTTP {status}",
                category, query, page, silent),
        ))

    def _finish_search(self, source, key, tag, body, fresh, error, category, query, page, silent=False) -> None:
        self._inflight.discard(tag)
        if body is None:
            if error and not (silent and error == "no connection"):  # launch fetches stay quiet offline
                self.failed.emit(source, self._friendly(source, error))
            return
        try:
            items = PROVIDERS[source].parse_search(body)
        except ProviderError as exc:
            self.failed.emit(source, f"Unexpected response from {PROVIDERS[source].LABEL}: {exc}")
            return
        if fresh:
            try:
                self._cache.put_response(response_key(source, category, query, page), body)
            except OSError:
                log.warning("could not cache %s response", source)
        min_width = self._min_width(source)
        self.itemsReady.emit(source, key, [i for i in items if i.width == 0 or i.width >= min_width])

    # ------------------------------------------------------------- thumbs

    def request_thumb(self, item: ImageItem) -> None:
        tag = f"thumb:{item.key}"
        if tag in self._inflight:
            return
        self._inflight.add(tag)
        cached = self._cache.get_thumb(item) if item.persist_thumbs else None
        if cached is not None:
            self._decode_thumb(item, tag, cached, store=False)
            return
        module = PROVIDERS[item.source_id]
        self._enqueue(_Job(
            "image", item.source_id, image_request(module, item.thumb_url), MAX_THUMB_BYTES,
            require_image=True,
            on_done=lambda status, _h, body, err: self._thumb_fetched(item, tag, status, body, err),
        ))

    def _thumb_fetched(self, item, tag, status, body, error) -> None:
        if error or status != 200:
            self._inflight.discard(tag)
            return  # a missing thumbnail is not worth an error banner
        self._decode_thumb(item, tag, body, store=item.persist_thumbs)

    def _decode_thumb(self, item: ImageItem, tag: str, data: bytes, store: bool) -> None:
        def work() -> QImage:
            verify_image(data)
            image = QImage.fromData(data)  # QImage (unlike QPixmap) is safe off the GUI thread
            if image.isNull():
                raise ValueError("undecodable thumbnail")
            return image

        def done_main(image, error) -> None:
            self._inflight.discard(tag)
            if error:
                return
            if store:
                try:
                    self._cache.put_thumb(item, data)
                except OSError:
                    log.warning("could not cache a thumbnail")
            self.thumbReady.emit(item.key, image)

        self._run_in_pool(work, done_main)

    # ----------------------------------------------------------- downloads

    def download(self, item: ImageItem, max_side: int = DEFAULT_MAX_SIDE) -> None:
        tag = f"download:{item.key}"
        if tag in self._inflight:
            return
        existing = self._cache.find_download(item)
        if existing is not None:
            self._inflight.add(tag)
            QTimer.singleShot(0, lambda: self._download_done(item, tag, str(existing), None))
            return
        self._inflight.add(tag)
        module = PROVIDERS[item.source_id]
        request = module.full_request(item, max_side)
        resolver = getattr(module, "resolve_full", None)
        if resolver is None:
            self._submit_download(item, tag, request)
            return

        def manifest_done(status, _h, body, err) -> None:
            try:
                if err or status != 200:
                    raise ProviderError(err or f"HTTP {status}")
                url = resolver(body)
            except ProviderError as exc:
                self._download_done(item, tag, None, str(exc))
                return
            self._submit_download(item, tag, image_request(module, url))

        self._enqueue(_Job("api", item.source_id, request, MAX_API_BYTES, on_done=manifest_done, tag=tag))

    def _submit_download(self, item: ImageItem, tag: str, request: Request) -> None:
        self._enqueue(_Job(
            "image", item.source_id, request, MAX_DOWNLOAD_BYTES, require_image=True, tag=tag,
            on_progress=lambda received, total: self.downloadProgress.emit(item.key, received, total),
            on_done=lambda status, headers, body, err: self._downloaded(item, tag, status, headers, body, err),
        ))

    def _downloaded(self, item, tag, status, headers, body, error) -> None:
        if error or status != 200:
            self._download_done(item, tag, None, error or f"HTTP {status}")
            return
        content_type = next((v for k, v in headers.items() if k.lower() == "content-type"), "")
        extension = EXTENSIONS.get(content_type.split(";")[0].strip().lower())
        if extension is None:
            self._download_done(item, tag, None, f"unsupported content type {content_type!r}")
            return

        def work() -> str:
            verify_image(body)
            return str(self._cache.save_download(item, body, extension))

        self._run_in_pool(work, lambda path, err: self._download_done(item, tag, path, err))

    def cancel_download(self, item: ImageItem) -> None:
        """Drop a queued download and abort a running one, freeing its network slot; silent."""
        tag = f"download:{item.key}"
        self._queue = deque(job for job in self._queue if job.tag != tag)
        self._inflight.discard(tag)
        for job in list(self._running):
            if job.tag == tag and job.reply is not None and not job.error:
                job.error = "cancelled"
                job.reply.abort()

    def _download_done(self, item: ImageItem, tag: str, path: str | None, error: str | None) -> None:
        if tag not in self._inflight:
            return  # cancelled (cancel_download dropped the tag): even a job already in the pool stays silent
        self._inflight.discard(tag)
        if path is None:
            if error != "cancelled":
                self.downloadFailed.emit(
                    item.key, f"Download failed: {self._friendly(item.source_id, error or 'unknown error')}")
            return
        self.downloadFinished.emit(item.key, path)
        self.ping_download(item)

    def ping_download(self, item: ImageItem) -> None:
        """Unsplash terms: tell them when a photo is used (best-effort, no result needed)."""
        ping = getattr(PROVIDERS.get(item.source_id), "ping_request", None)
        if ping is None or not self.source_ready(item.source_id):
            return
        request = ping(item, self._credentials(item.source_id))
        if request is not None:
            self._enqueue(_Job("api", item.source_id, request, MAX_API_BYTES, on_done=lambda *_: None))

    # ------------------------------------------------------------- openverse

    def _has_openverse_credentials(self) -> bool:
        loaded = keys.load_keys()
        return bool(loaded["openverse_client_id"] and loaded["openverse_client_secret"])

    def _openverse_pair(self) -> tuple[str, str]:
        loaded = keys.load_keys()
        return loaded["openverse_client_id"], loaded["openverse_client_secret"]

    def _valid_token(self) -> str | None:
        """The cached Openverse token, only while unexpired and issued for the current id/secret."""
        if self._token and self._token[1] > time.time() and self._token[2] == self._openverse_pair():
            return self._token[0]
        return None

    def _with_token(self, source: str, proceed: Callable[[], None]) -> None:
        if source != "openverse" or not self._has_openverse_credentials() or self._valid_token():
            proceed()
            return
        module = PROVIDERS["openverse"]
        pair = self._openverse_pair()
        request = module.token_request(*pair)

        def done(status, _h, body, err) -> None:
            try:
                if err or status != 200:
                    raise ProviderError(err or f"HTTP {status}")
                token, seconds = module.parse_token(body)
            except ProviderError as exc:
                self.failed.emit("openverse", f"Openverse sign-in failed: {exc}")
                return
            self._token = (token, time.time() + seconds - 60, pair)
            proceed()

        self._enqueue(_Job("api", "openverse", request, MAX_API_BYTES, on_done=done))

    # ------------------------------------------------------------- transport

    def _enqueue(self, job: _Job) -> None:
        self._queue.append(job)
        self._pump()

    def _pump(self) -> None:
        while self._queue and self._active < MAX_CONCURRENT:
            job = self._queue.popleft()
            if job.kind == "api" and not self._limiter.can_request(job.source):
                wait = int(self._limiter.wait_seconds(job.source)) + 1
                job.on_done(0, {}, b"", f"rate limited: retry in {wait} s")
                continue
            self._start(job)

    def _start(self, job: _Job) -> None:
        request = job.request
        if not request.url.startswith("https://"):
            job.on_done(0, {}, b"", "refused a non-HTTPS URL")
            return
        qreq = QNetworkRequest(QUrl(request.url))
        for name, value in request.headers:
            qreq.setRawHeader(name.encode(), value.encode())
        qreq.setTransferTimeout(TIMEOUT_MS)
        qreq.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                          QNetworkRequest.RedirectPolicy.NoLessSafeRedirectPolicy)
        log.debug("GET %s", redact(request.url))
        self._active += 1
        if job.kind == "api":
            self._limiter.record_request(job.source)
        reply = self._nam.post(qreq, request.body) if request.body is not None else self._nam.get(qreq)
        job.reply = reply
        self._running.append(job)
        reply.downloadProgress.connect(lambda received, total: self._on_progress(job, received, total))
        reply.finished.connect(lambda: self._on_finished(job))

    def _on_progress(self, job: _Job, received: int, total: int) -> None:
        reply = job.reply
        if reply is None or job.error:
            return
        if received > job.limit or total > job.limit:
            job.error = "response too large"
        elif job.require_image:
            ctype = str(reply.header(QNetworkRequest.KnownHeaders.ContentTypeHeader) or "")
            status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
            if status == 200 and ctype and not ctype.lower().startswith("image/"):
                job.error = f"unexpected content type {ctype!r}"
        if job.error:
            reply.abort()
        elif job.on_progress:
            job.on_progress(received, total if total > 0 else -1)

    def _on_finished(self, job: _Job) -> None:
        reply = job.reply
        self._active -= 1
        if job in self._running:
            self._running.remove(job)
        status = int(reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute) or 0)
        headers = {bytes(k).decode("latin-1"): bytes(v).decode("latin-1") for k, v in reply.rawHeaderPairs()}
        error = job.error
        if error is None and reply.error() != QNetworkReply.NetworkError.NoError and status == 0:
            error = "no connection" if reply.error() in _OFFLINE else reply.errorString()
        body = bytes(reply.readAll()) if error is None else b""
        if reply.error() in _OFFLINE and status == 0:
            self._set_offline(True)
        elif status:
            self._set_offline(False)
        reply.deleteLater()
        job.reply = None
        if job.kind == "api" and status:
            self._limiter.record_response(job.source, status, headers)
            self._save_rate_state()
        try:
            job.on_done(status, headers, body, error)
        finally:
            self._pump()

    def _set_offline(self, value: bool) -> None:
        if value != self.offline:
            self.offline = value
            self.offlineChanged.emit(value)

    @Slot(object)
    def _run_callback(self, callback: Callable[[], None]) -> None:  # always on the main thread
        callback()

    def _run_in_pool(self, work: Callable[[], object], done: Callable[[object, str | None], None]) -> None:
        QThreadPool.globalInstance().start(
            _Task(work, lambda result, error: self._poolDone.emit(lambda: done(result, error)))
        )

    # ---------------------------------------------------------------- errors

    def _unavailable_message(self, source: str) -> str:
        module = PROVIDERS.get(source)
        if module is None:
            return f"Unknown image source {source!r}."
        if not self._get(f"explorer/enable_{source}"):
            return f"{module.LABEL} is disabled in Settings > Image Sources."
        problem = keys.last_error()
        detail = f"{problem[0].upper()}{problem[1:]}" if problem else "It needs an API key"
        return f"{module.LABEL}: {detail}. Put the key in {keys.keys_path()}"

    def _friendly(self, source: str, error: str) -> str:
        label = PROVIDERS[source].LABEL if source in PROVIDERS else source
        if error == "no connection":
            return "No internet connection."
        if error.startswith("HTTP 429") or error.startswith("rate limited"):
            return f"{label}: too many requests, try again in a moment."
        if error.startswith("HTTP 401") or error.startswith("HTTP 403"):
            if source in PROVIDERS and PROVIDERS[source].NEEDS_KEY:
                return f"{label}: access refused (check the API key in {keys.keys_path()})."
            return f"{label}: access refused."
        return f"{label}: {redact(error)}"
