"""SQLModel 表定义。

设计约束：
- 字段类型用 sa 通用映射，SQLite 与 PG 都能跑（datetime 带 tz、JSON 用 sa.JSON）。
- 不在这一层做业务逻辑；业务在 Repository。
- 列名一律 snake_case，与前端 JSON 对齐。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

import sqlalchemy as sa
from pydantic import ConfigDict
from sqlmodel import Column, Field, SQLModel


def _json_column() -> Column:
    """SQLite 存 TEXT、PG 存 JSON；后期迁 PG 想升 JSONB 时只改这里。"""
    return Column(sa.JSON, nullable=False, default=dict)


def _datetime_column(nullable: bool = False) -> Column:
    return Column(sa.DateTime(timezone=True), nullable=nullable)


class User(SQLModel, table=True):
    __tablename__ = "users"

    id: Optional[int] = Field(default=None, primary_key=True)
    username: str = Field(sa_column=Column(sa.String(64), unique=True, index=True, nullable=False))
    password_hash: str = Field(sa_column=Column(sa.String(255), nullable=False))
    role: str = Field(default="player", sa_column=Column(sa.String(16), nullable=False, default="player"))
    created_at: datetime = Field(sa_column=_datetime_column())
    last_login_at: Optional[datetime] = Field(default=None, sa_column=_datetime_column(nullable=True))


class Game(SQLModel, table=True):
    __tablename__ = "games"

    id: str = Field(sa_column=Column(sa.String(64), primary_key=True))  # = game_id
    started_at: Optional[datetime] = Field(default=None, sa_column=_datetime_column(nullable=True))
    ended_at: Optional[datetime] = Field(default=None, sa_column=_datetime_column(nullable=True))
    duration_sec: int = Field(default=0, sa_column=Column(sa.Integer, nullable=False, default=0))
    total_players: int = Field(default=0, sa_column=Column(sa.Integer, nullable=False, default=0))
    num_wolves: int = Field(default=0, sa_column=Column(sa.Integer, nullable=False, default=0))
    num_humans: int = Field(default=0, sa_column=Column(sa.Integer, nullable=False, default=0))
    total_rounds: int = Field(default=0, sa_column=Column(sa.Integer, nullable=False, default=0))
    winner_camp: Optional[str] = Field(default=None, sa_column=Column(sa.String(32), nullable=True, index=True))
    end_reason: Optional[str] = Field(default=None, sa_column=Column(sa.String(64), nullable=True, index=True))
    raw_record_path: Optional[str] = Field(default=None, sa_column=Column(sa.String(512), nullable=True))
    snapshot: Optional[Dict[str, Any]] = Field(default=None, sa_column=Column(sa.JSON, nullable=True))
    snapshot_at: Optional[datetime] = Field(default=None, sa_column=_datetime_column(nullable=True))
    is_active: bool = Field(default=True, sa_column=Column(sa.Boolean, nullable=False, default=True))
    # 余下的所有派生数据（day_summary / log_counts / llm_usage_summary / phantom_actions）
    meta: Dict[str, Any] = Field(default_factory=dict, sa_column=_json_column())


class GamePlayer(SQLModel, table=True):
    __tablename__ = "game_players"
    model_config = ConfigDict(protected_namespaces=())

    game_id: str = Field(sa_column=Column(sa.String(64), sa.ForeignKey("games.id", ondelete="CASCADE"), primary_key=True))
    seat: int = Field(sa_column=Column(sa.Integer, primary_key=True))
    role: str = Field(sa_column=Column(sa.String(32), nullable=False, index=True))
    camp: str = Field(sa_column=Column(sa.String(32), nullable=False, index=True))
    is_human: bool = Field(default=False, sa_column=Column(sa.Boolean, nullable=False, default=False))
    alive: bool = Field(default=True, sa_column=Column(sa.Boolean, nullable=False, default=True))
    model_name: Optional[str] = Field(default=None, sa_column=Column(sa.String(128), nullable=True, index=True))
    personality_name: Optional[str] = Field(default=None, sa_column=Column(sa.String(64), nullable=True, index=True))
    extras: Dict[str, Any] = Field(default_factory=dict, sa_column=_json_column())


class GameLog(SQLModel, table=True):
    """对局日志归档。当前由 record_game 在结束时一次性灌入；后续快照流也复用这张表。"""

    __tablename__ = "game_logs"

    id: Optional[int] = Field(default=None, primary_key=True)
    game_id: str = Field(sa_column=Column(sa.String(64), sa.ForeignKey("games.id", ondelete="CASCADE"), index=True, nullable=False))
    seq: int = Field(sa_column=Column(sa.Integer, nullable=False))  # 在该局内的顺序
    type: str = Field(sa_column=Column(sa.String(64), nullable=False, index=True))
    content: str = Field(sa_column=Column(sa.Text, nullable=False))
    seat: Optional[int] = Field(default=None, sa_column=Column(sa.Integer, nullable=True, index=True))
    is_public: bool = Field(default=True, sa_column=Column(sa.Boolean, nullable=False, default=True))
    audience: Optional[List[Dict[str, Any]]] = Field(default=None, sa_column=Column(sa.JSON, nullable=True))
    meta: Dict[str, Any] = Field(default_factory=dict, sa_column=_json_column())
    created_at: Optional[datetime] = Field(default=None, sa_column=_datetime_column(nullable=True))


class RolePortrait(SQLModel, table=True):
    __tablename__ = "role_portraits"
    __table_args__ = (
        sa.Index(
            "uniq_selected_use_per_role",
            "role_code",
            "use_tag",
            unique=True,
            sqlite_where=sa.text("is_selected = 1"),
        ),
        sa.Index("idx_role_portraits_role_use", "role_code", "use_tag"),
        sa.Index("idx_role_portraits_selected", "is_selected"),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    role_code: str = Field(sa_column=Column(sa.String(32), nullable=False, index=True))
    filename: str = Field(sa_column=Column(sa.String(255), nullable=False))
    use_tag: Optional[str] = Field(default=None, sa_column=Column(sa.String(16), nullable=True))
    style_variant: str = Field(sa_column=Column(sa.String(64), nullable=False))
    prompt_hash: str = Field(sa_column=Column(sa.String(40), nullable=False))
    prompt_snapshot: str = Field(sa_column=Column(sa.Text, nullable=False))
    model: str = Field(sa_column=Column(sa.String(64), nullable=False))
    size: str = Field(sa_column=Column(sa.String(16), nullable=False))
    quality: str = Field(sa_column=Column(sa.String(16), nullable=False))
    generated_at: datetime = Field(sa_column=_datetime_column())
    is_selected: bool = Field(default=False, sa_column=Column(sa.Boolean, nullable=False, default=False))
    created_by: Optional[str] = Field(default=None, sa_column=Column(sa.String(64), nullable=True))
    meta: Dict[str, Any] = Field(default_factory=dict, sa_column=_json_column())


class RolePortraitJob(SQLModel, table=True):
    __tablename__ = "role_portrait_jobs"
    __table_args__ = (
        sa.Index("idx_portrait_jobs_status", "status"),
        sa.Index("idx_portrait_jobs_role", "role_code"),
        sa.Index("idx_portrait_jobs_created", "created_at"),
    )

    id: str = Field(sa_column=Column(sa.String(36), primary_key=True))
    role_code: str = Field(sa_column=Column(sa.String(32), nullable=False, index=True))
    style_variant: str = Field(sa_column=Column(sa.String(64), nullable=False))
    prompt_snapshot: str = Field(sa_column=Column(sa.Text, nullable=False))
    model: Optional[str] = Field(default=None, sa_column=Column(sa.String(64), nullable=True))
    size: Optional[str] = Field(default=None, sa_column=Column(sa.String(16), nullable=True))
    quality: Optional[str] = Field(default=None, sa_column=Column(sa.String(16), nullable=True))
    status: str = Field(default="pending", sa_column=Column(sa.String(16), nullable=False, index=True))
    started_at: Optional[datetime] = Field(default=None, sa_column=_datetime_column(nullable=True))
    finished_at: Optional[datetime] = Field(default=None, sa_column=_datetime_column(nullable=True))
    result_portrait_id: Optional[int] = Field(default=None, sa_column=Column(sa.Integer, nullable=True))
    error: Optional[str] = Field(default=None, sa_column=Column(sa.Text, nullable=True))
    created_by: Optional[str] = Field(default=None, sa_column=Column(sa.String(64), nullable=True))
    created_at: datetime = Field(sa_column=_datetime_column())
