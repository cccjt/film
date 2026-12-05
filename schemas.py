"""后台接口请求体（JSON body）模型。

查询参数（分页/筛选）在各路由内用 Query 显式绑定，此处只放请求体。
"""
from __future__ import annotations

from pydantic import BaseModel, Field


# ===== 登录 =====

class LoginParams(BaseModel):
    """后台登录：只需密码（无用户名）。"""

    password: str = Field(default="", description="后台密码")


# ===== 影片 =====

class VideoParams(BaseModel):
    """影片编辑字段白名单（对齐旧 VideoParams）。"""

    title: str | None = None
    description: str | None = None
    coverImage: str | None = None
    category: str | None = None
    episodes: str | None = None
    region: str | None = None
    director: str | None = None
    status: str | None = None
    playUrl: str | None = None
    siteId: str | None = None
    sourceUrl: str | None = None
    sourceId: str | None = None
    year: int | None = None
    sort: int | None = None
    rating: float | None = None
    tags: list[str] | None = None
    language: list[str] | None = None
    actors: list[str] | None = None
    playSources: list[dict] | None = None


class VideoStatusParams(BaseModel):
    status: str | None = None


class SortParams(BaseModel):
    sort: int | None = None


# ===== 分类 =====

class VisibleParams(BaseModel):
    visible: bool | None = None


class MergeParams(BaseModel):
    """分类合并：原分类与目标分类的公开 ID。"""

    sourceId: str = ""
    targetId: str = ""


# ===== 采集站 =====

class SiteParams(BaseModel):
    name: str = ""
    listUrl: str = ""
    detailUrl: str = ""
    sourceUrl: str = ""
    apiType: str = "json"
    remark: str = ""
    status: int = 1
    sort: int = 0


class SiteStatusParams(BaseModel):
    status: int | None = None


