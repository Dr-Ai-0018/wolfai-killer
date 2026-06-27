"""数据库引擎与会话工厂。

单 worker 阶段用同步 SQLAlchemy 引擎足够；后续要换 PG 时只改 connection string，
要上多 worker 再考虑异步引擎或连接池策略。
"""

from __future__ import annotations

import os
from typing import Iterator

import sqlalchemy as sa
from sqlalchemy.engine import Engine
from sqlmodel import Session, SQLModel

# 触发表注册：必须 import 一次，SQLModel.metadata 才知道这些表。
from app.storage import models  # noqa: F401


def build_sqlite_url(db_path: str) -> str:
    """把绝对路径转成 SQLite URL。Windows 反斜杠需要换正斜杠。"""
    normalized = db_path.replace("\\", "/")
    return f"sqlite:///{normalized}"


def create_engine(db_path: str, *, echo: bool = False) -> Engine:
    """创建同步 SQLite 引擎，开 WAL 模式提升并发读。"""
    os.makedirs(os.path.dirname(db_path) or ".", exist_ok=True)
    url = build_sqlite_url(db_path)
    engine = sa.create_engine(
        url,
        echo=echo,
        future=True,
        connect_args={"check_same_thread": False},
    )

    @sa.event.listens_for(engine, "connect")
    def _enable_wal(dbapi_connection, _):
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA synchronous=NORMAL")
        finally:
            cursor.close()

    return engine


def init_db(engine: Engine) -> None:
    """按需建表。已有表不会被改写。"""
    SQLModel.metadata.create_all(engine)


def session_scope(engine: Engine) -> Iterator[Session]:
    """简易上下文：with session_scope(engine) as s: ..."""
    session = Session(engine)
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
