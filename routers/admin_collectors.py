"""后台采集站接口：分页 / 增改删 / 启停 / 手动采集 / 停止（对齐旧 /api/admin/collector-sites*）。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from database import get_db
from protocol import QueryParams, ok
from schemas import SiteParams, SiteStatusParams
from security import require_admin
from services.collector_service import collector_service

router = APIRouter(prefix="/api/admin/collector-sites", tags=["admin-collectors"])


@router.get("")
def admin_collector_sites(
    request: Request,
    keyword: str | None = None,
    apiType: str | None = None,
    status: int | None = None,
    page: int | None = None,
    pageSize: int | None = None,
    current: int | None = None,
    size: int | None = None,
    db: Session = Depends(get_db),
):
    """采集站分页（含运行中标记与待采页数）。"""
    require_admin(request, db)
    params = QueryParams(keyword=keyword, api_type=apiType, status=status, page=page, page_size=pageSize, current=current, size=size)
    return ok(collector_service.page(db, params))


@router.post("")
def admin_collector_site_create(params: SiteParams, request: Request, db: Session = Depends(get_db)):
    """新增采集站。"""
    require_admin(request, db)
    return ok(collector_service.create(db, params), "创建成功")


@router.put("/{site_id}")
def admin_collector_site_edit(site_id: str, params: SiteParams, request: Request, db: Session = Depends(get_db)):
    """编辑采集站（改前先停止任务）。"""
    require_admin(request, db)
    collector_service.edit(db, site_id, params)
    return ok(None, "更新成功")


@router.delete("/{site_id}")
def admin_collector_site_delete(site_id: str, request: Request, db: Session = Depends(get_db)):
    """删除采集站（删前先停止任务）。"""
    require_admin(request, db)
    collector_service.delete(db, site_id)
    return ok(None, "删除成功")


@router.put("/{site_id}/status")
def admin_collector_site_status(site_id: str, params: SiteStatusParams, request: Request, db: Session = Depends(get_db)):
    """启用 / 禁用采集站（禁用即停止任务）。"""
    require_admin(request, db)
    collector_service.status(db, site_id, params)
    return ok(None, "状态更新成功")


@router.post("/{site_id}/collect")
def admin_collector_site_collect(site_id: str, request: Request, db: Session = Depends(get_db)):
    """启动手动采集（后台执行，先停旧轮次）。"""
    require_admin(request, db)
    collector_service.start(db, site_id)
    return ok(None, "采集任务已启动，正在后台执行")


@router.post("/{site_id}/stop")
def admin_collector_site_stop(site_id: str, request: Request, db: Session = Depends(get_db)):
    """停止指定采集站任务。"""
    require_admin(request, db)
    return ok({"stopped": collector_service.stop(db, site_id)})


@router.post("/stop-all")
def admin_collector_sites_stop_all(request: Request, db: Session = Depends(get_db)):
    """停止全部采集任务。"""
    require_admin(request, db)
    return ok({"stoppedCount": collector_service.stop_all()}, "所有采集任务已停止")


@router.get("/running")
def admin_collector_sites_running(request: Request, db: Session = Depends(get_db)):
    """运行中采集任务的公开 ID 列表。"""
    require_admin(request, db)
    return ok({"runningIds": collector_service.running()})
