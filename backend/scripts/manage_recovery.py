"""Inspect or abandon persisted recovery snapshots.

Run this script with the backend service stopped. It is dry-run by default;
pass --apply to write the abandonment metadata and deactivate snapshots.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import sys


ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.services.recovery_admin import abandon_recovery_candidates, list_recovery_candidates
from app.services.stats_facade import GameStatsManager


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="检查或放弃狼人杀恢复快照（默认 dry-run）")
    parser.add_argument("--game-id", action="append", dest="game_ids", help="目标 game_id，可重复传入")
    parser.add_argument("--reason", default="stale_snapshot", help="放弃恢复原因")
    parser.add_argument("--apply", action="store_true", help="实际写入；省略时只做 dry-run")
    parser.add_argument(
        "--confirm-service-stopped",
        action="store_true",
        help="确认后端服务已停止；--apply 时必须显式传入",
    )
    parser.add_argument("--data-dir", default=None, help="覆盖 WEREWOLF_DATA_DIR/默认 backend/data")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.apply and not args.confirm_service_stopped:
        print(json.dumps({
            "success": False,
            "error": "--apply 必须同时传入 --confirm-service-stopped，避免运行中任务重新写活快照",
        }, ensure_ascii=False, indent=2))
        return 2
    stats = GameStatsManager(args.data_dir)
    try:
        if not args.game_ids:
            payload = {
                "success": True,
                "dry_run": True,
                "results": list_recovery_candidates(stats.repo),
            }
        else:
            payload = abandon_recovery_candidates(
                stats.repo,
                game_ids=args.game_ids,
                reason=args.reason,
                dry_run=not args.apply,
            )
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0
    except ValueError as exc:
        print(json.dumps({"success": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        return 2
    finally:
        stats.close()


if __name__ == "__main__":
    raise SystemExit(main())
