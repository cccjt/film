"""影片入库：清洗、同名去重与线路合并（移植旧 VideoImporter）。

- 同名影片只保留一行：新线路按 vod_play_from 合并进旧行（旧线路保留位置，同线路被替换）；
- type_name 为空时回查本站分类表补名；
- 标签 = 分类名 + vod_tag + vod_class + 语言（有序去重）；
- 评分夹取 0~10；年份缺省取当前年；状态固定 published。
"""
from __future__ import annotations

import threading
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from collector.category_map import CategoryMapping
from collector.play_sources import languages as parse_languages, parse as parse_play_sources, split_values
from collector.task import TaskContext
from models import Video, VideoCategory

# 串行化「查重 + 写入」临界区，防止并发分页把同名影片插成两行。
# 分类合并迁移时也持有该锁，避免迁移与采集同时改同一批影片。
save_lock = threading.Lock()


def _text(row: dict, key: str) -> str:
    value = row.get(key)
    return "" if value is None else str(value)


def _number(row: dict, key: str, fallback: float = 0.0) -> float:
    try:
        return float(str(row.get(key, fallback)))
    except (TypeError, ValueError):
        return fallback


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def save(detail: dict, site_id: str, task: TaskContext, session: Session, mapping: CategoryMapping) -> bool:
    """入库单片，返回是否为新插入。"""
    task.check()
    title = _text(detail, "vod_name")
    if not title:
        return False

    with save_lock:
        old = session.execute(
            select(Video).where(Video.title == title).order_by(Video.id).limit(1)
        ).scalar_one_or_none()

        name = _text(detail, "type_name")
        if not name:
            category = session.execute(
                select(VideoCategory)
                .where(
                    VideoCategory.site_id == site_id,
                    VideoCategory.type_id == _text(detail, "type_id"),
                    VideoCategory.is_parent.is_(False),
                )
                .limit(1)
            ).scalar_one_or_none()
            if category is not None:
                name = category.type_name or ""

        incoming = detail.get("playSources") or []
        if not incoming:
            incoming = parse_play_sources(_text(detail, "vod_play_from"), _text(detail, "vod_play_url"))

        # 旧线路在前、同线路被新数据替换（dict 保持插入顺序，语义同旧 LinkedHashMap）
        sources: dict[str, dict] = {}
        for source in (old.play_sources if old and old.play_sources else []):
            if isinstance(source, dict):
                sources[str(source.get("vod_play_from", ""))] = dict(source)
        for source in incoming:
            if isinstance(source, dict):
                sources[str(source.get("vod_play_from", ""))] = source
        lines = list(sources.values())

        lang_list = parse_languages(_text(detail, "vod_lang"))
        # 合并规则会把「原分类」的类型名统一成目标类型名，标签与分类口径保持一致
        type_name = mapping.type_name(name)
        tags: list[str] = []
        for tag in ([type_name] if type_name else []) + split_values(_text(detail, "vod_tag")) + split_values(_text(detail, "vod_class")) + lang_list:
            if tag and tag not in tags:
                tags.append(tag)

        year_raw = int(_number(detail, "vod_year", 0))
        now = _now()
        entity = Video(
            title=title,
            description=_text(detail, "vod_content").replace("\u3000\u3000", "").strip(),
            cover_image=_text(detail, "vod_pic"),
            category=(old.category if (not name and old) else mapping.category(name)),
            episodes=_text(detail, "vod_remarks"),
            region=(old.region if (not _text(detail, "vod_area") and old) else _text(detail, "vod_area").strip()),
            director=_text(detail, "vod_director"),
            status="published",
            play_url=(lines[0]["vod_play_url"][0]["play_url"] if lines and lines[0].get("vod_play_url") else ""),
            site_id=site_id,
            source_url=site_id,
            source_id=_text(detail, "vod_id"),
            year=(year_raw if year_raw > 0 else (old.year if old and old.year else now.year)),
            sort=0,
            rating=max(0.0, min(10.0, _number(detail, "vod_score", 0))),
            tags=(old.tags if (not tags and old) else tags),
            language=(old.language if (not lang_list and old) else lang_list),
            actors=split_values(_text(detail, "vod_actor")),
            play_sources=lines,
        )

        task.check()
        if old is None:
            entity.create_time = now
            entity.update_time = now
            session.add(entity)
        else:
            old.description = entity.description
            old.cover_image = entity.cover_image
            old.category = entity.category
            old.episodes = entity.episodes
            old.region = entity.region
            old.director = entity.director
            old.status = entity.status
            old.play_url = entity.play_url
            old.site_id = entity.site_id
            old.source_url = entity.source_url
            old.source_id = entity.source_id
            old.year = entity.year
            old.rating = entity.rating
            old.tags = entity.tags
            old.language = entity.language
            old.actors = entity.actors
            old.play_sources = entity.play_sources
            old.update_time = now
        session.commit()
        return old is None
