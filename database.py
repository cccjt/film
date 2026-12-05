"""数据库引擎与初始化。

SQLite 要点：
- WAL 模式：采集器多线程写入与 API 读取可并发，减少 database is locked；
- check_same_thread=False：FastAPI 线程池 + 采集线程池共用引擎；
- busy_timeout：写冲突时等待而非立即报错。

MySQL 要点：utf8mb4 字符集（中文/emoji）、连接回收防 "server has gone away"。
"""
from __future__ import annotations

import logging
from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker

from config import settings

log = logging.getLogger("move.db")

IS_SQLITE = settings.database_url.startswith("sqlite")

_connect_args: dict = {}
if IS_SQLITE:
    _connect_args = {"check_same_thread": False, "timeout": 30}

_engine_kwargs: dict = {"connect_args": _connect_args, "pool_pre_ping": True, "echo": False}
if not IS_SQLITE:
    # MySQL：连接回收 + 字符集，避免长时间空闲被服务端断开
    _engine_kwargs["pool_recycle"] = 3600
    _connect_args.update({"charset": "utf8mb4", "connect_timeout": 10})

engine = create_engine(settings.database_url, **_engine_kwargs)

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


if IS_SQLITE:

    @event.listens_for(engine, "connect")
    def _sqlite_pragma(dbapi_conn, _):  # noqa: ANN001
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA synchronous=NORMAL")
        cur.execute("PRAGMA busy_timeout=30000")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()


def init_db() -> None:
    """建表（MySQL/SQLite 通用；补列仅 SQLite 支持）。"""
    # 延迟导入避免循环
    from models import Base

    Base.metadata.create_all(engine)
    if IS_SQLITE:
        _ensure_columns()
    log.info("数据库初始化完成：%s", settings.database_url)


def _ensure_columns() -> None:
    """对已存在的表按模型补新增列（SQLite ALTER TABLE ADD COLUMN，不删不改旧列）。"""
    from models import Base

    with engine.begin() as conn:
        for table in Base.metadata.sorted_tables:
            rows = conn.execute(text(f"PRAGMA table_info({table.name})")).fetchall()
            if not rows:
                continue
            existing = {r[1] for r in rows}
            for column in table.columns:
                if column.name in existing:
                    continue
                col_type = column.type.compile(engine.dialect)
                default = ""
                if column.default is not None and column.default.is_scalar:
                    default = f" DEFAULT {column.default.arg!r}"
                conn.execute(text(f"ALTER TABLE {table.name} ADD COLUMN {column.name} {col_type}{default}"))
                log.info("补列 %s.%s", table.name, column.name)


@contextmanager
def session_scope() -> Iterator[Session]:
    """短事务会话：提交或回滚后关闭，供采集器等非请求线程使用。"""
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_db() -> Iterator[Session]:
    """FastAPI 依赖：请求级会话。"""
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
