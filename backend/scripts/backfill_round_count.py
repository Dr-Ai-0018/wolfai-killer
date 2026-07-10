"""Backfill games.total_rounds from phase-count semantics to day-count semantics."""

from __future__ import annotations

import argparse
import math
from pathlib import Path

from sqlalchemy import create_engine, text


def backfill_round_count(db_path: Path, *, dry_run: bool) -> int:
    engine = create_engine(f"sqlite:///{db_path}")
    changed = 0
    with engine.begin() as conn:
        rows = list(conn.execute(text("SELECT id, total_rounds FROM games WHERE total_rounds > 0")))
        print(f"共 {len(rows)} 场对局有 total_rounds > 0")
        for game_id, old in rows:
            new = math.ceil(int(old) / 2)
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
