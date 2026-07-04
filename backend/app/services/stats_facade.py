"""
游戏统计 / 历史记录的公开门面。

历史：早期是手撸 JSON 散写 + 内存聚合字典。Phase 1B-A 起改为 SQLite + Repository，
本文件退化为薄 shim，保持原有方法签名让 app.py / app_readonly.py / game_engine.py 不用改。
"""

from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional

from app.storage.db import create_engine, init_db
from app.storage.repository import SqliteGameRepository
from app.storage.paths import build_storage_paths, ensure_storage_dirs


class GameStatsManager:
    """对外门面：聚合 + 历史查询走 SqliteGameRepository；原始 JSON 文件做归档备份。"""

    def __init__(self, data_dir: str = None):
        self.paths = build_storage_paths(data_dir)
        self.data_dir = self.paths.data_dir
        self.history_file = self.paths.history_file        # 保留路径，不再读写
        self.stats_file = self.paths.stats_file            # 保留路径，不再读写
        self.reports_dir = self.paths.reports_dir
        self.raw_games_dir = self.paths.raw_games_dir
        self.db_file = self.paths.db_file

        ensure_storage_dirs(self.paths)
        self.engine = create_engine(self.db_file)
        init_db(self.engine)
        self.repo = SqliteGameRepository(self.engine)

    def close(self) -> None:
        """释放连接池（测试在 tmpdir 上跑完后要靠它删 .db）。"""
        self.repo.close()

    # ---------- 写入 ----------

    def record_game(self, game_record: Dict[str, Any]) -> None:
        """落库 + 写一份原始 JSON 归档到 raw_games_dir。"""
        game_id = str(game_record.get("game_id") or f"game-{abs(hash(repr(game_record))) & 0xFFFF}")
        game_record["game_id"] = game_id

        # 先写原始 JSON 归档（出问题可手工恢复）
        try:
            raw_path = os.path.join(self.raw_games_dir, f"{game_id}.json")
            with open(raw_path, "w", encoding="utf-8") as f:
                json.dump(game_record, f, ensure_ascii=False, indent=2, default=str)
            game_record["raw_record_path"] = raw_path
        except Exception as e:
            print(f"保存原始对局记录失败：{e}")

        # 再落库
        try:
            self.repo.record_game(game_record)
        except Exception as e:
            print(f"落库失败：{e}")

    # ---------- 聚合查询 ----------

    def get_overview(self) -> Dict[str, Any]:
        return self.repo.get_overview()

    def get_role_stats(self) -> Dict[str, Any]:
        return self.repo.get_role_stats()

    def get_personality_stats(self) -> Dict[str, Any]:
        return self.repo.get_personality_stats()

    def get_model_stats(self) -> Dict[str, Any]:
        return self.repo.get_model_stats()

    def get_timeline(self, granularity: str = "day", limit: int = 60) -> List[Dict[str, Any]]:
        return self.repo.get_timeline(granularity=granularity, limit=limit)

    def get_distributions(self) -> Dict[str, Any]:
        return self.repo.get_distributions()

    def get_llm_stats(self) -> Dict[str, Any]:
        return self.repo.get_llm_stats()

    def get_detailed_stats(self) -> Dict[str, Any]:
        return self.repo.get_detailed_stats()

    def get_history(self, page: int = 1, per_page: int = 20) -> Dict[str, Any]:
        return self.repo.get_history(page=page, per_page=per_page)

    def get_game_detail(self, game_id: str) -> Optional[Dict[str, Any]]:
        return self.repo.get_game_detail(game_id)


# 全局实例
stats_manager = GameStatsManager()
