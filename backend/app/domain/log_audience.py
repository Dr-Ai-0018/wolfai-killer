"""Canonical log audience scopes and viewer-side filtering."""

from __future__ import annotations

from enum import Enum
from typing import Any, Dict, Iterable, Mapping, Optional


class LogAudienceType(str, Enum):
    PUBLIC = "public"
    SEAT = "seat"
    WOLF_TEAM = "wolf_team"
    LOVERS = "lovers"
    GOD = "god"
    AFTERLIFE = "afterlife"


_SEAT_SCOPED_TYPES = {
    LogAudienceType.SEAT,
    LogAudienceType.WOLF_TEAM,
    LogAudienceType.LOVERS,
}

_LIVE_TEAM_TYPES = {
    LogAudienceType.WOLF_TEAM,
    LogAudienceType.LOVERS,
}


def _normalize_seats(raw_seats: Any) -> list[int]:
    if raw_seats is None:
        return []
    if isinstance(raw_seats, (str, bytes)) or not isinstance(raw_seats, Iterable):
        raw_seats = [raw_seats]

    seats: list[int] = []
    for value in raw_seats:
        try:
            seat = int(value)
        except (TypeError, ValueError):
            continue
        if seat > 0 and seat not in seats:
            seats.append(seat)
    return sorted(seats)


def audience_scope(kind: LogAudienceType | str, seats: Iterable[int] = ()) -> Dict[str, Any]:
    """Build one JSON-serializable audience scope."""

    audience_type = LogAudienceType(kind)
    normalized_seats = _normalize_seats(seats)
    if audience_type in _SEAT_SCOPED_TYPES and not normalized_seats:
        raise ValueError(f"{audience_type.value} audience requires at least one seat")

    scope: Dict[str, Any] = {"type": audience_type.value}
    if normalized_seats:
        scope["seats"] = normalized_seats
    return scope


def private_audience_with_god(
    kind: LogAudienceType | str,
    seats: Iterable[int] = (),
) -> list[Dict[str, Any]]:
    """Build one private recipient scope plus the god audit scope."""

    audience_type = LogAudienceType(kind)
    if audience_type in (LogAudienceType.PUBLIC, LogAudienceType.GOD):
        raise ValueError("private audience kind must be seat, team, lovers, or afterlife")
    return [audience_scope(audience_type, seats), audience_scope(LogAudienceType.GOD)]


def normalize_log_audience(
    audience: Any = None,
    *,
    is_public: bool = True,
) -> list[Dict[str, Any]]:
    """Normalize new audience declarations and legacy ``is_public`` logs.

    Legacy private logs deliberately become god-only. A historical ``seat``
    field describes the actor, not the recipient, so it must never grant access.
    """

    if audience is None:
        fallback = LogAudienceType.PUBLIC if is_public else LogAudienceType.GOD
        return [audience_scope(fallback)]

    raw_items = audience if isinstance(audience, (list, tuple, set)) else [audience]
    normalized: list[Dict[str, Any]] = []
    seen: set[tuple[str, tuple[int, ...]]] = set()
    for item in raw_items:
        if isinstance(item, Mapping):
            scope = audience_scope(item.get("type", ""), item.get("seats") or ())
        else:
            scope = audience_scope(item)
        key = (scope["type"], tuple(scope.get("seats") or ()))
        if key not in seen:
            normalized.append(scope)
            seen.add(key)

    if not normalized:
        raise ValueError("log audience cannot be empty")
    return normalized


def normalize_log_entry(log: Mapping[str, Any]) -> Dict[str, Any]:
    """Return a copy with canonical audience plus legacy compatibility fields."""

    entry = dict(log)
    scopes = normalize_log_audience(
        entry.get("audience"),
        is_public=bool(entry.get("is_public", True)),
    )
    is_public = any(scope["type"] == LogAudienceType.PUBLIC.value for scope in scopes)
    entry["audience"] = scopes
    entry["is_public"] = is_public
    entry["visibility"] = "public" if is_public else "private"
    return entry


def log_is_public(log: Mapping[str, Any]) -> bool:
    return bool(normalize_log_entry(log)["is_public"])


def log_visible_to(
    log: Mapping[str, Any],
    *,
    seat: Optional[int] = None,
    is_god: bool = False,
    observer_dead_seats: Iterable[int] = (),
) -> bool:
    """Return whether a viewer may receive one log entry."""

    if is_god:
        return True

    normalized_seat = int(seat) if seat is not None else None
    dead_observers = set(_normalize_seats(observer_dead_seats))
    is_afterlife_viewer = normalized_seat in dead_observers
    for scope in normalize_log_entry(log)["audience"]:
        audience_type = LogAudienceType(scope["type"])
        scoped_seats = set(_normalize_seats(scope.get("seats")))
        if audience_type == LogAudienceType.PUBLIC:
            return True
        if audience_type == LogAudienceType.GOD:
            continue
        if normalized_seat is None:
            continue
        if audience_type in _LIVE_TEAM_TYPES and is_afterlife_viewer:
            continue
        if audience_type in _SEAT_SCOPED_TYPES and normalized_seat in scoped_seats:
            return True
        if audience_type == LogAudienceType.AFTERLIFE:
            if normalized_seat in dead_observers and (not scoped_seats or normalized_seat in scoped_seats):
                return True
    return False


def filter_logs_for_viewer(
    logs: Iterable[Mapping[str, Any]],
    *,
    seat: Optional[int] = None,
    is_god: bool = False,
    observer_dead_seats: Iterable[int] = (),
) -> list[Dict[str, Any]]:
    """Filter logs and always return canonical serialized entries."""

    visible: list[Dict[str, Any]] = []
    for log in logs:
        if log_visible_to(
            log,
            seat=seat,
            is_god=is_god,
            observer_dead_seats=observer_dead_seats,
        ):
            visible.append(normalize_log_entry(log))
    return visible
