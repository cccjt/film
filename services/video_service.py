"""影片服务：公开列表/详情、后台分页/编辑/删除、统计缓存（移植旧 VideoServiceImpl）。

与旧版差异点（有意的简化）：
- Redis 统计缓存 -> 进程内 5 分钟 TTL 缓存（独立部署无需 Redis）；
- MySQL JSON_CONTAINS -> SQLite json_each 子查询（语义一致）。
"""
from __future__ import annotations

import threading
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select, text
from sqlalchemy.orm import Session

from database import engine
from models import CollectorSite, Video
from protocol import MovieException, as_number, list_page, ok, public_id, required, resolve_page, to_dict, view
from schemas import VideoParams, VideoStatusParams

PUBLIC_FIELDS = "title description coverImage category tags episodes year region language director actors rating playUrl"
ADMIN_FIELDS = PUBLIC_FIELDS + " status siteId sourceUrl sort createTime updateTime playSources"

# 六大固定分类（统计口径同旧版）
FIXED_CATEGORIES = ["电影", "电视剧", "动漫", "综艺", "纪录片", "其他"]
# 「其它」语言的判定基准（同旧版 MySQL 组合判断）
KNOWN_LANGUAGES = ["国语", "英语", "粤语", "闽南语", "韩语", "日语"]
ALLOWED_STATUS = {"draft", "published"}
# 软删除标记：只由 delete() 写入，任何「发布状态」接口都改不出这个值（也改不回来）。
# 为什么复用 status 而不加 is_deleted 列：老库 video_item 没有该列，加列要迁移 21 万行；
# 而 status 本来就是「是否对外可见」的唯一开关，多一个取值即可表达。
STATUS_DELETED = "deleted"
ALLOWED_CATEGORY = {"电视剧", "电影", "动漫", "综艺", "纪录片", "其他"}

_SHANGHAI = ZoneInfo("Asia/Shanghai")

# 当前数据库方言：JSON 数组包含等查询按方言生成（MySQL JSON_CONTAINS / SQLite json_each）
_DIALECT = engine.dialect.name


def json_contains(column: str, param: str) -> str:
    """JSON 数组包含判定（NULL 安全，按方言生成）。"""
    if _DIALECT == "mysql":
        return f"JSON_CONTAINS({column}, JSON_QUOTE(:{param}))"
    return (
        f"EXISTS (SELECT 1 FROM json_each(COALESCE({column}, '[]')) "
        f"WHERE json_each.value = :{param})"
    )


def _language_unknown_condition() -> str:
    """「其它」语言：语言列表非空且不含任一已知语言（对齐旧 MySQL 组合判断）。"""
    if _DIALECT == "mysql":
        not_known = " OR ".join(
            f"JSON_CONTAINS(video_item.language, JSON_QUOTE(:lang_{i}))"
            for i in range(len(KNOWN_LANGUAGES))
        )
        return f"JSON_LENGTH(video_item.language) > 0 AND NOT ({not_known})"
    not_known = " OR ".join(
        json_contains("video_item.language", f"lang_{i}") for i in range(len(KNOWN_LANGUAGES))
    )
    return (
        f"COALESCE(json_type(video_item.language),'') = 'array' "
        f"AND json_array_length(video_item.language) > 0 AND NOT ({not_known})"
    )


def _actors_cast() -> str:
    """演员字段的文本化表达式（关键词模糊搜索用）。"""
    return "CAST(video_item.actors AS CHAR)" if _DIALECT == "mysql" else "CAST(video_item.actors AS TEXT)"


# ===== 查询 =====

def _apply_filters(stmt, params, admin: bool):
    """公共筛选条件：分类 / 标签 / 语言 / 关键词。"""
    if params.category:
        stmt = stmt.where(Video.category == params.category)
    if not admin:
        # 公开接口只认 published，软删除（deleted）与草稿都被这一条挡掉
        stmt = stmt.where(Video.status == "published")
    elif params.status:
        # 后台显式筛状态时按传入值查（只有这样才能把已删除的记录捞出来看）
        stmt = stmt.where(Video.status == params.status)
    else:
        # 后台默认列表同样排除已删除，否则电影站管理页会跟「删掉了」的观感相矛盾。
        # NULL 兼容：老库里 status 为空的记录仍要列出（!= 会把 NULL 一起过滤掉）。
        stmt = stmt.where(or_(Video.status.is_(None), Video.status != STATUS_DELETED))

    if admin and params.siteId:
        # 后台按采集站筛选（site_id 存的是采集站公开 ID）
        stmt = stmt.where(Video.site_id == params.siteId)

    if params.typeName:
        stmt = stmt.where(text(json_contains("video_item.tags", "tag"))).params(tag=params.typeName)

    if params.language:
        if params.language == "其它":
            stmt = stmt.where(text(_language_unknown_condition())).params(
                **{f"lang_{i}": name for i, name in enumerate(KNOWN_LANGUAGES)}
            )
        else:
            stmt = stmt.where(
                or_(
                    text(json_contains("video_item.language", "language")),
                    text(json_contains("video_item.tags", "language")),
                )
            ).params(language=params.language)

    if params.keyword:
        like = f"%{params.keyword}%"
        if admin:
            stmt = stmt.where(or_(Video.title.like(like), Video.description.like(like)))
        else:
            stmt = stmt.where(
                or_(
                    Video.title.like(like),
                    text(f"{_actors_cast()} LIKE :keyword"),
                )
            ).params(keyword=like)
    return stmt


def _apply_order(stmt, sort: str | None, admin: bool):
    """排序：后台/默认按年份+时间，hot/rating 按评分，updateTime 按更新时间。"""
    if admin:
        return stmt.order_by(Video.year.desc(), Video.create_time.desc(), Video.id.desc())
    if sort in ("hot", "rating"):
        return stmt.order_by(Video.rating.desc(), Video.create_time.desc(), Video.id.desc())
    if sort == "updateTime":
        return stmt.order_by(Video.update_time.desc(), Video.id.desc())
    return stmt.order_by(Video.year.desc(), Video.update_time.desc(), Video.id.desc())


def _search(db: Session, params, admin: bool) -> dict:
    page, size = resolve_page(params.page, params.pageSize, params.current, params.size, 20 if admin else 24)
    stmt = select(Video)
    stmt = _apply_filters(stmt, params, admin)
    stmt = _apply_order(stmt, params.sort, admin)

    total = db.execute(_apply_filters(select(func.count(Video.id)), params, admin)).scalar_one()
    rows = db.execute(stmt.offset((page - 1) * size).limit(size)).scalars().all()
    items = [view(to_dict(row), ADMIN_FIELDS if admin else PUBLIC_FIELDS) for row in rows]
    if admin:
        # 采集站名称不落库（站点改名后列表即时跟随），按 site_id 现查
        names = _site_names(db, {item.get("siteId") or "" for item in items})
        for item in items:
            item["siteName"] = names.get(item.get("siteId") or "") or None
    return list_page(items, total, page, size)


def page(db: Session, params) -> dict:
    """公开影片列表（仅 published）。"""
    return _search(db, params, admin=False)


def admin_page(db: Session, params) -> dict:
    """后台影片列表（全部状态）。"""
    return _search(db, params, admin=True)


def _require(db: Session, id_value: str, message: str = "视频不存在") -> Video:
    """按业务 ID（legacy_id 优先）或主键查询。"""
    row = _find(db, id_value)
    if row is None:
        raise MovieException(message, code=404, status_code=404)
    return row


def _find(db: Session, id_value: str) -> Video | None:
    """ID 解析：纯数字按主键，否则按 legacy_id（对齐旧 EntityIds）。"""
    if id_value.isdigit() and len(id_value) <= 19:
        row = db.get(Video, int(id_value))
        if row is not None:
            return row
    return db.execute(
        select(Video).where(Video.legacy_id == id_value).order_by(Video.id).limit(1)
    ).scalar_one_or_none()


def detail(db: Session, id_value: str) -> dict:
    """公开详情，草稿不暴露。"""
    row = _require(db, id_value)
    if row.status != "published":
        raise MovieException("视频不存在", code=404, status_code=404)
    return view(to_dict(row), PUBLIC_FIELDS + " playSources createTime")


def admin_detail(db: Session, id_value: str) -> dict:
    item = view(to_dict(_require(db, id_value)), ADMIN_FIELDS)
    site_id = item.get("siteId") or ""
    item["siteName"] = _site_names(db, {site_id}).get(site_id) or None
    return item


def _site_names(db: Session, site_ids: set[str]) -> dict[str, str]:
    """采集站公开 ID -> 名称（公开 ID 口径同 collector_service：legacy_id 优先，回退主键）。"""
    wanted = {site_id for site_id in site_ids if site_id}
    if not wanted:
        return {}
    names: dict[str, str] = {}
    for site in db.execute(select(CollectorSite)).scalars().all():
        public = str(site.legacy_id) if site.legacy_id else str(site.id)
        if public in wanted:
            names[public] = site.name or ""
    return names


def site_options(db: Session) -> list[dict]:
    """采集站筛选下拉：只列出有影片的采集站，附带影片数（不含已删除影片）。"""
    rows = db.execute(
        select(Video.site_id, func.count(Video.id))
        .where(
            Video.site_id.is_not(None),
            Video.site_id != "",
            or_(Video.status.is_(None), Video.status != STATUS_DELETED),
        )
        .group_by(Video.site_id)
    ).all()
    names = _site_names(db, {site_id for site_id, _ in rows})
    items = [
        {"id": site_id, "name": names.get(site_id), "count": count}
        for site_id, count in rows
    ]
    # 在册站点按名称排序；站点已被删除（查不到名称）的按原始 ID 排在最后
    items.sort(key=lambda item: (item["name"] is None, item["name"] or item["id"]))
    return items


# ===== 写入 =====

def _validate(params: VideoParams) -> None:
    if params.status is not None:
        if params.status not in ALLOWED_STATUS:
            raise MovieException("字段取值无效")
    if params.category is not None:
        if params.category not in ALLOWED_CATEGORY:
            raise MovieException("字段取值无效")
    if params.rating is not None:
        if params.rating != params.rating or params.rating < 0 or params.rating > 10:
            raise MovieException("评分必须在 0 到 10 之间")
    if params.title is not None:
        required(params.title)


def create(db: Session, params: VideoParams) -> dict:
    """新增影片并填充旧模型默认值。"""
    _validate(params)
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    row = Video(
        title=params.title or "",
        description=params.description or "",
        cover_image=params.coverImage or "",
        category=params.category or "其他",
        episodes=params.episodes or "",
        region=params.region or "",
        director=params.director or "",
        status=params.status or "published",
        play_url=params.playUrl or "",
        site_id=params.siteId or "",
        source_url=params.sourceUrl or "",
        source_id=params.sourceId or "",
        year=params.year if params.year is not None else now.year,
        sort=params.sort if params.sort is not None else 0,
        rating=params.rating if params.rating is not None else 0.0,
        tags=params.tags if params.tags is not None else [],
        language=params.language if params.language is not None else [],
        actors=params.actors if params.actors is not None else [],
        play_sources=params.playSources if params.playSources is not None else [],
        create_time=now,
        update_time=now,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    invalidate_stats()
    return {"id": public_id(to_dict(row))}


# 编辑白名单字段（对齐旧 VideoParams）
_EDIT_FIELDS = {
    "title": "title",
    "description": "description",
    "coverImage": "cover_image",
    "category": "category",
    "episodes": "episodes",
    "region": "region",
    "director": "director",
    "status": "status",
    "playUrl": "play_url",
    "siteId": "site_id",
    "sourceUrl": "source_url",
    "sourceId": "source_id",
    "year": "year",
    "sort": "sort",
    "rating": "rating",
    "tags": "tags",
    "language": "language",
    "actors": "actors",
    "playSources": "play_sources",
}


def edit(db: Session, id_value: str, params: VideoParams) -> None:
    """保存允许的编辑字段。"""
    _validate(params)
    row = _require(db, id_value)
    data = params.model_dump(exclude_unset=True)
    for key, column in _EDIT_FIELDS.items():
        if key in data and data[key] is not None:
            setattr(row, column, data[key])
    row.update_time = datetime.now(timezone.utc).replace(tzinfo=None)
    db.commit()
    invalidate_stats()


def status(db: Session, id_value: str, params: VideoStatusParams) -> None:
    if params.status not in ALLOWED_STATUS:
        raise MovieException("字段取值无效")
    row = _require(db, id_value)
    row.status = params.status
    row.update_time = datetime.now(timezone.utc).replace(tzinfo=None)
    db.commit()
    invalidate_stats()


def sort(db: Session, id_value: str, value: int | None) -> None:
    if value is None:
        raise MovieException("排序值不能为空")
    row = _require(db, id_value)
    row.sort = value
    db.commit()


def delete(db: Session, id_value: str) -> None:
    """软删除：只把状态置为 deleted，记录与播放地址全部留在库里。

    为什么不物理删除：误删一部剧就不可恢复了；而且采集器按标题/来源去重，
    记录被删掉后下一轮很可能重新入库，「删了又回来」比留着更让人困惑。
    改成状态位后，公开列表/详情/统计天然过滤掉它（见 _apply_filters / _counts），
    真要恢复只需把 status 改回 published。
    """
    row = _require(db, id_value)
    row.status = STATUS_DELETED
    row.update_time = datetime.now(timezone.utc).replace(tzinfo=None)
    db.commit()
    invalidate_stats()


def count(db: Session) -> int:
    """影片总数（不含已软删除）。"""
    return db.execute(
        select(func.count(Video.id)).where(
            or_(Video.status.is_(None), Video.status != STATUS_DELETED)
        )
    ).scalar_one()


# ===== 统计 =====

_stats_cache: dict = {}
_stats_lock = threading.Lock()
_STATS_TTL = 300.0


def invalidate_stats() -> None:
    """影片写入后调用：立即失效统计缓存（采集器入库路径）。"""
    with _stats_lock:
        _stats_cache.pop("value", None)


def _counts(db: Session, category: str | None) -> dict:
    """上海自然日更新统计，数据库时间统一 UTC。"""
    now_sh = datetime.now(_SHANGHAI)
    start_sh = now_sh.replace(hour=0, minute=0, second=0, microsecond=0)
    start_utc = start_sh.astimezone(timezone.utc).replace(tzinfo=None)

    def build(cat: str | None):
        base = select(func.count(Video.id)).where(Video.status == "published")
        if cat:
            base = base.where(Video.category == cat)
        total = db.execute(base).scalar_one()
        today = db.execute(
            base.where(Video.update_time >= start_utc)
        ).scalar_one()
        return {"total": total, "todayUpdate": today}

    return build(category)


def stats(db: Session, category: str | None) -> dict:
    """分类统计：总量 + 今日更新 + 六大分类分项（5 分钟缓存）。"""
    with _stats_lock:
        cached = _stats_cache.get("value")
        if cached is None or time.monotonic() - cached["timestamp"] >= _STATS_TTL:
            value = dict(_counts(db, None))
            categories = {name: _counts(db, name) for name in FIXED_CATEGORIES}
            value["categoryStats"] = categories
            _stats_cache["value"] = {"timestamp": time.monotonic(), "data": value}
            cached = _stats_cache["value"]
    data = cached["data"]
    if category and isinstance(data.get("categoryStats"), dict):
        result = data["categoryStats"].get(category)
        if result is not None:
            return result
    return {"total": data.get("total"), "todayUpdate": data.get("todayUpdate")}
