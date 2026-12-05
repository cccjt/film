"""后台影片接口：分页 / 计数 / 详情 / 新增 / 编辑 / 状态 / 排序 / 删除（对齐旧 /api/admin/videos*）。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from database import get_db
from protocol import QueryParams, ok
from schemas import SortParams, VideoParams, VideoStatusParams
from security import require_admin
from services import video_service

router = APIRouter(prefix="/api/admin/videos", tags=["admin-videos"])


@router.get("")
def admin_videos(
    request: Request,
    category: str | None = None,
    typeName: str | None = None,
    language: str | None = None,
    keyword: str | None = None,
    sort: str | None = None,
    status: str | None = None,
    siteId: str | None = None,
    page: int | None = None,
    pageSize: int | None = None,
    current: int | None = None,
    size: int | None = None,
    db: Session = Depends(get_db),
):
    """后台影片分页（全部状态，可按状态/采集站筛选）。"""
    require_admin(request, db)
    params = QueryParams(category, typeName, language, keyword, sort, status, site_id=siteId, page=page, page_size=pageSize, current=current, size=size)
    return ok(video_service.admin_page(db, params))


@router.get("/count")
def admin_videos_count(request: Request, db: Session = Depends(get_db)):
    """影片总数。"""
    require_admin(request, db)
    return ok(video_service.count(db))


@router.get("/sites")
def admin_video_sites(request: Request, db: Session = Depends(get_db)):
    """采集站筛选项：只返回有影片的采集站（含影片数）。"""
    require_admin(request, db)
    return ok(video_service.site_options(db))


@router.get("/{video_id}")
def admin_video_detail(video_id: str, request: Request, db: Session = Depends(get_db)):
    """后台影片详情（含播放源）。"""
    require_admin(request, db)
    return ok(video_service.admin_detail(db, video_id))


@router.post("")
def admin_video_create(params: VideoParams, request: Request, db: Session = Depends(get_db)):
    """新增影片。"""
    require_admin(request, db)
    return ok(video_service.create(db, params), "创建成功")


@router.put("/{video_id}")
def admin_video_edit(video_id: str, params: VideoParams, request: Request, db: Session = Depends(get_db)):
    """编辑影片（白名单字段）。"""
    require_admin(request, db)
    video_service.edit(db, video_id, params)
    return ok(None, "更新成功")


@router.put("/{video_id}/status")
def admin_video_status(video_id: str, params: VideoStatusParams, request: Request, db: Session = Depends(get_db)):
    """修改发布状态。"""
    require_admin(request, db)
    video_service.status(db, video_id, params)
    return ok(None, "状态更新成功")


@router.put("/{video_id}/sort")
def admin_video_sort(video_id: str, params: SortParams, request: Request, db: Session = Depends(get_db)):
    """修改排序值。"""
    require_admin(request, db)
    video_service.sort(db, video_id, params.sort)
    return ok(None, "排序更新成功")


@router.delete("/{video_id}")
def admin_video_delete(video_id: str, request: Request, db: Session = Depends(get_db)):
    """删除影片。"""
    require_admin(request, db)
    video_service.delete(db, video_id)
    return ok(None, "删除成功")
