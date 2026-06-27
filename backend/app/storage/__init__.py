"""持久化层：SQLModel 表、Repository 接口、SQLite 实现。

Phase 1：SQLite + sync sqlmodel，足够单 worker。
Phase 3 切 PG 时只换 connection string + alembic 迁移，schema 已经做了兼容。
"""
