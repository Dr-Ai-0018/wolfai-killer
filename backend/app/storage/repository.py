"""GameRepository 抽象 + SQLite 实现。

设计意图：
- 把 game_stats.py 当年那种"在 Python 内存里手撸聚合字典 + JSON 散写"换成 SQL 聚合。
- 接口同步（Phase 1 单 worker 不需要 await），后续要协程化再加 AsyncGameRepository。
- 公开方法尽量与旧 GameStatsManager 的方法签名一致，方便上层无痛切换。
"""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any, Dict, Iterable, List, Optional, Protocol

import sqlalchemy as sa
from sqlalchemy.engine import Engine
from sqlmodel import Session, select

from app.domain.catalog import PERSONALITIES, ROLE_CODE_MAP
from app.domain.log_audience import normalize_log_entry
from app.storage.models import Game, GameLog, GamePlayer


# ========== Protocol ==========


class GameRepository(Protocol):
    def record_game(self, game_record: Dict[str, Any]) -> None: ...
    def save_snapshot(self, game_id: str, snapshot: Dict[str, Any], at: datetime) -> None: ...
    def load_active_snapshots(self) -> List[Dict[str, Any]]: ...
    def list_recovery_records(self) -> List[Dict[str, Any]]: ...
    def mark_recovery_failed(self, game_id: str, reason: str) -> None: ...
    def abandon_recovery(self, game_id: str, reason: str) -> Optional[Dict[str, Any]]: ...
    def record_recovery_admin_audit(self, game_id: str, entry: Dict[str, Any]) -> Optional[Dict[str, Any]]: ...
    def get_overview(self) -> Dict[str, Any]: ...
    def get_role_stats(self) -> Dict[str, Any]: ...
    def get_personality_stats(self) -> Dict[str, Any]: ...
    def get_model_stats(self) -> Dict[str, Any]: ...
    def get_timeline(self, granularity: str = "day", limit: int = 60) -> List[Dict[str, Any]]: ...
    def get_distributions(self) -> Dict[str, Any]: ...
    def get_llm_stats(self) -> Dict[str, Any]: ...
    def get_detailed_stats(self) -> Dict[str, Any]: ...
    def get_history(self, page: int = 1, per_page: int = 20) -> Dict[str, Any]: ...
    def get_game_detail(self, game_id: str) -> Optional[Dict[str, Any]]: ...
    def get_archive_dashboard(self) -> Dict[str, Any]: ...
    def tag_game(self, game_id: str, tags: List[str], if_updated_at: Optional[str]) -> Dict[str, Any]: ...
    def delete_game(self, game_id: str, if_updated_at: Optional[str] = None) -> Optional[Dict[str, Any]]: ...
    def export_game(self, game_id: str) -> Optional[Dict[str, Any]]: ...
    def cleanup_games(
        self,
        older_than_days: Optional[int] = None,
        keep_last_n: Optional[int] = None,
        dry_run: bool = True,
        if_updated_at: Optional[str] = None,
    ) -> Dict[str, Any]: ...
    def tail_logs(
        self,
        *,
        log_type: Optional[str] = None,
        seat: Optional[int] = None,
        game_id: Optional[str] = None,
        level: Optional[str] = None,
        search: Optional[str] = None,
        limit: int = 200,
    ) -> List[Dict[str, Any]]: ...
    def get_latest_error(self) -> Optional[Dict[str, Any]]: ...


# ========== 工具 ==========


class OptimisticLockError(Exception):
    """Raised when an admin write uses a stale if_updated_at token."""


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
    """统一以 ISO8601 UTC + Z 后缀输出，避免前端猜时区。"""
    value = _ensure_utc(value)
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


def _archive_updated_at(game: Game) -> str:
    meta = game.meta or {}
    updated = (
        _parse_iso(meta.get("admin_updated_at"))
        or _ensure_utc(game.ended_at)
        or _ensure_utc(game.snapshot_at)
        or _ensure_utc(game.started_at)
        or datetime.fromtimestamp(0, tz=UTC)
    )
    return _serialize_dt(updated) or "1970-01-01T00:00:00Z"


def _collection_updated_at(games: Iterable[Game]) -> str:
    latest = datetime.fromtimestamp(0, tz=UTC)
    for game in games:
        parsed = _parse_iso(_archive_updated_at(game))
        if parsed is not None and _ensure_utc(parsed) > latest:
            latest = _ensure_utc(parsed)
    return _serialize_dt(latest) or "1970-01-01T00:00:00Z"


def _require_fresh(current: str, if_updated_at: Optional[str]) -> None:
    if if_updated_at is not None and if_updated_at != current:
        raise OptimisticLockError("资源已被其他管理员更新，请刷新后重试")


# 已知角色（用于 role_stats 输出时把所有角色都列出来，即使本局没人）
# 与 game_stats.py 的旧 _init_stats 保持一致。
ROLE_KEYS = [
    "狼人", "狼王", "白狼王", "狼美人",
    "村民", "预言家", "女巫", "猎人", "守卫",
    "狐狸", "天使", "丘比特", "白痴", "长老",
]

ROLE_NAME_TO_CODE = {role.value: code for code, role in ROLE_CODE_MAP.items()}
for _role_name in ROLE_NAME_TO_CODE:
    if _role_name not in ROLE_KEYS:
        ROLE_KEYS.append(_role_name)
PERSONALITY_NAME_TO_CODE = {p.name: p.code for p in PERSONALITIES}
DURATION_BUCKET_WIDTH_S = 600


def _is_round_phase(content: Any) -> bool:
    """只匹配夜的开始，避免昼夜各算一次。"""
    text = str(content or "")
    return "夜：天黑请闭眼" in text


def _effective_total_rounds(stored_rounds: int, phase_contents: Iterable[Any]) -> int:
    phase_rounds = sum(1 for content in phase_contents if _is_round_phase(content))
    return max(int(stored_rounds or 0), phase_rounds)


def _effective_duration_sec(
    stored_duration: Any,
    started_at: Optional[datetime],
    ended_at: Optional[datetime],
) -> int:
    duration = int(stored_duration or 0)
    if duration > 0:
        return duration

    start = _ensure_utc(started_at)
    end = _ensure_utc(ended_at)
    if start is None or end is None:
        return 0
    return max(0, int((end - start).total_seconds()))


def _winner_counts(winner: Optional[str]) -> Dict[str, int]:
    return {
        "wolf_wins": 1 if "狼人" in (winner or "") else 0,
        "good_wins": 1 if "好人" in (winner or "") else 0,
    }


# ========== SQLite 实现 ==========


class SqliteGameRepository:
    """同步 SQLite 实现。"""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        self._ensure_schema_columns()

    def _ensure_schema_columns(self) -> None:
        inspector = sa.inspect(self.engine)
        table_names = set(inspector.get_table_names())
        statements = []
        if "games" in table_names:
            existing = {col["name"] for col in inspector.get_columns("games")}
            if "snapshot" not in existing:
                statements.append("ALTER TABLE games ADD COLUMN snapshot JSON")
            if "snapshot_at" not in existing:
                statements.append("ALTER TABLE games ADD COLUMN snapshot_at DATETIME")
            if "is_active" not in existing:
                statements.append("ALTER TABLE games ADD COLUMN is_active BOOLEAN NOT NULL DEFAULT 1")
            if "end_reason" not in existing:
                statements.append("ALTER TABLE games ADD COLUMN end_reason VARCHAR(64)")
        if "game_logs" in table_names:
            log_columns = {col["name"] for col in inspector.get_columns("game_logs")}
            if "audience" not in log_columns:
                statements.append("ALTER TABLE game_logs ADD COLUMN audience JSON")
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
                    "takeover_log": game_record.get("takeover_log"),
                }.items()
                if v is not None
            }
            winner_camp = game_record.get("winner_camp")
            end_reason = game_record.get("end_reason") or (
                "completed" if winner_camp else None
            )

            game = Game(
                id=game_id,
                started_at=_parse_iso(game_record.get("start_time")),
                ended_at=_parse_iso(game_record.get("end_time")),
                duration_sec=int(game_record.get("duration") or 0),
                total_players=int(game_record.get("total_players") or 0),
                num_wolves=int(game_record.get("num_wolves") or 0),
                num_humans=int(game_record.get("num_humans") or 0),
                total_rounds=int(game_record.get("total_rounds") or 0),
                winner_camp=winner_camp,
                end_reason=end_reason,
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

            # 原始日志按 audience 拆桶保存；合并入库时恢复原始发生顺序。
            logs_combined: List[Dict[str, Any]] = []
            logs_combined.extend(game_record.get("public_logs") or [])
            logs_combined.extend(game_record.get("private_logs") or [])
            if not logs_combined:
                # 兜底：record 只带 logs（未拆 public/private）
                logs_combined = list(game_record.get("logs") or [])

            original_seq = [log.get("seq") for log in logs_combined]
            if all(isinstance(seq, int) and not isinstance(seq, bool) for seq in original_seq) and len(set(original_seq)) == len(original_seq):
                logs_combined.sort(key=lambda log: log["seq"])

            for seq, log in enumerate(logs_combined):
                normalized_log = normalize_log_entry(log)
                session.add(GameLog(
                    game_id=game_id,
                    seq=seq,
                    type=str(normalized_log.get("type") or "unknown"),
                    content=str(normalized_log.get("content") or ""),
                    seat=normalized_log.get("seat") if isinstance(normalized_log.get("seat"), int) else None,
                    is_public=bool(normalized_log.get("is_public", True)),
                    audience=normalized_log.get("audience"),
                    meta=normalized_log.get("meta") or {},
                    created_at=_parse_iso(normalized_log.get("timestamp") or normalized_log.get("time")),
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

    def list_recovery_records(self) -> List[Dict[str, Any]]:
        """Return persisted recovery records without projecting private snapshot fields."""
        with Session(self.engine) as session:
            rows = session.exec(
                select(Game)
                .where(Game.snapshot.isnot(None))
                .order_by(Game.snapshot_at.desc(), Game.id.asc())
            ).all()

        records: List[Dict[str, Any]] = []
        for game in rows:
            meta = dict(game.meta or {})
            if not game.is_active and not (
                meta.get("recovery_abandoned_at")
                or meta.get("recovery_failure")
                or meta.get("recovery_admin_audit")
            ):
                continue
            records.append({
                "game_id": game.id,
                "snapshot": game.snapshot,
                "at": _ensure_utc(game.snapshot_at),
                "is_active": bool(game.is_active),
                "meta": meta,
            })
        return records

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

    def abandon_recovery(self, game_id: str, reason: str) -> Optional[Dict[str, Any]]:
        """Deactivate a recoverable snapshot without recording a fake winner or deleting evidence."""
        cleaned_game_id = str(game_id or "").strip()
        cleaned_reason = str(reason or "").strip()
        if not cleaned_game_id:
            raise ValueError("abandon_recovery 缺少 game_id")
        if not cleaned_reason:
            raise ValueError("abandon_recovery 缺少 reason")

        with Session(self.engine) as session:
            game = session.get(Game, cleaned_game_id)
            if game is None:
                return None
            if game.snapshot is None:
                raise ValueError("对局没有可放弃的恢复快照")

            meta = dict(game.meta or {})
            existing_at = meta.get("recovery_abandoned_at")
            existing_reason = meta.get("recovery_abandoned_reason")
            changed = bool(game.is_active)
            if changed:
                abandoned_at = _serialize_dt(datetime.now(UTC))
                meta["recovery_abandoned_at"] = abandoned_at
                meta["recovery_abandoned_reason"] = cleaned_reason
                game.meta = meta
                game.is_active = False
                session.add(game)
                session.commit()
            else:
                abandoned_at = existing_at

            snapshot = dict(game.snapshot or {})
            return {
                "game_id": game.id,
                "changed": changed,
                "is_active": bool(game.is_active),
                "phase": snapshot.get("phase"),
                "snapshot_at": _serialize_dt(_ensure_utc(game.snapshot_at)),
                "total_players": int(game.total_players or snapshot.get("total_players") or 0),
                "recovery_abandoned_at": abandoned_at,
                "recovery_abandoned_reason": cleaned_reason if changed else existing_reason,
            }

    def record_recovery_admin_audit(self, game_id: str, entry: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Append a bounded, secret-free audit entry for online recovery administration."""
        cleaned_game_id = str(game_id or "").strip()
        if not cleaned_game_id:
            raise ValueError("record_recovery_admin_audit 缺少 game_id")

        safe_entry = {
            "action": str(entry.get("action") or "").strip(),
            "actor": str(entry.get("actor") or "admin").strip() or "admin",
            "outcome": str(entry.get("outcome") or "").strip(),
            "reason": str(entry.get("reason") or "").strip() or None,
            "timestamp": _serialize_dt(datetime.now(UTC)),
        }
        if not safe_entry["action"] or not safe_entry["outcome"]:
            raise ValueError("恢复审计缺少 action 或 outcome")

        with Session(self.engine) as session:
            game = session.get(Game, cleaned_game_id)
            if game is None:
                return None
            meta = dict(game.meta or {})
            audit = list(meta.get("recovery_admin_audit") or [])
            audit.append(safe_entry)
            meta["recovery_admin_audit"] = audit[-50:]
            game.meta = meta
            session.add(game)
            session.commit()
        return safe_entry

    # ---------- 聚合查询 ----------

    def _fetch_aggregates(self, session: Session) -> Dict[str, Any]:
        """一次性把全局 + 分组聚合都算出来，避免反复扫表。"""
        games = session.exec(
            select(Game.id, Game.total_rounds, Game.duration_sec, Game.started_at, Game.ended_at)
        ).all()
        phase_rows = session.exec(
            select(GameLog.game_id, GameLog.content).where(GameLog.type == "phase")
        ).all()
        phase_contents_by_game: Dict[str, List[str]] = defaultdict(list)
        for game_id, content in phase_rows:
            phase_contents_by_game[game_id].append(content)

        total_games = len(games)
        total_rounds = sum(
            _effective_total_rounds(rounds, phase_contents_by_game.get(game_id, []))
            for game_id, rounds, _duration, _started_at, _ended_at in games
        )
        total_duration = sum(
            _effective_duration_sec(duration, started_at, ended_at)
            for _game_id, _rounds, duration, started_at, ended_at in games
        )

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
            "avg_duration_s": (agg["total_duration"] / total) if total else 0,
            "avg_rounds": (agg["total_rounds"] / total) if total else 0,
            "units": {
                "avg_duration": "seconds",
                "avg_duration_s": "seconds",
                "timestamps": "ISO8601 UTC",
            },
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

        result = {
            role: {**_empty_role_stat(), "role_code": ROLE_NAME_TO_CODE.get(role) or role}
            for role in ROLE_KEYS
        }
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
                "role_code": ROLE_NAME_TO_CODE.get(role) or role,
            })
            result[role] = stat
        return result

    def get_personality_stats(self) -> Dict[str, Any]:
        return self._group_camp_stats(
            GamePlayer.personality_name,
            code_field="personality_code",
            code_lookup=PERSONALITY_NAME_TO_CODE,
        )

    def get_model_stats(self) -> Dict[str, Any]:
        return self._group_camp_stats(GamePlayer.model_name)

    def _group_camp_stats(
        self,
        group_col,
        *,
        code_field: Optional[str] = None,
        code_lookup: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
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
            if code_field is not None:
                result[name][code_field] = (code_lookup or {}).get(name) or name
        return result

    def get_timeline(self, granularity: str = "day", limit: int = 60) -> List[Dict[str, Any]]:
        granularity = (granularity or "day").lower()
        limit = max(1, min(int(limit or 60), 500))

        with Session(self.engine) as session:
            if granularity == "game":
                games = session.exec(
                    select(Game)
                    .where(Game.ended_at.isnot(None))
                    .order_by(Game.ended_at.is_(None), Game.ended_at.desc(), Game.id.desc())
                    .limit(limit)
                ).all()
                game_ids = [g.id for g in games]
                phase_contents_by_game = self._phase_contents_for_games(session, game_ids)
                return [
                    {
                        "game_id": game.id,
                        "ended_at": _serialize_dt(game.ended_at),
                        "winner": game.winner_camp,
                        "end_reason": game.end_reason,
                        "rounds": _effective_total_rounds(
                            game.total_rounds,
                            phase_contents_by_game.get(game.id, []),
                        ),
                        "duration_s": _effective_duration_sec(
                            game.duration_sec,
                            game.started_at,
                            game.ended_at,
                        ),
                        "total_players": int(game.total_players or 0),
                    }
                    for game in games
                ]

            games = session.exec(
                select(Game).where(Game.ended_at.isnot(None)).order_by(Game.ended_at.asc(), Game.id.asc())
            ).all()
            game_ids = [g.id for g in games]
            phase_contents_by_game = self._phase_contents_for_games(session, game_ids)

        by_day: Dict[str, Dict[str, Any]] = {}
        for game in games:
            ended_at = _ensure_utc(game.ended_at)
            if ended_at is None:
                continue
            day = ended_at.date().isoformat()
            bucket = by_day.setdefault(day, {
                "date": day,
                "games": 0,
                "wolf_wins": 0,
                "good_wins": 0,
                "_rounds": 0,
            })
            bucket["games"] += 1
            bucket["_rounds"] += _effective_total_rounds(
                game.total_rounds,
                phase_contents_by_game.get(game.id, []),
            )
            wins = _winner_counts(game.winner_camp)
            bucket["wolf_wins"] += wins["wolf_wins"]
            bucket["good_wins"] += wins["good_wins"]

        return [
            {
                "date": day,
                "games": item["games"],
                "wolf_wins": item["wolf_wins"],
                "good_wins": item["good_wins"],
                "avg_rounds": (item["_rounds"] / item["games"]) if item["games"] else 0,
            }
            for day, item in sorted(by_day.items())
        ]

    def get_distributions(self) -> Dict[str, Any]:
        with Session(self.engine) as session:
            games = session.exec(
                select(Game.id, Game.total_rounds, Game.duration_sec, Game.started_at, Game.ended_at)
            ).all()
            phase_contents_by_game = self._phase_contents_for_games(
                session,
                [game_id for game_id, _r, _d, _s, _e in games],
            )

        round_buckets: Dict[int, int] = defaultdict(int)
        duration_buckets: Dict[int, int] = defaultdict(int)
        for game_id, rounds, duration, started_at, ended_at in games:
            effective_rounds = _effective_total_rounds(rounds, phase_contents_by_game.get(game_id, []))
            round_buckets[int(effective_rounds)] += 1
            duration_s = _effective_duration_sec(duration, started_at, ended_at)
            duration_bucket = (duration_s // DURATION_BUCKET_WIDTH_S) * DURATION_BUCKET_WIDTH_S
            duration_buckets[duration_bucket] += 1

        return {
            "rounds": [
                {"bucket": bucket, "count": count}
                for bucket, count in sorted(round_buckets.items())
            ],
            "duration": [
                {"bucket_s": bucket, "count": count}
                for bucket, count in sorted(duration_buckets.items())
            ],
            "duration_bucket_width_s": DURATION_BUCKET_WIDTH_S,
            "units": {
                "rounds.bucket": "rounds",
                "duration.bucket_s": "seconds",
            },
        }

    def get_llm_stats(self) -> Dict[str, Any]:
        with Session(self.engine) as session:
            rows = session.exec(
                select(GameLog.type, GameLog.meta)
                .where(GameLog.type.in_(["llm_trace", "llm_failure"]))
            ).all()

        result: Dict[str, Dict[str, Any]] = defaultdict(lambda: {"calls": 0, "failures": 0})
        for log_type, meta in rows:
            meta = meta or {}
            model = str(meta.get("model") or meta.get("model_name") or "").strip()
            if not model:
                continue
            result[model]["calls"] += 1
            if log_type == "llm_failure":
                result[model]["failures"] += 1

        return {
            model: {
                **stat,
                "failure_rate": (stat["failures"] / stat["calls"]) if stat["calls"] else 0,
            }
            for model, stat in sorted(result.items())
        }

    def _phase_contents_for_games(self, session: Session, game_ids: Iterable[str]) -> Dict[str, List[str]]:
        ids = [game_id for game_id in game_ids if game_id]
        if not ids:
            return {}
        phase_contents_by_game: Dict[str, List[str]] = defaultdict(list)
        for game_id, content in session.exec(
            select(GameLog.game_id, GameLog.content)
            .where(GameLog.game_id.in_(ids))
            .where(GameLog.type == "phase")
        ).all():
            phase_contents_by_game[game_id].append(content)
        return phase_contents_by_game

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

    # ---------- 管理归档 / 日志 ----------

    def get_archive_dashboard(self) -> Dict[str, Any]:
        with Session(self.engine) as session:
            games = session.exec(select(Game)).all()
            rows = session.exec(
                select(GamePlayer.role, GamePlayer.model_name, sa.func.count("*"))
                .group_by(GamePlayer.role, GamePlayer.model_name)
            ).all()

        now = datetime.now(UTC)
        recent_cutoff = now - timedelta(days=7)
        camp_distribution = {"wolf_wins": 0, "good_wins": 0, "other": 0}
        total_duration = 0
        duration_count = 0
        for game in games:
            if "狼人" in (game.winner_camp or ""):
                camp_distribution["wolf_wins"] += 1
            elif "好人" in (game.winner_camp or ""):
                camp_distribution["good_wins"] += 1
            else:
                camp_distribution["other"] += 1
            duration = _effective_duration_sec(game.duration_sec, game.started_at, game.ended_at)
            if duration:
                total_duration += duration
                duration_count += 1

        role_counts: Dict[str, int] = defaultdict(int)
        model_counts: Dict[str, int] = defaultdict(int)
        for role, model, count in rows:
            if role:
                role_counts[str(role)] += int(count or 0)
            if model:
                model_counts[str(model)] += int(count or 0)

        return {
            "total_archives": len(games),
            "recent_7d": sum(
                1 for game in games
                if (ended := _ensure_utc(game.ended_at)) is not None and ended >= recent_cutoff
            ),
            "avg_duration_s": (total_duration / duration_count) if duration_count else 0,
            "camp_distribution": camp_distribution,
            "role_counts": dict(sorted(role_counts.items())),
            "model_counts": dict(sorted(model_counts.items())),
            "updated_at": _collection_updated_at(games),
        }

    def tag_game(self, game_id: str, tags: List[str], if_updated_at: Optional[str]) -> Dict[str, Any]:
        cleaned_tags = []
        seen = set()
        for tag in tags:
            text = str(tag or "").strip()
            if text and text not in seen:
                cleaned_tags.append(text)
                seen.add(text)

        with Session(self.engine) as session:
            game = session.get(Game, game_id)
            if game is None:
                return {}
            _require_fresh(_archive_updated_at(game), if_updated_at)
            meta = dict(game.meta or {})
            meta["tags"] = cleaned_tags
            meta["admin_updated_at"] = _serialize_dt(datetime.now(UTC))
            game.meta = meta
            session.add(game)
            session.commit()
            session.refresh(game)
            return self._serialize_game_for_admin(session, game)

    def delete_game(self, game_id: str, if_updated_at: Optional[str] = None) -> Optional[Dict[str, Any]]:
        with Session(self.engine) as session:
            game = session.get(Game, game_id)
            if game is None:
                return None
            _require_fresh(_archive_updated_at(game), if_updated_at)
            snapshot = self._serialize_game_for_admin(session, game, include_private=True)
            session.exec(sa.delete(GameLog).where(GameLog.game_id == game_id))
            session.exec(sa.delete(GamePlayer).where(GamePlayer.game_id == game_id))
            session.delete(game)
            session.commit()
            return snapshot

    def export_game(self, game_id: str) -> Optional[Dict[str, Any]]:
        with Session(self.engine) as session:
            game = session.get(Game, game_id)
            if game is None:
                return None
            return self._serialize_game_for_admin(session, game, include_private=True)

    def cleanup_games(
        self,
        older_than_days: Optional[int] = None,
        keep_last_n: Optional[int] = None,
        dry_run: bool = True,
        if_updated_at: Optional[str] = None,
    ) -> Dict[str, Any]:
        if older_than_days is None and keep_last_n is None:
            raise ValueError("older_than_days 和 keep_last_n 至少提供一个")
        if older_than_days is not None and older_than_days < 0:
            raise ValueError("older_than_days 不能为负数")
        if keep_last_n is not None and keep_last_n < 0:
            raise ValueError("keep_last_n 不能为负数")

        with Session(self.engine) as session:
            games = session.exec(
                select(Game).order_by(Game.ended_at.is_(None), Game.ended_at.desc(), Game.id.desc())
            ).all()
            _require_fresh(_collection_updated_at(games), if_updated_at)
            candidates = list(games)

            if older_than_days is not None:
                cutoff = datetime.now(UTC) - timedelta(days=older_than_days)
                candidates = [
                    game for game in candidates
                    if (ended := _ensure_utc(game.ended_at)) is not None and ended < cutoff
                ]
            if keep_last_n is not None:
                kept_ids = {game.id for game in games[:keep_last_n]}
                candidates = [game for game in candidates if game.id not in kept_ids]

            deleted = [self._serialize_game_for_admin(session, game, include_private=True) for game in candidates]
            if not dry_run:
                for game in candidates:
                    session.exec(sa.delete(GameLog).where(GameLog.game_id == game.id))
                    session.exec(sa.delete(GamePlayer).where(GamePlayer.game_id == game.id))
                    session.delete(game)
                session.commit()

            deleted_ids = {item["game_id"] for item in deleted}
            remaining = [game for game in games if dry_run or game.id not in deleted_ids]
            return {
                "success": True,
                "dry_run": dry_run,
                "matched": len(deleted),
                "deleted": deleted,
                "updated_at": _collection_updated_at(remaining),
            }

    def tail_logs(
        self,
        *,
        log_type: Optional[str] = None,
        seat: Optional[int] = None,
        game_id: Optional[str] = None,
        level: Optional[str] = None,
        search: Optional[str] = None,
        limit: int = 200,
    ) -> List[Dict[str, Any]]:
        limit = max(1, min(int(limit or 200), 500))
        with Session(self.engine) as session:
            query = select(GameLog)
            if log_type:
                query = query.where(GameLog.type == log_type)
            if seat is not None:
                query = query.where(GameLog.seat == seat)
            if game_id:
                query = query.where(GameLog.game_id == game_id)
            if level:
                query = query.where(sa.func.lower(GameLog.type).contains(level.lower()))
            if search:
                query = query.where(GameLog.content.contains(search))
            rows = session.exec(
                query.order_by(GameLog.created_at.desc(), GameLog.id.desc()).limit(limit)
            ).all()
        return [self._serialize_log_for_admin(log) for log in rows]

    def get_latest_error(self) -> Optional[Dict[str, Any]]:
        with Session(self.engine) as session:
            log = session.exec(
                select(GameLog)
                .where(GameLog.type.in_(["llm_failure", "error"]))
                .order_by(GameLog.created_at.desc(), GameLog.id.desc())
                .limit(1)
            ).first()
        return self._serialize_log_for_admin(log) if log is not None else None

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
            "duration": _effective_duration_sec(game.duration_sec, game.started_at, game.ended_at),
            "total_players": game.total_players,
            "num_wolves": game.num_wolves,
            "num_humans": game.num_humans,
            "winner_camp": game.winner_camp,
            "end_reason": game.end_reason,
            "total_rounds": _effective_total_rounds(game.total_rounds, phase_contents or []),
            "players": players_payload,
            "raw_record_path": game.raw_record_path,
            "day_summary": meta.get("day_summary"),
            "log_counts": meta.get("log_counts"),
            "llm_usage_summary": meta.get("llm_usage_summary"),
            "phantom_actions": meta.get("phantom_actions") or [],
            "takeover_log": meta.get("takeover_log") or [],
        }

    def _serialize_log(self, log: GameLog) -> Dict[str, Any]:
        return normalize_log_entry({
            "type": log.type,
            "content": log.content,
            "seat": log.seat,
            "is_public": log.is_public,
            "audience": log.audience,
            "meta": log.meta or {},
            "timestamp": _serialize_dt(log.created_at),
            "seq": log.seq,
        })

    def _serialize_game_for_admin(
        self,
        session: Session,
        game: Game,
        *,
        include_private: bool = False,
    ) -> Dict[str, Any]:
        players = session.exec(
            select(GamePlayer).where(GamePlayer.game_id == game.id).order_by(GamePlayer.seat)
        ).all()
        logs = session.exec(
            select(GameLog).where(GameLog.game_id == game.id).order_by(GameLog.seq)
        ).all()
        payload = self._serialize_game(game, players, [log.content for log in logs if log.type == "phase"])
        payload["meta"] = game.meta or {}
        payload["tags"] = list((game.meta or {}).get("tags") or [])
        payload["updated_at"] = _archive_updated_at(game)
        payload["public_logs"] = [self._serialize_log(log) for log in logs if log.is_public]
        if include_private:
            payload["private_logs"] = [self._serialize_log(log) for log in logs if not log.is_public]
            payload["all_logs"] = [self._serialize_log_for_admin(log) for log in logs]
        return payload

    def _serialize_log_for_admin(self, log: GameLog) -> Dict[str, Any]:
        payload = self._serialize_log(log)
        payload["id"] = log.id
        payload["game_id"] = log.game_id
        return payload


def _empty_role_stat() -> Dict[str, Any]:
    return {
        "games": 0, "wins": 0, "deaths": 0,
        "win_rate": 0, "death_rate": 0,
    }
