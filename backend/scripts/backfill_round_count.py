"""Backfill games.total_rounds from phase-count semantics to day-count semantics."""

from __future__ import annotations

import argparse
import math
from pathlib import Path

from sqlalchemy import create_engine, text


def _target_round_count(old_rounds: int, night_phase_count: int) -> int:
    if night_phase_count > 0:
        return night_phase_count if old_rounds > night_phase_count else old_rounds
    return math.ceil(old_rounds / 2)


def backfill_round_count(db_path: Path, *, dry_run: bool) -> int:
    engine = create_engine(f"sqlite:///{db_path}")
    try:
        changed = 0
        with engine.begin() as conn:
            rows = list(conn.execute(text("""
                SELECT
                  games.id,
                  games.total_rounds,
                  COALESCE(SUM(
                    CASE
                      WHEN game_logs.type = 'phase'
                       AND game_logs.content LIKE '%夜：天黑请闭眼%'
                      THEN 1 ELSE 0
                    END
                  ), 0) AS night_phase_count
                FROM games
                LEFT JOIN game_logs ON game_logs.game_id = games.id
                WHERE games.total_rounds > 0
                GROUP BY games.id, games.total_rounds
            """)))
            print(f"共 {len(rows)} 场对局有 total_rounds > 0")
            for game_id, old, night_phase_count in rows:
                new = _target_round_count(int(old), int(night_phase_count or 0))
                if new == old:
                    continue
                if not dry_run:
                    conn.execute(
                        text("UPDATE games SET total_rounds = :rounds WHERE id = :game_id"),
                        {"rounds": new, "game_id": game_id},
                    )
                changed += 1
                print(f"  {game_id}: {old} -> {new}")
        print(f"{'[dry-run] 将改' if dry_run else '已改'} {changed} 场")
        return changed
    finally:
        engine.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(
        description='把 games.total_rounds 从"昼+夜"回填为"一昼夜 = 1 round"。'
    )
    parser.add_argument("--db", default="backend/data/werewolf.db", help="SQLite database path")
    parser.add_argument("--dry-run", action="store_true", help="Only print changes without writing")
    args = parser.parse_args()

    backfill_round_count(Path(args.db), dry_run=args.dry_run)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
