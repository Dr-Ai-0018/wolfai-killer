"""Safe inspection and abandonment helpers for persisted recovery snapshots."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Dict, Iterable, List, Optional

from app.storage.repository import GameRepository


def _serialize_datetime(value: Optional[datetime]) -> Optional[str]:
    if value is None:
        return None
    normalized = value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
    return normalized.isoformat().replace("+00:00", "Z")


def normalize_game_ids(game_ids: Iterable[str]) -> List[str]:
    normalized: List[str] = []
    for item in game_ids:
        game_id = str(item or "").strip()
        if game_id and game_id not in normalized:
            normalized.append(game_id)
    if not normalized:
        raise ValueError("至少需要一个 game_id")
    return normalized


def list_recovery_candidates(
    repo: GameRepository,
    game_ids: Optional[Iterable[str]] = None,
) -> List[Dict[str, Any]]:
    requested = set(normalize_game_ids(game_ids)) if game_ids is not None else None
    candidates: List[Dict[str, Any]] = []
    for item in repo.load_active_snapshots():
        game_id = str(item.get("game_id") or "")
        if requested is not None and game_id not in requested:
            continue
        snapshot = item.get("snapshot") if isinstance(item.get("snapshot"), dict) else {}
        candidates.append({
            "game_id": game_id,
            "phase": snapshot.get("phase"),
            "snapshot_at": _serialize_datetime(item.get("at")),
            "total_players": int(snapshot.get("total_players") or 0),
            "day_count": int(snapshot.get("day_count") or 0),
            "night_count": int(snapshot.get("night_count") or 0),
            "paused": bool(snapshot.get("paused", False)),
        })
    return candidates


def abandon_recovery_candidates(
    repo: GameRepository,
    *,
    game_ids: Iterable[str],
    reason: str,
    dry_run: bool = True,
) -> Dict[str, Any]:
    normalized_ids = normalize_game_ids(game_ids)
    cleaned_reason = str(reason or "").strip()
    if not cleaned_reason:
        raise ValueError("reason 不能为空")

    candidates = {item["game_id"]: item for item in list_recovery_candidates(repo, normalized_ids)}
    results: List[Dict[str, Any]] = []
    for game_id in normalized_ids:
        candidate = candidates.get(game_id)
        if candidate is None:
            results.append({
                "game_id": game_id,
                "status": "not_recoverable",
                "changed": False,
            })
            continue
        if dry_run:
            results.append({
                **candidate,
                "status": "would_abandon",
                "changed": False,
                "reason": cleaned_reason,
            })
            continue

        abandoned = repo.abandon_recovery(game_id, cleaned_reason)
        if abandoned is None:
            results.append({
                "game_id": game_id,
                "status": "not_found",
                "changed": False,
            })
            continue
        results.append({
            **abandoned,
            "status": "abandoned" if abandoned["changed"] else "already_inactive",
        })

    return {
        "success": True,
        "dry_run": dry_run,
        "reason": cleaned_reason,
        "requested": len(normalized_ids),
        "changed": sum(1 for item in results if item.get("changed")),
        "results": results,
    }
