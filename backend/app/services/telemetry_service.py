"""Admin telemetry helpers."""

from __future__ import annotations

import csv
import io
import shutil
import time
from datetime import UTC, date, datetime
from typing import Any, Dict, List, Optional

import sqlalchemy as sa
from sqlmodel import Session

from app.services.stats_facade import GameStatsManager
from app.services.llm_client import peek_process_llm_runtime

STARTED_AT = time.monotonic()


def build_health_payload(stats: GameStatsManager) -> Dict[str, Any]:
    db_writable = False
    try:
        with Session(stats.engine) as session:
            session.exec(sa.text("SELECT 1")).one()
        db_writable = True
    except Exception:
        db_writable = False

    try:
        disk_free_mb = int(shutil.disk_usage(stats.data_dir).free / (1024 * 1024))
    except Exception:
        disk_free_mb = 0

    runtime = peek_process_llm_runtime()
    return {
        "api_reachable": True,
        "db_writable": db_writable,
        "disk_free_mb": disk_free_mb,
        "uptime_seconds": int(time.monotonic() - STARTED_AT),
        "last_error": stats.repo.get_latest_error(),
        "llm_runtime": runtime.snapshot_all() if runtime is not None else {"endpoints": {}, "aggregates": []},
        "checked_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
    }


def tail_game_logs(
    stats: GameStatsManager,
    *,
    log_type: Optional[str],
    seat: Optional[int],
    game_id: Optional[str],
    level: Optional[str],
    search: Optional[str],
    limit: int,
) -> Dict[str, Any]:
    logs = stats.repo.tail_logs(
        log_type=log_type,
        seat=seat,
        game_id=game_id,
        level=level,
        search=search,
        limit=limit,
    )
    return {"logs": logs, "total": len(logs)}


def build_usage_report(
    stats: GameStatsManager,
    *,
    from_date: Optional[date],
    to_date: Optional[date],
) -> List[Dict[str, Any]]:
    rows = stats.repo.get_timeline(granularity="game", limit=500)
    result = []
    for row in rows:
        ended_at = row.get("ended_at")
        ended_date = None
        if ended_at:
            ended_date = datetime.fromisoformat(str(ended_at).replace("Z", "+00:00")).date()
        if from_date and ended_date and ended_date < from_date:
            continue
        if to_date and ended_date and ended_date > to_date:
            continue
        result.append(row)
    return result


def usage_report_csv(rows: List[Dict[str, Any]]) -> str:
    output = io.StringIO()
    fieldnames = ["game_id", "ended_at", "winner", "end_reason", "rounds", "duration_s", "total_players"]
    writer = csv.DictWriter(output, fieldnames=fieldnames, extrasaction="ignore", lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue()
