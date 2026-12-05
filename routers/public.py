"""影片数据接口：统计 / 列表 / 详情 / 分类树 / 运行配置。

鉴权：浏览器用登录会话；安卓 TV 端无登录，改用 X-App-Key 只读密钥。
两者任一满足即可读，写接口仍只认管理员。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from config import settings
from database import get_db
from protocol import QueryParams, ok
from security import current_read_access
from services import category_service, video_service

router = APIRouter(prefix="/api", tags=["data"])


@router.get("/video-stats")
def video_stats(category: str | None = None, db: Session = Depends(get_db), _role: str = Depends(current_read_access)):
    """视频统计（总量 + 今日更新 + 六大分类分项）。"""
    return ok(video_service.stats(db, category))


@router.get("/videos")
def videos(
    category: str | None = None,
    typeName: str | None = None,
    language: str | None = None,
    keyword: str | None = None,
    sort: str | None = None,
    page: int | None = None,
    pageSize: int | None = None,
    current: int | None = None,
    size: int | None = None,
    db: Session = Depends(get_db),
    _role: str = Depends(current_read_access),
):
    """影片列表（仅 published）。"""
    params = QueryParams(category, typeName, language, keyword, sort, page=page, page_size=pageSize, current=current, size=size)
    return ok(video_service.page(db, params))


@router.get("/videos/{video_id}")
def video_detail(video_id: str, db: Session = Depends(get_db), _role: str = Depends(current_read_access)):
    """影片详情（草稿不暴露）。"""
    return ok(video_service.detail(db, video_id))


@router.get("/video-categories/front")
def video_categories_front(db: Session = Depends(get_db), _role: str = Depends(current_read_access)):
    """分类树（有全局分类时只展示全局）。"""
    return ok(category_service.front(db))


@router.get("/config")
def public_config(_role: str = Depends(current_read_access)):
    """运行配置（供后台页面展示采集间隔等；authDisabled 供前台判断免登录预览）。"""
    return ok(
        {
            "collectorEnabled": settings.collector_enabled,
            "collectorIntervalMinutes": settings.collector_interval_minutes,
            "authDisabled": settings.auth_disabled,
        }
    )
