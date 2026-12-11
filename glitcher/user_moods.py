"""User-defined moods, persisted as ``~/.image_glitcher/moods/<id>.json``.

Qt-free. A mood file comes from the user's disk, so everything is validated at
the boundary (:func:`validate_mood_data`): schema, types, ranges, id (no path
traversal), file size, built-in effects only, step count. Built-in moods are
never touched: user moods get the id ``user_<id>`` and :func:`all_moods`
returns a new dict. Writes are atomic (temp file + ``os.replace``).
"""

from __future__ import annotations

import json
import logging
import math
import os
import re
import stat
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from glitcher.mood import MOODS, Mood
from glitcher.registry import is_registered

logger = logging.getLogger(__name__)

DEFAULT_USER_MOODS_DIR: Path = Path.home() / ".image_glitcher" / "moods"
USER_MOOD_PREFIX = "user_"
MAX_FILE_BYTES = 64 * 1024
MAX_USER_STEPS = 8
MAX_WEIGHT = 100.0
MAX_LABEL_LEN = 60
MAX_WEIGHT_ENTRIES = 200
MAX_USER_MOOD_FILES = 200
_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")
_CUSTOM_EFFECT_PREFIX = "custom_"


class UserMoodError(ValueError):
    """A user mood is invalid; the message is meant to be shown to the user."""


@dataclass(frozen=True)
class UserMoodDef:
    id: str  # file id, without the "user_" prefix
    label: str
    weights: dict[str, float]
    intensity: tuple[float, float]
    step_range: tuple[int, int]
    created_at: str = ""

    @property
    def mood_id(self) -> str:
        return USER_MOOD_PREFIX + self.id

    def to_mood(self) -> Mood:
        return Mood(
            id=self.mood_id,
            label=self.label,
            weights=dict(self.weights),
            intensity=self.intensity,
            step_range=self.step_range,
        )


def _is_builtin_effect(name: str) -> bool:
    return is_registered(name) and not name.startswith(_CUSTOM_EFFECT_PREFIX)


def _is_number(x: Any) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def check_id(mood_file_id: Any) -> str:
    if not isinstance(mood_file_id, str) or not _ID_RE.fullmatch(mood_file_id):
        raise UserMoodError(
            "mood id must be 1-40 characters: lowercase letters, digits, '_' or '-' "
            "(starting with a letter or digit)"
        )
    return mood_file_id


def _pair(value: Any, what: str) -> tuple[Any, Any]:
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise UserMoodError(f"{what} must be a pair [low, high]")
    return value[0], value[1]


def validate_mood_data(data: Any, *, skip_unknown: bool = False) -> UserMoodDef:
    """Build a :class:`UserMoodDef` from untrusted data or raise :class:`UserMoodError`.

    ``skip_unknown``: drop weights for effects that are not built-in (an effect
    removed since the file was written) instead of failing — used when loading.
    """
    if not isinstance(data, dict):
        raise UserMoodError("a mood must be a JSON object")
    mood_id = check_id(data.get("id"))

    label = data.get("label")
    if not isinstance(label, str) or not label.strip() or len(label) > MAX_LABEL_LEN:
        raise UserMoodError(f"label must be a non-empty text of at most {MAX_LABEL_LEN} characters")
    if any(ord(c) < 32 for c in label):
        raise UserMoodError("label must not contain control characters")

    raw_weights = data.get("weights")
    if not isinstance(raw_weights, dict) or not raw_weights:
        raise UserMoodError("weights must be a non-empty object {effect: weight}")
    if len(raw_weights) > MAX_WEIGHT_ENTRIES:
        raise UserMoodError("too many weights")
    weights: dict[str, float] = {}
    for name, w in raw_weights.items():
        if not _is_builtin_effect(name):
            if skip_unknown:
                logger.warning("User mood %s: skipping unknown effect %r", mood_id, name)
                continue
            raise UserMoodError(f"unknown or non built-in effect {name!r} in weights")
        if not _is_number(w) or not 0 <= w <= MAX_WEIGHT:
            raise UserMoodError(f"weight of {name!r} must be a number between 0 and {MAX_WEIGHT:g}")
        weights[name] = float(w)
    positive = sum(1 for w in weights.values() if w > 0)
    if positive == 0:
        raise UserMoodError("at least one effect needs a weight above 0")

    lo, hi = _pair(data.get("intensity"), "intensity")
    if not (_is_number(lo) and _is_number(hi)) or not 0 <= lo <= hi <= 1:
        raise UserMoodError("intensity must satisfy 0 <= low <= high <= 1")

    s_lo, s_hi = _pair(data.get("step_range"), "step_range")
    if not all(isinstance(s, int) and not isinstance(s, bool) for s in (s_lo, s_hi)):
        raise UserMoodError("step_range must be two integers")
    if not 1 <= s_lo <= s_hi <= MAX_USER_STEPS:
        raise UserMoodError(f"step_range must satisfy 1 <= min <= max <= {MAX_USER_STEPS}")
    if s_hi > positive:
        raise UserMoodError(
            f"step_range max ({s_hi}) exceeds the number of effects with a weight above 0 ({positive})"
        )

    created = data.get("created_at", "")
    return UserMoodDef(
        id=mood_id,
        label=label.strip(),
        weights=dict(sorted(weights.items())),  # sampling must not depend on JSON key order
        intensity=(float(lo), float(hi)),
        step_range=(s_lo, s_hi),
        created_at=created if isinstance(created, str) else "",
    )


def _dir(base_dir: Path | None) -> Path:
    # Resolved at call time so tests can monkeypatch DEFAULT_USER_MOODS_DIR.
    return DEFAULT_USER_MOODS_DIR if base_dir is None else base_dir


def _read_regular(path: Path) -> bytes:
    """Read at most MAX_FILE_BYTES+1 bytes of a *regular* file: symlinks, FIFOs and
    devices are refused without blocking (O_NOFOLLOW | O_NONBLOCK, then fstat)."""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    fd = os.open(path, flags)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise UserMoodError(f"{path.name} is not a regular file")
        with os.fdopen(fd, "rb", closefd=False) as fh:
            return fh.read(MAX_FILE_BYTES + 1)
    finally:
        os.close(fd)


def _read_file(path: Path) -> Any:
    try:
        raw = _read_regular(path)
    except OSError as exc:
        raise UserMoodError(f"cannot read {path.name}: {exc.strerror or exc}") from exc
    if len(raw) > MAX_FILE_BYTES:
        raise UserMoodError(f"{path.name} is larger than {MAX_FILE_BYTES // 1024} KB")
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise UserMoodError(f"{path.name} is not valid JSON") from exc


def _load_path(path: Path) -> UserMoodDef:
    mood = validate_mood_data(_read_file(path), skip_unknown=True)
    if mood.id != path.stem:
        raise UserMoodError(f"{path.name}: the id inside the file does not match its name")
    return mood


def load_user_mood(mood_file_id: str, base_dir: Path | None = None) -> UserMoodDef:
    check_id(mood_file_id)
    path = _dir(base_dir) / f"{mood_file_id}.json"
    if not path.exists() and not path.is_symlink():
        raise UserMoodError(f"no such mood: {mood_file_id!r}")
    return _load_path(path)


# path -> ((mtime_ns, size), parsed | error message): the combo reloads on every
# popup, so unchanged files are not re-read or re-validated.
_CACHE: dict[Path, tuple[tuple[int, int], UserMoodDef | str]] = {}


def _load_cached(path: Path) -> UserMoodDef:
    try:
        st = path.lstat()
    except OSError as exc:
        _CACHE.pop(path, None)
        raise UserMoodError(f"cannot read {path.name}: {exc.strerror or exc}") from exc
    if not stat.S_ISREG(st.st_mode):  # refuse symlinks/FIFOs/devices before opening
        raise UserMoodError(f"{path.name} is not a regular file")
    sig = (st.st_mtime_ns, st.st_size)
    hit = _CACHE.get(path)
    if hit is None or hit[0] != sig:
        try:
            hit = (sig, _load_path(path))
        except UserMoodError as exc:
            logger.warning("Skipping invalid user mood %s: %s", path, exc)  # once per file version
            hit = (sig, str(exc))
        _CACHE[path] = hit
    if isinstance(hit[1], str):
        raise UserMoodError(hit[1])
    return hit[1]


def list_user_moods(base_dir: Path | None = None) -> list[UserMoodDef]:
    """Every valid mood on disk, sorted by label; invalid files are logged and skipped."""
    directory = _dir(base_dir)
    if not directory.is_dir():
        return []
    found: list[UserMoodDef] = []
    paths = sorted(directory.glob("*.json"))
    if len(paths) > MAX_USER_MOOD_FILES:
        logger.warning("Too many files in %s: only the first %d are read", directory, MAX_USER_MOOD_FILES)
        paths = paths[:MAX_USER_MOOD_FILES]
    for path in paths:
        try:
            found.append(_load_cached(path))
        except UserMoodError:
            continue  # already logged when first parsed
    return sorted(found, key=lambda m: (m.label.lower(), m.id))


def save_user_mood(
    mood: UserMoodDef, base_dir: Path | None = None, *, overwrite: bool = True
) -> Path:
    """Validate and atomically write ``mood``; returns the file path."""
    clean = validate_mood_data(
        {
            "id": mood.id,
            "label": mood.label,
            "weights": mood.weights,
            "intensity": list(mood.intensity),
            "step_range": list(mood.step_range),
            "created_at": mood.created_at or datetime.now().isoformat(timespec="seconds"),
        }
    )
    directory = _dir(base_dir)
    path = directory / f"{clean.id}.json"
    if path.exists() and not overwrite:
        raise UserMoodError(f"a mood with id {clean.id!r} already exists")
    payload = {
        "id": clean.id,
        "label": clean.label,
        "weights": clean.weights,
        "intensity": list(clean.intensity),
        "step_range": list(clean.step_range),
        "created_at": clean.created_at,
    }
    try:
        directory.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=directory, prefix=".mood-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, indent=2)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
    except OSError as exc:
        raise UserMoodError(f"cannot save mood: {exc.strerror or exc}") from exc
    return path


def delete_user_mood(mood_file_id: str, base_dir: Path | None = None) -> None:
    check_id(mood_file_id)
    try:
        (_dir(base_dir) / f"{mood_file_id}.json").unlink(missing_ok=True)
    except OSError as exc:
        raise UserMoodError(f"cannot delete mood: {exc.strerror or exc}") from exc


def all_moods(base_dir: Path | None = None) -> dict[str, Mood]:
    """Built-in moods followed by the user's, as a new dict (``MOODS`` is never mutated)."""
    moods = dict(MOODS)
    for definition in list_user_moods(base_dir):
        moods.setdefault(definition.mood_id, definition.to_mood())
    return moods
