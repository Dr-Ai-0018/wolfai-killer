"""Safe inspection and online administration for persisted recovery snapshots."""

from __future__ import annotations

import asyncio
import hashlib
import json
import secrets
import time
from datetime import UTC, datetime
from typing import Any, Dict, Iterable, List, Optional

from app.domain.engine import GamePhase
from app.services.game_manager import decide_recovery_action, normalize_recovery_policy
from app.storage.repository import GameRepository


RECOVERY_BATCH_PREVIEW_TTL_SECONDS = 300
RECOVERY_ACTIONS = {"pause", "resume", "abandon"}


def _serialize_datetime(value: Optional[datetime]) -> Optional[str]:
    if value is None:
        return None
    normalized = value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
    return normalized.isoformat().replace("+00:00", "Z")


def _snapshot_age_seconds(value: Optional[datetime], now: Optional[datetime] = None) -> Optional[int]:
    if value is None:
        return None
    normalized = value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
    current = now or datetime.now(UTC)
    current = current.replace(tzinfo=UTC) if current.tzinfo is None else current.astimezone(UTC)
    return max(0, int((current - normalized).total_seconds()))


def normalize_game_ids(game_ids: Iterable[str]) -> List[str]:
    normalized: List[str] = []
    for item in game_ids:
        game_id = str(item or "").strip()
        if game_id and game_id not in normalized:
            normalized.append(game_id)
    if not normalized:
        raise ValueError("至少需要一个 game_id")
    return normalized


def _safe_recovery_record(item: Dict[str, Any]) -> Dict[str, Any]:
    snapshot = item.get("snapshot") if isinstance(item.get("snapshot"), dict) else {}
    meta = item.get("meta") if isinstance(item.get("meta"), dict) else {}
    failures = list(meta.get("recovery_failure") or [])
    audit = list(meta.get("recovery_admin_audit") or [])
    last_audit = audit[-1] if audit and isinstance(audit[-1], dict) else None
    return {
        "game_id": str(item.get("game_id") or ""),
        "phase": snapshot.get("phase"),
        "snapshot_at": _serialize_datetime(item.get("at")),
        "total_players": int(snapshot.get("total_players") or 0),
        "day_count": int(snapshot.get("day_count") or 0),
        "night_count": int(snapshot.get("night_count") or 0),
        "paused": bool(snapshot.get("paused", False)),
        "is_active": bool(item.get("is_active", True)),
        "recovery_abandoned_at": meta.get("recovery_abandoned_at"),
        "recovery_abandoned_reason": meta.get("recovery_abandoned_reason"),
        "recovery_failure_count": len(failures),
        "last_recovery_failure_at": failures[-1].get("timestamp") if failures else None,
        "last_admin_audit": ({
            "action": last_audit.get("action"),
            "actor": last_audit.get("actor"),
            "outcome": last_audit.get("outcome"),
            "reason": last_audit.get("reason"),
            "timestamp": last_audit.get("timestamp"),
        } if last_audit else None),
    }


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
        projected = _safe_recovery_record({**item, "is_active": True, "meta": {}})
        projected.pop("is_active")
        projected.pop("recovery_abandoned_at")
        projected.pop("recovery_abandoned_reason")
        projected.pop("recovery_failure_count")
        projected.pop("last_recovery_failure_at")
        projected.pop("last_admin_audit")
        candidates.append(projected)
    return candidates


def build_recovery_dashboard(
    game_manager: Any,
    repo: GameRepository,
    *,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Build a secret-free view of active, paused, pending, failed, and abandoned snapshots."""
    current = now or datetime.now(UTC)
    policy = normalize_recovery_policy(getattr(game_manager, "config", {}).get("recovery"))
    records = (
        repo.list_recovery_records()
        if hasattr(repo, "list_recovery_records")
        else [
            {**item, "is_active": True, "meta": {}}
            for item in repo.load_active_snapshots()
        ]
    )
    items: List[Dict[str, Any]] = []
    counts = {
        "total": 0,
        "pending": 0,
        "running": 0,
        "paused": 0,
        "abandoned": 0,
        "failed": 0,
    }

    for record in records:
        item = _safe_recovery_record(record)
        snapshot = record.get("snapshot") if isinstance(record.get("snapshot"), dict) else {}
        decision = decide_recovery_action(snapshot, record.get("at"), policy, now=current)
        engine = getattr(game_manager, "games", {}).get(item["game_id"])
        task_running = bool(
            engine is not None
            and hasattr(game_manager, "has_running_task")
            and game_manager.has_running_task(item["game_id"])
        )

        if item["recovery_abandoned_at"]:
            status = "abandoned"
        elif not item["is_active"] and item["recovery_failure_count"]:
            status = "failed"
        elif engine is not None and bool(getattr(engine, "paused", False)):
            status = "paused"
        elif task_running:
            status = "running"
        else:
            status = "pending"

        item.update({
            "status": status,
            "task_running": task_running,
            "snapshot_age_seconds": _snapshot_age_seconds(record.get("at"), current),
            "recovery_decision": decision.action.value,
            "recovery_reason": decision.reason,
        })
        counts["total"] += 1
        counts[status] += 1
        items.append(item)

    return {
        "summary": counts,
        "generated_at": _serialize_datetime(current),
        "startup_summary": dict(getattr(game_manager, "last_recovery_summary", {}) or {}),
        "items": items,
    }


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


def _normalize_action(action: str) -> str:
    normalized = str(action or "").strip().lower()
    if normalized not in RECOVERY_ACTIONS:
        raise ValueError("action 必须是 pause、resume 或 abandon")
    return normalized


def _action_reason(action: str, reason: Optional[str]) -> str:
    cleaned = str(reason or "").strip()
    if action == "abandon" and not cleaned:
        raise ValueError("abandon 必须提供 reason")
    return cleaned or f"admin_{action}"


def _get_admin_lock(game_manager: Any) -> asyncio.Lock:
    lock = getattr(game_manager, "_recovery_admin_lock", None)
    if lock is None:
        lock = asyncio.Lock()
        setattr(game_manager, "_recovery_admin_lock", lock)
    return lock


def _preview_action(game_manager: Any, repo: GameRepository, game_id: str, action: str, reason: str) -> Dict[str, Any]:
    dashboard = build_recovery_dashboard(game_manager, repo)
    item = next((candidate for candidate in dashboard["items"] if candidate["game_id"] == game_id), None)
    if item is None:
        return {"game_id": game_id, "status": "not_found", "changed": False}
    if item["status"] in {"abandoned", "failed"}:
        return {
            "game_id": game_id,
            "status": f"cannot_{action}",
            "changed": False,
            "current_status": item["status"],
        }
    if action == "pause":
        changed = item["status"] != "paused"
    elif action == "resume":
        changed = item["status"] != "running"
    else:
        changed = item["is_active"]
    return {
        "game_id": game_id,
        "status": f"would_{action}" if changed else f"already_{item['status']}",
        "changed": False,
        "would_change": changed,
        "current_status": item["status"],
        "phase": item["phase"],
        "reason": reason,
    }


async def apply_recovery_action(
    game_manager: Any,
    repo: GameRepository,
    *,
    game_id: str,
    action: str,
    actor: str,
    reason: Optional[str] = None,
) -> Dict[str, Any]:
    """Apply one authenticated online recovery action and persist its audit trail."""
    normalized_id = normalize_game_ids([game_id])[0]
    normalized_action = _normalize_action(action)
    cleaned_reason = _action_reason(normalized_action, reason)

    async with _get_admin_lock(game_manager):
        engine = getattr(game_manager, "games", {}).get(normalized_id)
        if engine is None:
            preview = _preview_action(game_manager, repo, normalized_id, normalized_action, cleaned_reason)
            if preview["status"] == "not_found":
                raise KeyError("恢复对局不存在")
            raise ValueError(f"对局当前状态不可执行 {normalized_action}")

        phase = getattr(getattr(engine, "phase", None), "value", getattr(engine, "phase", None))
        if phase == GamePhase.ENDED.value:
            raise ValueError("已结束对局不能执行恢复管理操作")

        if normalized_action == "pause":
            changed = not bool(getattr(engine, "paused", False))
            engine.pause()
            await engine._maybe_snapshot()
            outcome = "paused" if changed else "already_paused"
        elif normalized_action == "resume":
            was_paused = bool(getattr(engine, "paused", False))
            was_running = bool(game_manager.has_running_task(normalized_id))
            if phase == GamePhase.WAITING.value:
                started = bool(game_manager.start_engine(engine))
            else:
                started = bool(game_manager.resume_engine(engine))
            changed = was_paused or started
            await engine._maybe_snapshot()
            outcome = "resumed" if changed else ("already_running" if was_running else "not_resumable")
        else:
            await game_manager.stop_engine_task(normalized_id)
            abandoned = repo.abandon_recovery(normalized_id, cleaned_reason)
            if abandoned is None:
                raise KeyError("恢复对局不存在")
            changed = bool(abandoned.get("changed"))
            game_manager.games.pop(normalized_id, None)
            game_manager.connections.pop(normalized_id, None)
            outcome = "abandoned" if changed else "already_inactive"

        audit = repo.record_recovery_admin_audit(normalized_id, {
            "action": normalized_action,
            "actor": actor,
            "outcome": outcome,
            "reason": cleaned_reason,
        })
        return {
            "success": True,
            "game_id": normalized_id,
            "action": normalized_action,
            "changed": changed,
            "status": outcome,
            "reason": cleaned_reason,
            "audit": audit,
        }


def _batch_state_signature(
    game_manager: Any,
    repo: GameRepository,
    *,
    action: str,
    game_ids: List[str],
    reason: str,
) -> str:
    dashboard = build_recovery_dashboard(game_manager, repo)
    by_id = {item["game_id"]: item for item in dashboard["items"]}
    state = [
        {
            "game_id": game_id,
            "status": by_id.get(game_id, {}).get("status"),
            "phase": by_id.get(game_id, {}).get("phase"),
            "snapshot_at": by_id.get(game_id, {}).get("snapshot_at"),
            "is_active": by_id.get(game_id, {}).get("is_active"),
            "task_running": by_id.get(game_id, {}).get("task_running"),
        }
        for game_id in game_ids
    ]
    raw = json.dumps(
        {"action": action, "game_ids": game_ids, "reason": reason, "state": state},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _preview_store(game_manager: Any) -> Dict[str, Dict[str, Any]]:
    store = getattr(game_manager, "_recovery_batch_previews", None)
    if store is None:
        store = {}
        setattr(game_manager, "_recovery_batch_previews", store)
    now_mono = time.monotonic()
    for token, item in list(store.items()):
        if float(item.get("expires_at_mono") or 0) <= now_mono:
            store.pop(token, None)
    return store


async def manage_recovery_batch(
    game_manager: Any,
    repo: GameRepository,
    *,
    game_ids: Iterable[str],
    action: str,
    actor: str,
    reason: Optional[str] = None,
    dry_run: bool = True,
    preview_token: Optional[str] = None,
) -> Dict[str, Any]:
    """Preview or apply a batch; apply requires the unexpired token from the exact dry-run state."""
    normalized_ids = normalize_game_ids(game_ids)
    normalized_action = _normalize_action(action)
    cleaned_reason = _action_reason(normalized_action, reason)

    if dry_run:
        async with _get_admin_lock(game_manager):
            signature = _batch_state_signature(
                game_manager,
                repo,
                action=normalized_action,
                game_ids=normalized_ids,
                reason=cleaned_reason,
            )
            token = secrets.token_urlsafe(24)
            expires_at_mono = time.monotonic() + RECOVERY_BATCH_PREVIEW_TTL_SECONDS
            _preview_store(game_manager)[token] = {
                "signature": signature,
                "actor": actor,
                "created_at_mono": time.monotonic(),
                "expires_at_mono": expires_at_mono,
            }
            store = _preview_store(game_manager)
            if len(store) > 100:
                oldest = min(store, key=lambda key: float(store[key].get("created_at_mono") or 0))
                store.pop(oldest, None)
            return {
                "success": True,
                "dry_run": True,
                "action": normalized_action,
                "reason": cleaned_reason,
                "requested": len(normalized_ids),
                "preview_token": token,
                "preview_expires_in_seconds": RECOVERY_BATCH_PREVIEW_TTL_SECONDS,
                "results": [
                    _preview_action(game_manager, repo, game_id, normalized_action, cleaned_reason)
                    for game_id in normalized_ids
                ],
            }

    token = str(preview_token or "").strip()
    if not token:
        raise ValueError("批量 apply 前必须先 dry-run 并提供 preview_token")
    async with _get_admin_lock(game_manager):
        preview = _preview_store(game_manager).pop(token, None)
        if preview is None:
            raise ValueError("preview_token 无效或已过期")
        if preview.get("actor") != actor:
            raise ValueError("preview_token 不属于当前管理员")
        current_signature = _batch_state_signature(
            game_manager,
            repo,
            action=normalized_action,
            game_ids=normalized_ids,
            reason=cleaned_reason,
        )
        if preview.get("signature") != current_signature:
            raise ValueError("恢复状态已变化，请重新 dry-run")

    results: List[Dict[str, Any]] = []
    for game_id in normalized_ids:
        try:
            results.append(await apply_recovery_action(
                game_manager,
                repo,
                game_id=game_id,
                action=normalized_action,
                actor=actor,
                reason=cleaned_reason,
            ))
        except (KeyError, ValueError) as error:
            results.append({
                "success": False,
                "game_id": game_id,
                "action": normalized_action,
                "changed": False,
                "status": "rejected",
                "error": str(error),
            })

    return {
        "success": all(item.get("success") for item in results),
        "dry_run": False,
        "action": normalized_action,
        "reason": cleaned_reason,
        "requested": len(normalized_ids),
        "changed": sum(1 for item in results if item.get("changed")),
        "results": results,
    }
