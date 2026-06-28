"""一次性把旧的 JSON 散写（game_history.json + games/*.json）灌进 SQLite。

用法：
    python -m scripts.migrate_json_to_sqlite              # 用默认 data 目录
    python -m scripts.migrate_json_to_sqlite --data /path # 指定运行期目录

幂等：record_game 内部对同 game_id 会先删后插，可放心反复跑。
完成后会把 game_history.json / game_stats.json 重命名为 .legacy 以示停用。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any, Dict, List

# 让本脚本既能 python -m 也能直接 python 跑
HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND_DIR = os.path.dirname(HERE)
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.services.stats_facade import GameStatsManager  # noqa: E402
from app.storage.paths import build_storage_paths  # noqa: E402


def _load_json(path: str) -> Any:
    if not os.path.exists(path):
        return None
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _collect_records(paths) -> List[Dict[str, Any]]:
    """优先用 games/*.json 这种"单局一文件"的全量记录；
    没有时回退到 game_history.json 的列表（可能是裁剪过的简化记录）。"""
    raw_records: Dict[str, Dict[str, Any]] = {}

    if os.path.isdir(paths.raw_games_dir):
        for name in os.listdir(paths.raw_games_dir):
            if not name.endswith(".json"):
                continue
            full = os.path.join(paths.raw_games_dir, name)
            try:
                rec = _load_json(full)
            except Exception as e:
                print(f"[skip] {full}: {e}")
                continue
            if isinstance(rec, dict) and rec.get("game_id"):
                raw_records[str(rec["game_id"])] = rec

    history = _load_json(paths.history_file)
    if isinstance(history, list):
        for rec in history:
            if not isinstance(rec, dict):
                continue
            gid = str(rec.get("game_id") or "")
            if not gid:
                continue
            raw_records.setdefault(gid, rec)

    return list(raw_records.values())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", default=None, help="运行期数据目录，缺省用 WEREWOLF_DATA_DIR 或 backend/data")
    parser.add_argument("--dry-run", action="store_true", help="只统计要迁移多少条，不写入")
    args = parser.parse_args()

    paths = build_storage_paths(args.data)
    records = _collect_records(paths)
    print(f"待迁移对局：{len(records)} 条")
    if args.dry_run:
        return 0

    manager = GameStatsManager(data_dir=args.data)
    try:
        ok = 0
        for rec in records:
            try:
                manager.repo.record_game(rec)
                ok += 1
            except Exception as e:
                print(f"[fail] {rec.get('game_id')}: {e}")
        print(f"已写入：{ok}/{len(records)}")
    finally:
        manager.close()

    # 重命名老 JSON 散写文件，避免下次启动还读它
    for old_path in (paths.history_file, paths.stats_file):
        if os.path.exists(old_path):
            legacy = old_path + ".legacy"
            try:
                if os.path.exists(legacy):
                    os.remove(legacy)
                os.rename(old_path, legacy)
                print(f"归档：{old_path} → {legacy}")
            except OSError as e:
                print(f"[warn] 归档失败 {old_path}: {e}")

    print("✓ 迁移完成")
    return 0


if __name__ == "__main__":
    sys.exit(main())
