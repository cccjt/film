"""分类服务：公开分类树、后台分类管理、可见性联动与采集站同步（移植旧 CategoryServiceImpl）。

口径：
- 存在全局分类（site_id 为空）时，公开接口与后台默认只展示全局分类；
- 隐藏父分类时联动隐藏同站点同父级的子分类；
- 同步 = 拉取采集站分类，按名称合并成全局分类（type_id = 分类名），
  同时保留站点分类映射供后台按站点筛选与采集时回查。
"""
from __future__ import annotations

import threading
from datetime import datetime, timezone

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from collector import parser as protocol_parser
from collector.category_map import PARENTS, CategoryMapping, MergeTarget, normalize, variants
from collector.importer import save_lock
from collector.task import CancelledError, TaskContext
from models import CategoryMergeRule, CollectorSite, Video, VideoCategory
from protocol import MovieException, as_text, to_dict, view


def _flag(value) -> bool:
    return bool(value)


def _or_empty(value) -> str:
    return "" if value is None else str(value)


def _published_counts(db: Session) -> dict[str, int]:
    """各分类已发布影片数量：侧栏据此隐藏没有影片的分类。"""
    rows = db.execute(
        select(Video.category, func.count(Video.id))
        .where(Video.status == "published")
        .group_by(Video.category)
    ).all()
    return {_or_empty(category): int(total) for category, total in rows}


def front(db: Session) -> dict:
    """构建可见的公开分类树。"""
    rows = db.execute(
        select(VideoCategory).order_by(VideoCategory.sort, VideoCategory.type_id)
    ).scalars().all()
    counts = _published_counts(db)
    global_rows = [row for row in rows if not (row.site_id or "").strip()]
    if global_rows:
        rows = global_rows
    parents = [row for row in rows if _flag(row.is_parent) and _flag(row.visible)]
    children = [row for row in rows if not _flag(row.is_parent) and _flag(row.visible)]

    # 同一父级只保留第一个父分类行（对齐旧 unique.putIfAbsent(parentCategory, p)）
    unique: dict[str, VideoCategory] = {}
    for parent in parents:
        unique.setdefault(_or_empty(parent.parent_category), parent)

    tree: list[dict] = []
    for parent in unique.values():
        visible_sites = {
            _or_empty(p.site_id)
            for p in parents
            if _or_empty(p.parent_category) == _or_empty(parent.parent_category)
        }
        child_map: dict[str, dict] = {}
        for child in children:
            if (
                _or_empty(child.parent_category) == _or_empty(parent.parent_category)
                and _or_empty(child.site_id) in visible_sites
            ):
                child_map.setdefault(
                    child.type_name or "",
                    {"type_id": child.type_id, "type_name": child.type_name},
                )
        tree.append(
            {
                "type_id": parent.type_id,
                "type_name": parent.type_name,
                "parentCategory": parent.parent_category,
                "children": list(child_map.values()),
                "count": counts.get(_or_empty(parent.type_name), 0),
            }
        )
    return {"list": tree}


def admin(db: Session, site_id: str | None) -> dict:
    """后台分类树：默认优先全局分类，旧库尚无全局分类时按站点展示。"""
    if site_id:
        rows = db.execute(
            select(VideoCategory)
            .where(VideoCategory.site_id == site_id)
            .order_by(VideoCategory.sort, VideoCategory.type_id)
        ).scalars().all()
    else:
        rows = db.execute(
            select(VideoCategory)
            .where(VideoCategory.site_id == "")
            .order_by(VideoCategory.sort, VideoCategory.type_id)
        ).scalars().all()
        if not rows:
            rows = db.execute(
                select(VideoCategory).order_by(VideoCategory.site_id, VideoCategory.sort, VideoCategory.type_id)
            ).scalars().all()

    names: dict[str, str] = {}
    for site in db.execute(select(CollectorSite)).scalars().all():
        names[str(site.id if site.legacy_id in (None, "") else site.legacy_id)] = site.name or ""

    tree: list[dict] = []
    for parent in rows:
        if not _flag(parent.is_parent):
            continue
        row = view(
            to_dict(parent),
            "type_id type_name parentCategory isParent visible siteId sort",
        )
        row["siteName"] = "全局分类" if not (parent.site_id or "").strip() else names.get(parent.site_id or "", parent.site_id)
        children: list[dict] = []
        seen: set[str] = set()
        for child in rows:
            if (
                _flag(child.is_parent)
                or _or_empty(child.site_id) != _or_empty(parent.site_id)
                or _or_empty(child.parent_category) != _or_empty(parent.parent_category)
            ):
                continue
            # 合并后同一站点可能保留多个 type_id 指向同一个类型名，展示时只留一条
            name = _or_empty(child.type_name)
            if name in seen:
                continue
            seen.add(name)
            children.append(view(to_dict(child), "type_id type_name parentCategory isParent visible siteId"))
        row["children"] = children
        tree.append(row)
    return {"list": tree, "total": len(tree)}


def visible(db: Session, id_value: str, value: bool | None) -> dict:
    """设置分类可见性；父分类联动同站点同父级子分类。"""
    if value is None:
        raise MovieException("visible 字段必须是布尔值")
    row = _require(db, id_value, "分类不存在")
    if _flag(row.is_parent):
        for child in db.execute(
            select(VideoCategory).where(
                VideoCategory.parent_category == row.parent_category,
                VideoCategory.site_id == row.site_id,
                VideoCategory.is_parent.is_(False),
            )
        ).scalars().all():
            child.visible = value
    row.visible = value
    db.commit()
    return {"visible": value}


_sync_lock = threading.Lock()


def sync_all(db: Session, mapping: CategoryMapping) -> dict:
    """同步所有启用站点：写入站点分类映射，并按名称合并全局分类。"""
    with _sync_lock:
        enabled = db.execute(
            select(CollectorSite)
            .where(CollectorSite.status == 1)
            .order_by(CollectorSite.sort.desc(), CollectorSite.id)
        ).scalars().all()
        if not enabled:
            raise MovieException("没有可用的采集站")

        synced: set[str] = set()
        errors: list[str] = []
        for site in enabled:
            try:
                values = _fetch(site, TaskContext())
                _save(db, _site_public_id(site), values, mapping)
                synced.update(
                    as_text(value.get("type_name")).strip()
                    for value in values
                    if as_text(value.get("type_name")).strip()
                )
            except CancelledError:
                raise
            except Exception:  # noqa: BLE001 —— 单站失败不阻塞其他站
                db.rollback()
                errors.append(site.name or "")
        if not synced and errors:
            raise MovieException("分类同步失败：所有采集站均不可用")
        return {"synced": len(synced), "total": len(synced), "sites": len(enabled), "failedSites": errors}


def sync_site(db: Session, site: CollectorSite, task: TaskContext, mapping: CategoryMapping) -> None:
    """同步单站分类（每次采集前调用），供手动/自动轮次共用。"""
    with _sync_lock:
        _save(db, _site_public_id(site), _fetch(site, task), mapping)


def _fetch(site: CollectorSite, task: TaskContext) -> list[dict]:
    """根据协议拉取分类列表。"""
    import time

    url = site.list_url or ""
    if site.api_type == "xml":
        url = protocol_parser.parameter(url, "ac", "list")
    return protocol_parser.fetch(url, site.api_type, None, task, time.monotonic() + 30).categories


def _site_public_id(site: CollectorSite) -> str:
    return str(site.legacy_id) if site.legacy_id else str(site.id)


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _node_parent(value: dict, by_id: dict[str, dict], mapping: CategoryMapping) -> str:
    """确定分类父级：名称规则能明确判定时优先，否则沿资源站 type_pid 找到根分类。"""
    name = as_text(value.get("type_name")).strip()
    own = mapping.strong_category(name)
    if own is not None:
        return own
    pid = value.get("type_pid")
    if pid in (None, "", 0, "0"):
        # 没有层级信息时沿用已经合并过的全局口径，避免平铺站把已知分类改回「其他」。
        return mapping.category(name)

    seen: set[str] = set()
    current = str(pid)
    root = ""
    while current and current not in seen:
        seen.add(current)
        node = by_id.get(current)
        if node is None:
            break
        root = as_text(node.get("type_name")).strip()
        parent_id = node.get("type_pid")
        if parent_id in (None, "", 0, "0"):
            break
        current = str(parent_id)
    if root:
        parent = mapping.strong_category(root)
        if parent is not None:
            return parent
    return mapping.category(name)


def _save(db: Session, site_id: str, values: list[dict], mapping: CategoryMapping) -> None:
    """保存站点分类映射，并把同名分类合并进全局分类（type_id = 分类名）。

    已存在的分类只更新名称/父级/排序，不覆盖管理员设置的可见性。
    """
    by_id: dict[str, dict] = {}
    for value in values:
        type_id = as_text(value.get("type_id")).strip()
        name = as_text(value.get("type_name")).strip()
        if name:
            by_id.setdefault(type_id, {"type_name": name, "type_pid": value.get("type_pid")})

    parents: list[str] = []
    site_keys: set[tuple[str, str]] = set()
    global_keys: set[str] = set()
    for value in values:
        type_id = as_text(value.get("type_id")).strip()
        name = as_text(value.get("type_name")).strip()
        if not name:
            continue
        parent = _node_parent(value, by_id, mapping)
        # 父分类本身被合并过时，统一落到目标父分类，避免同步把原父分类再写回来
        parent = mapping.parent_target(parent)
        if parent not in parents:
            parents.append(parent)
        canonical = mapping.type_name(name)
        merged = mapping.merged(name) is not None
        if site_id:
            key = (type_id or name, site_id)
            if key not in site_keys:
                site_keys.add(key)
                _upsert(db, _category(type_id or name, canonical, parent, site_id, False, 0))
        if not merged and name not in global_keys:
            global_keys.add(name)
            _upsert(db, _category(name, canonical, parent, "", False, 0))

    order = ["电影", "电视剧", "动漫", "综艺", "纪录片", "其他"]
    for parent in parents:
        sort = order.index(parent) + 1 if parent in order else len(order) + 1
        if site_id:
            _upsert(db, _category("parent_" + parent, parent, parent, site_id, True, sort))
        _upsert(db, _category("parent_" + parent, parent, parent, "", True, sort))
    db.commit()
    mapping.refresh(db)


def _category(type_id: str, type_name: str, parent: str, site_id: str, is_parent: bool, sort: int) -> VideoCategory:
    return VideoCategory(
        type_id=type_id,
        type_name=type_name,
        parent_category=parent,
        site_id=site_id,
        is_parent=is_parent,
        sort=sort,
        visible=True,
    )


def _upsert(db: Session, value: VideoCategory) -> None:
    """按 (type_id, site_id) 唯一键更新或插入（同一批内由调用方去重）。"""
    existing = db.execute(
        select(VideoCategory).where(
            VideoCategory.type_id == value.type_id, VideoCategory.site_id == value.site_id
        ).limit(1)
    ).scalar_one_or_none()
    now = _now()
    if existing is None:
        value.visible = True
        value.create_time = now
        value.update_time = now
        db.add(value)
    else:
        existing.type_name = value.type_name
        existing.parent_category = value.parent_category
        existing.is_parent = value.is_parent
        existing.sort = value.sort
        existing.update_time = now


def _require(db: Session, id_value: str, message: str) -> VideoCategory:
    row = _find(db, id_value)
    if row is None:
        raise MovieException(message, code=404, status_code=404)
    return row


def _find(db: Session, id_value: str) -> VideoCategory | None:
    if id_value.isdigit() and len(id_value) <= 19:
        row = db.get(VideoCategory, int(id_value))
        if row is not None:
            return row
    return db.execute(
        select(VideoCategory).where(VideoCategory.legacy_id == id_value).order_by(VideoCategory.id).limit(1)
    ).scalar_one_or_none()


# ===== 分类合并 =====

_merge_lock = threading.Lock()
_PARENT_ORDER = ["电影", "电视剧", "动漫", "综艺", "纪录片", "其他"]
_BATCH_SIZE = 5000


def _parent_sort(name: str) -> int:
    return _PARENT_ORDER.index(name) + 1 if name in _PARENT_ORDER else len(_PARENT_ORDER) + 1


def merge_rules(db: Session) -> dict:
    """后台已设置的合并规则列表。"""
    rows = db.execute(
        select(CategoryMergeRule).order_by(CategoryMergeRule.id)
    ).scalars().all()
    items = [
        view(to_dict(row), "sourceName targetName targetIsParent targetParent createTime")
        for row in rows
    ]
    return {"list": items, "total": len(items)}


def delete_rule(db: Session, id_value: str, mapping: CategoryMapping) -> None:
    """删除合并规则：只影响后续采集入库，不回滚已迁移的影片。"""
    row = None
    if id_value.isdigit() and len(id_value) <= 19:
        row = db.get(CategoryMergeRule, int(id_value))
    if row is None:
        raise MovieException("合并规则不存在", code=404, status_code=404)
    with _sync_lock:
        db.delete(row)
        db.commit()
        mapping.refresh(db)


def merge(db: Session, source_id: str, target_id: str, mapping: CategoryMapping) -> dict:
    """把原分类合并到目标分类：写规则、迁移历史影片并收拢分类表。

    - 原分类是具体类型时：按影片 tags[0] 识别归属，category 改到目标父分类；
      目标是具体类型时同时把类型标签统一成目标名；
    - 原分类是父分类时：该父分类下全部影片改到目标父分类，子分类整体转到目标父分类下。
    """
    source = _require(db, source_id, "原分类不存在")
    target = _require(db, target_id, "目标分类不存在")
    source_name = as_text(source.type_name).strip()
    target_name = as_text(target.type_name).strip()
    if not source_name or not target_name:
        raise MovieException("分类名称不能为空")
    source_key = normalize(source_name)
    if source_key == normalize(target_name):
        raise MovieException("不能合并到自身")
    if _flag(source.is_parent) and not _flag(target.is_parent):
        raise MovieException("父分类只能合并到另一个父分类")

    with _merge_lock:
        with _sync_lock:
            with save_lock:
                rules = db.execute(select(CategoryMergeRule)).scalars().all()
                final = _final_target(db, source_key, target, rules)
                if normalize(final.name) == source_key:
                    raise MovieException("不能合并到自身")
                if _flag(source.is_parent) and not final.is_parent:
                    raise MovieException("父分类只能合并到另一个父分类")

                # 先迁移影片：中途失败时原分类节点仍在，管理员可以重新执行合并
                videos = _migrate_videos(db, source_name, _flag(source.is_parent), final)

                now = _now()
                rule = _write_rule(db, source_name, final, rules, now)
                affected = _merge_category_rows(db, source, final, now)
                _ensure_target(db, final, now)
                db.commit()
                mapping.refresh(db)

    from services.video_service import invalidate_stats

    invalidate_stats()
    return {
        "videos": videos,
        "categories": affected,
        "rule": view(to_dict(rule), "sourceName targetName targetIsParent targetParent createTime"),
    }


def _final_target(
    db: Session,
    source_key: str,
    target: VideoCategory,
    rules: list[CategoryMergeRule],
) -> MergeTarget:
    """沿已有规则解析目标的最终去向，避免规则链与循环。"""
    rule_map = {
        normalize(rule.source_name): rule
        for rule in rules
        if normalize(rule.source_name)
    }
    name = as_text(target.type_name).strip()
    is_parent = _flag(target.is_parent)
    parent = name if is_parent else as_text(target.parent_category).strip()
    seen = {source_key}
    while True:
        key = normalize(name)
        if key in seen:
            raise MovieException("合并规则存在循环，无法合并")
        seen.add(key)
        rule = rule_map.get(key)
        if rule is None:
            break
        name = as_text(rule.target_name).strip()
        is_parent = bool(rule.target_is_parent)
        parent = name if is_parent else as_text(rule.target_parent).strip()
    if is_parent:
        parent = name
    elif name:
        # 目标类型可能已被父分类合并挪走，以数据库当下的归属为准
        row = db.execute(
            select(VideoCategory).where(
                VideoCategory.site_id == "",
                VideoCategory.is_parent.is_(False),
                VideoCategory.type_name.in_(variants(name)),
            ).limit(1)
        ).scalar_one_or_none()
        if row is not None and row.parent_category in PARENTS:
            parent = row.parent_category
    return MergeTarget(
        name=name,
        is_parent=is_parent,
        parent=parent if parent in PARENTS else "其他",
    )


def _write_rule(
    db: Session,
    source_name: str,
    final: MergeTarget,
    rules: list[CategoryMergeRule],
    now: datetime,
) -> CategoryMergeRule:
    """新增或更新原分类的合并规则，并把指向原分类的旧规则改指向最终目标。"""
    key = normalize(source_name)
    own = next(
        (rule for rule in rules if normalize(rule.source_name) == key),
        None,
    )
    for rule in rules:
        if rule is own:
            continue
        if normalize(rule.target_name) == key:
            rule.target_name = final.name
            rule.target_is_parent = final.is_parent
            rule.target_parent = final.parent
            rule.update_time = now
    if own is not None:
        own.target_name = final.name
        own.target_is_parent = final.is_parent
        own.target_parent = final.parent
        own.update_time = now
        return own
    rule = CategoryMergeRule(
        source_name=key,
        target_name=final.name,
        target_is_parent=final.is_parent,
        target_parent=final.parent,
        create_time=now,
        update_time=now,
    )
    db.add(rule)
    return rule


def _merge_category_rows(db: Session, source: VideoCategory, final: MergeTarget, now: datetime) -> int:
    """收拢分类表：删除原分类节点；父分类合并时把其子分类转到目标父分类。"""
    rows = db.execute(select(VideoCategory)).scalars().all()
    source_key = normalize(source.type_name)
    affected = 0
    site_parents: set[tuple[str, str]] = set()
    if _flag(source.is_parent):
        for row in rows:
            if _flag(row.is_parent):
                if normalize(row.type_name) == source_key:
                    db.delete(row)
                    affected += 1
                continue
            if normalize(row.parent_category) == source_key:
                row.parent_category = final.name
                row.update_time = now
                affected += 1
                site_id = as_text(row.site_id).strip()
                if site_id:
                    site_parents.add((site_id, final.name))
    else:
        for row in rows:
            if _flag(row.is_parent) or normalize(row.type_name) != source_key:
                continue
            site_id = as_text(row.site_id).strip()
            if not site_id:
                db.delete(row)
                affected += 1
                continue
            # 站点分类保留 type_id，采集缺 type_name 时仍能回查到统一后的类型名
            row.parent_category = final.parent
            if not final.is_parent:
                row.type_name = final.name
            row.update_time = now
            affected += 1
            site_parents.add((site_id, final.parent))
    for site_id, parent in site_parents:
        if parent:
            _ensure_site_parent(db, site_id, parent, now)
    return affected


def _ensure_target(db: Session, final: MergeTarget, now: datetime) -> None:
    """保证目标分类在全局分类表中存在（目标只出现在站点映射时补建）。"""
    if final.is_parent:
        row = db.execute(
            select(VideoCategory).where(
                VideoCategory.site_id == "", VideoCategory.type_name == final.name
            ).limit(1)
        ).scalar_one_or_none()
        if row is not None:
            return
        db.add(
            VideoCategory(
                type_id="parent_" + final.name,
                type_name=final.name,
                parent_category=final.name,
                site_id="",
                is_parent=True,
                visible=True,
                sort=_parent_sort(final.name),
                create_time=now,
                update_time=now,
            )
        )
        return
    row = db.execute(
        select(VideoCategory).where(
            VideoCategory.site_id == "",
            VideoCategory.type_name == final.name,
            VideoCategory.is_parent.is_(False),
        ).limit(1)
    ).scalar_one_or_none()
    if row is not None:
        return
    db.add(
        VideoCategory(
            type_id=final.name,
            type_name=final.name,
            parent_category=final.parent,
            site_id="",
            is_parent=False,
            visible=True,
            sort=0,
            create_time=now,
            update_time=now,
        )
    )


def _ensure_site_parent(db: Session, site_id: str, parent: str, now: datetime) -> None:
    """站点视图按父分类分组展示，补齐目标父分类的站点记录。"""
    row = db.execute(
        select(VideoCategory).where(
            VideoCategory.site_id == site_id,
            VideoCategory.type_id == "parent_" + parent,
        ).limit(1)
    ).scalar_one_or_none()
    if row is not None:
        return
    db.add(
        VideoCategory(
            type_id="parent_" + parent,
            type_name=parent,
            parent_category=parent,
            site_id=site_id,
            is_parent=True,
            visible=True,
            sort=_parent_sort(parent),
            create_time=now,
            update_time=now,
        )
    )


def _migrate_videos(db: Session, source_name: str, source_is_parent: bool, final: MergeTarget) -> int:
    """按原分类迁移历史影片，返回迁移数量。

    父分类按 video_item.category 匹配；具体类型按 tags[0] 匹配（采集入库始终把类型名放第一位）。
    查询直接在数据库里过滤，避免把 20 万行影片整批读进内存做判断。
    """
    names = variants(source_name)
    if not names:
        return 0
    dialect = db.get_bind().dialect.name
    rewrite_tags = not final.is_parent
    last_id = 0
    changed = 0
    while True:
        stmt = select(Video.id)
        if source_is_parent:
            stmt = stmt.where(Video.id > last_id, Video.category.in_(names))
        else:
            first = func.json_extract(Video.__table__.c.tags, "$[0]")
            if dialect == "mysql":
                # MySQL 的 JSON_EXTRACT 返回带引号的 JSON 字符串，需要去引号
                first = func.json_unquote(first)
            stmt = stmt.where(Video.id > last_id, first.in_(names))
        rows = db.execute(stmt.order_by(Video.id).limit(_BATCH_SIZE)).scalars().all()
        if not rows:
            break
        last_id = rows[-1]
        values: dict = {"category": final.parent}
        if rewrite_tags:
            # JSON 首元素改写放在数据库内完成，避免逐条往返（MySQL / SQLite 都支持 JSON_SET）
            values["tags"] = func.json_set(Video.__table__.c.tags, "$[0]", final.name)
        db.execute(update(Video.__table__).where(Video.id.in_(rows)).values(**values))
        changed += len(rows)
        db.commit()
    return changed

