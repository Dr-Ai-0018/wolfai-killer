"""GameRepository 抽象 + SQLite 实现。

设计意图：
- 把 game_stats.py 当年那种"在 Python 内存里手撸聚合字典 + JSON 散写"换成 SQL 聚合。
- 接口同步（Phase 1 单 worker 不需要 await），后续要协程化再加 AsyncGameRepository。
- 公开方法尽量与旧 GameStatsManager 的方法签名一致，方便上层无痛切换。
"""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime
from typing import Any, Dict, Iterable, List, Optional, Protocol

import sqlalchemy as sa
from sqlalchemy.engine import Engine
from sqlmodel import Session, select

from app.storage.models import Game, GameLog, GamePlayer


# ========== Protocol ==========


class GameRepository(Protocol):
    def record_game(self, game_record: Dict[str, Any]) -> None: ...
    def save_snapshot(self, game_id: str, snapshot: Dict[str, Any], at: datetime) -> None: ...
    def load_active_snapshots(self) -> List[Dict[str, Any]]: ...
    def mark_recovery_failed(self, game_id: str, reason: str) -> None: ...
    def get_overview(self) -> Dict[str, Any]: ...
    def get_role_stats(self) -> Dict[str, Any]: ...
    def get_personality_stats(self) -> Dict[str, Any]: ...
    def get_model_stats(self) -> Dict[str, Any]: ...
    def get_detailed_stats(self) -> Dict[str, Any]: ...
    def get_history(self, page: int = 1, per_page: int = 20) -> Dict[str, Any]: ...
    def get_game_detail(self, game_id: str) -> Optional[Dict[str, Any]]: ...


# ========== 工具 ==========


def _parse_iso(value: Any) -> Optional[datetime]:
    """把 ISO 字符串（带或不带 Z）解析成 tz-aware datetime；已是 datetime 原样返回。"""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def _serialize_dt(value: Optional[datetime]) -> Optional[str]:
    """统一以 Z 后缀输出，与后端别处约定一致。"""
    if value is None:
        return None
    iso = value.isoformat()
    if iso.endswith("+00:00"):
        return iso[:-6] + "Z"
    return iso


def _ensure_utc(value: Optional[datetime]) -> Optional[datetime]:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


# 已知角色（用于 role_stats 输出时把所有角色都列出来，即使本局没人）
# 与 game_stats.py 的旧 _init_stats 保持一致。
ROLE_KEYS = [
    "狼人", "狼王", "白狼王", "狼美人",
    "村民", "预言家", "女巫", "猎人", "守卫",
    "狐狸", "天使", "丘比特", "白痴", "长老",
]


def _is_round_phase(content: Any) -> bool:
    text = str(content or "")
    return ("夜：天黑请闭眼" in text) or ("开始白天发言环节" in text)


def _effective_total_rounds(stored_rounds: int, phase_contents: Iterable[Any]) -> int:
    phase_rounds = sum(1 for content in phase_contents if _is_round_phase(content))
    return max(int(stored_rounds or 0), phase_rounds)


# ========== SQLite 实现 ==========


class SqliteGameRepository:
    """同步 SQLite 实现。"""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        self._ensure_snapshot_columns()

    def _ensure_snapshot_columns(self) -> None:
        inspector = sa.inspect(self.engine)
        if "games" not in inspector.get_table_names():
            return
        existing = {col["name"] for col in inspector.get_columns("games")}
        statements = []
        if "snapshot" not in existing:
            statements.append("ALTER TABLE games ADD COLUMN snapshot JSON")
        if "snapshot_at" not in existing:
            statements.append("ALTER TABLE games ADD COLUMN snapshot_at DATETIME")
        if "is_active" not in existing:
            statements.append("ALTER TABLE games ADD COLUMN is_active BOOLEAN NOT NULL DEFAULT 1")
        if not statements:
            return
        with self.engine.begin() as conn:
            for statement in statements:
                conn.execute(sa.text(statement))

    def close(self) -> None:
        """释放连接池，便于测试在 tmpdir 上跑完后能删 .db 文件（Windows 必需）。"""
        self.engine.dispose()

    # ---------- 写入 ----------

    def record_game(self, game_record: Dict[str, Any]) -> None:
        """把一局完整记录灌进 games / game_players / game_logs 三张表。

        幂等：同 game_id 重灌会先删旧的对应行再插入，便于 migrate 脚本反复跑。
        """
        game_id = str(game_record.get("game_id") or "")
        if not game_id:
            raise ValueError("game_record 缺少 game_id")

        with Session(self.engine) as session:
            # 幂等清理
            existing = session.get(Game, game_id)
            if existing is not None:
                session.exec(sa.delete(GameLog).where(GameLog.game_id == game_id))
                session.exec(sa.delete(GamePlayer).where(GamePlayer.game_id == game_id))
                session.delete(existing)
                session.flush()

            meta = {
                k: v
                for k, v in {
                    "day_summary": game_record.get("day_summary"),
                    "log_counts": game_record.get("log_counts"),
                    "llm_usage_summary": game_record.get("llm_usage_summary"),
                    "phantom_actions": game_record.get("phantom_actions"),
                }.items()
                if v is not None
            }

            game = Game(
                id=game_id,
                started_at=_parse_iso(game_record.get("start_time")),
                ended_at=_parse_iso(game_record.get("end_time")),
                duration_sec=int(game_record.get("duration") or 0),
                total_players=int(game_record.get("total_players") or 0),
                num_wolves=int(game_record.get("num_wolves") or 0),
                num_humans=int(game_record.get("num_humans") or 0),
                total_rounds=int(game_record.get("total_rounds") or 0),
                winner_camp=game_record.get("winner_camp"),
                raw_record_path=game_record.get("raw_record_path"),
                is_active=False,
                meta=meta,
            )
            session.add(game)

            for player in game_record.get("players") or []:
                session.add(GamePlayer(
                    game_id=game_id,
                    seat=int(player.get("seat") or 0),
                    role=str(player.get("role") or ""),
                    camp=str(player.get("camp") or ""),
                    is_human=bool(player.get("is_human") or False),
                    alive=bool(player.get("alive") if player.get("alive") is not None else True),
                    model_name=player.get("model_name") or None,
                    personality_name=player.get("personality_name") or None,
                    extras={k: v for k, v in player.items() if k not in {
                        "seat", "role", "camp", "is_human", "alive", "model_name", "personality_name"
                    }},
                ))

            # 灌全部日志（public + private 合起来）；按出现顺序记 seq
            logs_combined: List[Dict[str, Any]] = []
            logs_combined.extend(game_record.get("public_logs") or [])
            logs_combined.extend(game_record.get("private_logs") or [])
            if not logs_combined:
                # 兜底：record 只带 logs（未拆 public/private）
                logs_combined = list(game_record.get("logs") or [])

            for seq, log in enumerate(logs_combined):
                session.add(GameLog(
                    game_id=game_id,
                    seq=seq,
                    type=str(log.get("type") or "unknown"),
                    content=str(log.get("content") or ""),
                    seat=log.get("seat") if isinstance(log.get("seat"), int) else None,
                    is_public=bool(log.get("is_public", True)),
                    meta=log.get("meta") or {},
                    created_at=_parse_iso(log.get("timestamp")),
                ))

            session.commit()

    def save_snapshot(self, game_id: str, snapshot: Dict[str, Any], at: datetime) -> None:
        if not game_id:
            raise ValueError("save_snapshot 缺少 game_id")
        is_active = snapshot.get("phase") != "ended"

        with Session(self.engine) as session:
            game = session.get(Game, game_id)
            if game is None:
                game = Game(
                    id=game_id,
                    started_at=_parse_iso(snapshot.get("start_time")),
                    total_players=int(snapshot.get("total_players") or 0),
                    snapshot=snapshot,
                    snapshot_at=at,
                    is_active=is_active,
                    meta={},
                )
                session.add(game)
            else:
                game.snapshot = snapshot
                game.snapshot_at = at
                game.is_active = is_active
                if game.started_at is None:
                    game.started_at = _parse_iso(snapshot.get("start_time"))
                if not game.total_players:
                    game.total_players = int(snapshot.get("total_players") or 0)
            session.commit()

    def load_active_snapshots(self) -> List[Dict[str, Any]]:
        with Session(self.engine) as session:
            rows = session.exec(
                select(Game)
                .where(Game.is_active.is_(True))
                .where(Game.snapshot.isnot(None))
                .order_by(Game.snapshot_at.asc(), Game.id.asc())
            ).all()

        return [
            {"game_id": game.id, "snapshot": game.snapshot, "at": _ensure_utc(game.snapshot_at)}
            for game in rows
        ]

    def mark_recovery_failed(self, game_id: str, reason: str) -> None:
        with Session(self.engine) as session:
            game = session.get(Game, game_id)
            if game is None:
                return
            meta = dict(game.meta or {})
            failures = list(meta.get("recovery_failure") or [])
            failures.append({
                "reason": reason,
                "timestamp": _serialize_dt(datetime.now(UTC)),
            })
            meta["recovery_failure"] = failures
            game.meta = meta
            game.is_active = False
            session.commit()

    # ---------- 聚合查询 ----------

    def _fetch_aggregates(self, session: Session) -> Dict[str, Any]:
        """一次性把全局 + 分组聚合都算出来，避免反复扫表。"""
        games = session.exec(select(Game.id, Game.total_rounds, Game.duration_sec)).all()
        phase_rows = session.exec(
            select(GameLog.game_id, GameLog.content).where(GameLog.type == "phase")
        ).all()
        phase_contents_by_game: Dict[str, List[str]] = defaultdict(list)
        for game_id, content in phase_rows:
            phase_contents_by_game[game_id].append(content)

        total_games = len(games)
        total_rounds = sum(
            _effective_total_rounds(rounds, phase_contents_by_game.get(game_id, []))
            for game_id, rounds, _duration in games
        )
        total_duration = sum(int(duration or 0) for _game_id, _rounds, duration in games)

        wolf_wins = session.exec(
            select(sa.func.count(Game.id)).where(Game.winner_camp.like("%狼人%"))
        ).one()
        good_wins = session.exec(
            select(sa.func.count(Game.id)).where(Game.winner_camp.like("%好人%"))
        ).one()

        # SQLAlchemy 2.0 返回 Row；取标量
        def _scalar(v):
            return v[0] if isinstance(v, tuple) else v

        return {
            "total_games": int(total_games),
            "total_rounds": int(total_rounds),
            "wolf_wins": int(_scalar(wolf_wins)),
            "good_wins": int(_scalar(good_wins)),
            "total_duration": int(total_duration),
        }

    def get_overview(self) -> Dict[str, Any]:
        with Session(self.engine) as session:
            agg = self._fetch_aggregates(session)
        total = agg["total_games"]
        return {
            "total_games": total,
            "total_rounds": agg["total_rounds"],
            "wolf_wins": agg["wolf_wins"],
            "good_wins": agg["good_wins"],
            "wolf_win_rate": (agg["wolf_wins"] / total) if total else 0,
            "good_win_rate": (agg["good_wins"] / total) if total else 0,
            "avg_duration": (agg["total_duration"] / total) if total else 0,
            "avg_rounds": (agg["total_rounds"] / total) if total else 0,
        }

    def get_role_stats(self) -> Dict[str, Any]:
        with Session(self.engine) as session:
            # JOIN games 拿到 winner，按 role 聚合
            rows = session.exec(
                select(
                    GamePlayer.role,
                    sa.func.count(GamePlayer.role).label("games"),
                    sa.func.sum(sa.case((GamePlayer.alive.is_(False), 1), else_=0)).label("deaths"),
                    sa.func.sum(
                        sa.case(
                            (sa.and_(Game.winner_camp.isnot(None),
                                     Game.winner_camp.contains(GamePlayer.camp)), 1),
                            else_=0,
                        )
                    ).label("wins"),
                )
                .select_from(GamePlayer)
                .join(Game, Game.id == GamePlayer.game_id)
                .group_by(GamePlayer.role)
            ).all()

        result = {role: _empty_role_stat() for role in ROLE_KEYS}
        for role, games, deaths, wins in rows:
            games = int(games or 0)
            wins = int(wins or 0)
            deaths = int(deaths or 0)
            stat = result.get(role) or _empty_role_stat()
            stat.update({
                "games": games,
                "wins": wins,
                "deaths": deaths,
                "win_rate": (wins / games) if games else 0,
                "death_rate": (deaths / games) if games else 0,
            })
            result[role] = stat
        return result

    def get_personality_stats(self) -> Dict[str, Any]:
        return self._group_camp_stats(GamePlayer.personality_name)

    def get_model_stats(self) -> Dict[str, Any]:
        return self._group_camp_stats(GamePlayer.model_name)

    def _group_camp_stats(self, group_col) -> Dict[str, Any]:
        with Session(self.engine) as session:
            rows = session.exec(
                select(
                    group_col,
                    GamePlayer.camp,
                    Game.winner_camp,
                    sa.func.count("*").label("n"),
                )
                .select_from(GamePlayer)
                .join(Game, Game.id == GamePlayer.game_id)
                .where(group_col.isnot(None))
                .where(group_col != "")
                .group_by(group_col, GamePlayer.camp, Game.winner_camp)
            ).all()

        accum: Dict[str, Dict[str, int]] = defaultdict(lambda: {
            "games": 0, "wins": 0,
            "wolf_games": 0, "wolf_wins": 0,
            "good_games": 0, "good_wins": 0,
        })
        for name, camp, winner, count in rows:
            count = int(count or 0)
            bucket = accum[name]
            bucket["games"] += count
            is_wolf = "狼人" in (camp or "")
            won = bool(winner) and (camp or "") in winner
            if is_wolf:
                bucket["wolf_games"] += count
                if won:
                    bucket["wolf_wins"] += count
            else:
                bucket["good_games"] += count
                if won:
                    bucket["good_wins"] += count
            if won:
                bucket["wins"] += count

        result: Dict[str, Any] = {}
        for name, stat in accum.items():
            games = stat["games"]
            wolf_games = stat["wolf_games"]
            good_games = stat["good_games"]
            result[name] = {
                **stat,
                "win_rate": (stat["wins"] / games) if games else 0,
                "wolf_win_rate": (stat["wolf_wins"] / wolf_games) if wolf_games else 0,
                "good_win_rate": (stat["good_wins"] / good_games) if good_games else 0,
            }
        return result

    def get_detailed_stats(self) -> Dict[str, Any]:
        return {
            "overview": self.get_overview(),
            "role_stats": self.get_role_stats(),
            "personality_stats": self.get_personality_stats(),
            "model_stats": self.get_model_stats(),
        }

    # ---------- 历史 / 详情 ----------

    def get_history(self, page: int = 1, per_page: int = 20) -> Dict[str, Any]:
        page = max(1, int(page))
        per_page = max(1, int(per_page))
        offset = (page - 1) * per_page

        with Session(self.engine) as session:
            total = int(session.exec(select(sa.func.count(Game.id))).one() or 0)
            rows = session.exec(
                select(Game)
                .order_by(Game.ended_at.is_(None), Game.ended_at.desc(), Game.id.desc())
                .offset(offset)
                .limit(per_page)
            ).all()
            game_ids = [g.id for g in rows]
            players_by_game: Dict[str, List[GamePlayer]] = defaultdict(list)
            phase_contents_by_game: Dict[str, List[str]] = defaultdict(list)
            if game_ids:
                for gp in session.exec(
                    select(GamePlayer).where(GamePlayer.game_id.in_(game_ids))
                ).all():
                    players_by_game[gp.game_id].append(gp)
                for game_id, content in session.exec(
                    select(GameLog.game_id, GameLog.content)
                    .where(GameLog.game_id.in_(game_ids))
                    .where(GameLog.type == "phase")
                ).all():
                    phase_contents_by_game[game_id].append(content)

        games_payload = [
            self._serialize_game(g, players_by_game.get(g.id, []), phase_contents_by_game.get(g.id, []))
            for g in rows
        ]
        pages = (total + per_page - 1) // per_page if total else 1
        return {
            "games": games_payload,
            "total": total,
            "page": page,
            "per_page": per_page,
            "pages": pages,
        }

    def get_game_detail(self, game_id: str) -> Optional[Dict[str, Any]]:
        with Session(self.engine) as session:
            game = session.get(Game, game_id)
            if game is None:
                return None
            players = session.exec(
                select(GamePlayer).where(GamePlayer.game_id == game_id).order_by(GamePlayer.seat)
            ).all()
            logs = session.exec(
                select(GameLog).where(GameLog.game_id == game_id).order_by(GameLog.seq)
            ).all()

        public_logs = [self._serialize_log(l) for l in logs if l.is_public]
        private_logs = [self._serialize_log(l) for l in logs if not l.is_public]
        payload = self._serialize_game(
            game,
            players,
            [log.content for log in logs if log.type == "phase"],
        )
        payload["public_logs"] = public_logs
        payload["private_logs"] = private_logs
        payload["logs"] = public_logs
        return payload

    # ---------- 序列化 ----------

    def _serialize_game(
        self,
        game: Game,
        players: Iterable[GamePlayer],
        phase_contents: Optional[Iterable[Any]] = None,
    ) -> Dict[str, Any]:
        players_payload = [
            {
                "seat": p.seat,
                "role": p.role,
                "camp": p.camp,
                "is_human": p.is_human,
                "alive": p.alive,
                "model_name": p.model_name,
                "personality_name": p.personality_name,
                **(p.extras or {}),
            }
            for p in sorted(players, key=lambda x: x.seat)
        ]
        meta = game.meta or {}
        return {
            "game_id": game.id,
            "start_time": _serialize_dt(game.started_at),
            "end_time": _serialize_dt(game.ended_at),
            "duration": game.duration_sec,
            "total_players": game.total_players,
            "num_wolves": game.num_wolves,
            "num_humans": game.num_humans,
            "winner_camp": game.winner_camp,
            "total_rounds": _effective_total_rounds(game.total_rounds, phase_contents or []),
            "players": players_payload,
            "raw_record_path": game.raw_record_path,
            "day_summary": meta.get("day_summary"),
            "log_counts": meta.get("log_counts"),
            "llm_usage_summary": meta.get("llm_usage_summary"),
            "phantom_actions": meta.get("phantom_actions") or [],
        }

    def _serialize_log(self, log: GameLog) -> Dict[str, Any]:
        return {
            "type": log.type,
            "content": log.content,
            "seat": log.seat,
            "is_public": log.is_public,
            "meta": log.meta or {},
            "timestamp": _serialize_dt(log.created_at),
            "seq": log.seq,
        }


def _empty_role_stat() -> Dict[str, Any]:
    return {
        "games": 0, "wins": 0, "deaths": 0,
        "win_rate": 0, "death_rate": 0,
    }
