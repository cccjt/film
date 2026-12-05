"""后台分类接口：分类树 / 可见性 / 同步 / 合并规则（对齐旧 /api/admin/categories*）。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from database import get_db
from protocol import MovieException, ok
from schemas import MergeParams, VisibleParams
from security import require_admin
from services import category_service
from services.collector_service import collector_service

router = APIRouter(prefix="/api/admin/categories", tags=["admin-categories"])


@router.get("")
def admin_categories(siteId: str | None = None, request: Request = None, db: Session = Depends(get_db)):
    """后台分类树（默认全局分类，可按采集站筛选）。"""
    require_admin(request, db)
    return ok(category_service.admin(db, siteId))


@router.put("/{category_id}/visible")
def admin_category_visible(category_id: str, params: VisibleParams, request: Request = None, db: Session = Depends(get_db)):
    """设置分类可见性（父分类联动子分类）。"""
    require_admin(request, db)
    return ok(category_service.visible(db, category_id, params.visible))


@router.post("/sync")
def admin_categories_sync(request: Request = None, db: Session = Depends(get_db)):
    """同步所有启用采集站的分类，合并写入全局分类。"""
    require_admin(request, db)
    return ok(category_service.sync_all(db, collector_service.mapping), "分类同步完成")


@router.get("/merge-rules")
def admin_merge_rules(request: Request = None, db: Session = Depends(get_db)):
    """已设置的分类合并规则。"""
    require_admin(request, db)
    return ok(category_service.merge_rules(db))


@router.delete("/merge-rules/{rule_id}")
def admin_merge_rule_delete(rule_id: str, request: Request = None, db: Session = Depends(get_db)):
    """删除合并规则（只影响后续采集入库，不回滚已迁移影片）。"""
    require_admin(request, db)
    category_service.delete_rule(db, rule_id, collector_service.mapping)
    return ok(None, "合并规则已删除")


@router.post("/merge")
def admin_category_merge(params: MergeParams, request: Request = None, db: Session = Depends(get_db)):
    """把原分类合并到目标分类：写规则并立即迁移历史影片。"""
    require_admin(request, db)
    if not params.sourceId or not params.targetId:
        raise MovieException("请选择原分类和目标分类")
    result = category_service.merge(db, params.sourceId, params.targetId, collector_service.mapping)
    return ok(result, "分类合并完成")
