"""Admin archive operations backed by the SQLite repository."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import HTTPException

from app.storage.repository import OptimisticLockError, SqliteGameRepository


def get_archive_dashboard(repo: SqliteGameRepository) -> Dict[str, Any]:
    return repo.get_archive_dashboard()


def tag_archive(
    repo: SqliteGameRepository,
    game_id: str,
    tags: List[str],
    if_updated_at: Optional[str],
) -> Dict[str, Any]:
    try:
        tagged = repo.tag_game(game_id, tags, if_updated_at)
    except OptimisticLockError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if not tagged:
        raise HTTPException(status_code=404, detail="归档不存在")
    return {
        "success": True,
        "message": "归档标签已更新",
        "game_id": game_id,
        "tags": tagged.get("tags", []),
        "updated_at": tagged["updated_at"],
    }


def delete_archive(
    repo: SqliteGameRepository,
    game_id: str,
    if_updated_at: Optional[str],
) -> Dict[str, Any]:
    try:
        deleted = repo.delete_game(game_id, if_updated_at)
    except OptimisticLockError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if deleted is None:
        raise HTTPException(status_code=404, detail="归档不存在")
    return {
        "success": True,
        "message": "归档已删除",
        "deleted": deleted,
        "updated_at": deleted["updated_at"],
    }


def export_archive(repo: SqliteGameRepository, game_id: str) -> Dict[str, Any]:
    exported = repo.export_game(game_id)
    if exported is None:
        raise HTTPException(status_code=404, detail="归档不存在")
    return exported


def cleanup_archives(
    repo: SqliteGameRepository,
    *,
    older_than_days: Optional[int],
    keep_last_n: Optional[int],
    dry_run: bool,
    if_updated_at: Optional[str],
) -> Dict[str, Any]:
    try:
        return repo.cleanup_games(
            older_than_days=older_than_days,
            keep_last_n=keep_last_n,
            dry_run=dry_run,
            if_updated_at=if_updated_at,
        )
    except OptimisticLockError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
