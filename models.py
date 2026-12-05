"""ORM 模型：表名与列名同旧 MySQL 库一一对应，保证迁移脚本可直搬。

- video_item          影片（tags/language/actors/play_sources 为 JSON 列）
- video_category      分类（type_id + site_id 唯一；site_id 为空表示全局分类）
- video_collector_site 采集站（pending_pages 为 JSON 列）
- admin_session       迷你后台登录会话（Python 版新增，旧库无此表）

时间列一律存 UTC naive datetime，输出时转 ISO-8601 UTC。
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Video(Base):
    __tablename__ = "video_item"
    __table_args__ = (
        Index("ix_video_item_title", "title"),
        Index("ix_video_item_status_category_year", "status", "category", "year"),
        Index("ix_video_item_source_id", "source_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    legacy_id: Mapped[str | None] = mapped_column(String(64), nullable=True)

    title: Mapped[str] = mapped_column(String(255), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    cover_image: Mapped[str] = mapped_column(String(512), default="")
    category: Mapped[str] = mapped_column(String(64), default="其他")
    episodes: Mapped[str] = mapped_column(String(128), default="")
    region: Mapped[str] = mapped_column(String(128), default="")
    director: Mapped[str] = mapped_column(String(512), default="")
    status: Mapped[str] = mapped_column(String(32), default="published")
    # play_url 实际存在 1374 字符的值（share 直链拼多个剧集），按 2048 预留
    play_url: Mapped[str] = mapped_column(String(2048), default="")
    site_id: Mapped[str] = mapped_column(String(64), default="")
    source_url: Mapped[str] = mapped_column(String(64), default="")
    source_id: Mapped[str] = mapped_column(String(64), default="")

    year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sort: Mapped[int] = mapped_column(Integer, default=0)
    rating: Mapped[float] = mapped_column(Float, default=0.0)

    tags: Mapped[list | None] = mapped_column(JSON, nullable=True)
    language: Mapped[list | None] = mapped_column(JSON, nullable=True)
    actors: Mapped[list | None] = mapped_column(JSON, nullable=True)
    play_sources: Mapped[list | None] = mapped_column(JSON, nullable=True)

    create_time: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    update_time: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class VideoCategory(Base):
    __tablename__ = "video_category"
    __table_args__ = (UniqueConstraint("type_id", "site_id", name="uq_category_type_site"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    legacy_id: Mapped[str | None] = mapped_column(String(64), nullable=True)

    type_id: Mapped[str] = mapped_column(String(64), default="")
    type_name: Mapped[str] = mapped_column(String(128), default="")
    parent_category: Mapped[str] = mapped_column(String(64), default="")
    site_id: Mapped[str] = mapped_column(String(64), default="")
    is_parent: Mapped[bool] = mapped_column(Boolean, default=False)
    visible: Mapped[bool] = mapped_column(Boolean, default=True)
    sort: Mapped[int] = mapped_column(Integer, default=0)

    create_time: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    update_time: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class CategoryMergeRule(Base):
    """分类合并规则：原分类名 -> 目标分类（全局按分类名生效）。

    规则只在后台执行合并时写入；历史影片已在合并时迁移，
    这里保留下来是为了让后续采集入库与分类同步继续按同样的口径归并。
    """

    __tablename__ = "category_merge_rule"
    __table_args__ = (UniqueConstraint("source_name", name="uq_category_merge_source"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_name: Mapped[str] = mapped_column(String(128), default="")
    target_name: Mapped[str] = mapped_column(String(128), default="")
    # 目标是父分类（六大分类之一）还是具体类型
    target_is_parent: Mapped[bool] = mapped_column(Boolean, default=False)
    # 目标所属父分类：目标为具体类型时使用，目标被再次调整时可作为兜底
    target_parent: Mapped[str] = mapped_column(String(64), default="")

    create_time: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    update_time: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class CollectorSite(Base):
    __tablename__ = "video_collector_site"
    __table_args__ = (Index("ix_collector_site_status", "status"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    legacy_id: Mapped[str | None] = mapped_column(String(64), nullable=True)

    name: Mapped[str] = mapped_column(String(128), default="")
    list_url: Mapped[str] = mapped_column(String(1024), default="")
    detail_url: Mapped[str] = mapped_column(String(1024), default="")
    source_url: Mapped[str] = mapped_column(String(1024), default="")
    api_type: Mapped[str] = mapped_column(String(16), default="json")
    remark: Mapped[str] = mapped_column(String(512), default="")
    collect_status: Mapped[str] = mapped_column(String(32), default="idle")
    collect_error: Mapped[str] = mapped_column(String(1024), default="")
    status: Mapped[int] = mapped_column(Integer, default=1)
    sort: Mapped[int] = mapped_column(Integer, default=0)

    source_count: Mapped[int] = mapped_column(Integer, default=0)
    last_new_count: Mapped[int] = mapped_column(Integer, default=0)
    last_completed_page: Mapped[int] = mapped_column(Integer, default=0)
    last_page_count: Mapped[int] = mapped_column(Integer, default=0)
    last_success_page: Mapped[int] = mapped_column(Integer, default=0)
    is_initial_collected: Mapped[bool] = mapped_column(Boolean, default=False)
    pending_pages: Mapped[list | None] = mapped_column(JSON, nullable=True)

    last_collect_time: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_update_time: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    create_time: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    update_time: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class AdminSession(Base):
    """迷你后台会话：登录后签发随机 token，cookie 与 Authorization 头通用。"""

    __tablename__ = "admin_session"

    token: Mapped[str] = mapped_column(String(64), primary_key=True)
    username: Mapped[str] = mapped_column(String(128), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime)


class LoginAttempt(Base):
    """后台登录防爆破：按 IP 累计连续失败次数与锁定级别。

    升级锁定口径：同一 IP 连续输错 3 次触发一次锁定，
    第 1 次锁 1 分钟、第 2 次锁 30 分钟、第 3 次起锁 24 小时；
    登录成功即清零失败计数与锁定级别（strike 归零）。
    """

    __tablename__ = "login_attempt"

    ip: Mapped[str] = mapped_column(String(64), primary_key=True)
    # 当前轮已连续失败次数（满 3 次即锁定并清零）
    fail_count: Mapped[int] = mapped_column(Integer, default=0)
    # 已被锁定过的次数，决定下一次锁定时长（0/1/2+）
    strike: Mapped[int] = mapped_column(Integer, default=0)
    # 锁定截止时间（UTC naive）；为空表示未锁定
    locked_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
