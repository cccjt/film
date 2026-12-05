"""分类映射：资源站分类名 -> 六大父分类。

解析优先级：
1. 数据库中已合并的全局分类（site_id 为空）；
2. data/category-map.json 人工覆盖表（存在时）；
3. 内置名称规则：*片→电影、*剧→电视剧、*动漫→动漫、*综艺→综艺、记录片→纪录片，
   少量无法按后缀判断的固定口径见 _EXPLICIT，其余归「其他」。

与旧实现相比，规则内置在代码里：即使映射文件缺失，常见分类也不会全部落进「其他」。
"""
from __future__ import annotations

import json
import logging
import threading
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select

from config import settings
from models import CategoryMergeRule, VideoCategory

log = logging.getLogger("move.category_map")

PARENTS = ["电影", "电视剧", "动漫", "综艺", "纪录片", "其他"]

# 资源站常见别名归一
_ALIASES = {"记录片": "纪录片", "纪录": "纪录片", "其它": "其他"}

# 后缀规则无法覆盖、但资源站分类口径已确认的名称
_EXPLICIT = {
    "动漫片": "动漫",
    "动画": "动漫",
    "惊悚": "电影",
    "真人秀": "综艺",
    "综艺片": "综艺",
    "预告片": "其他",
    "短剧大全": "电视剧",
    # 带「剧/片」字样但属于题材词，不能按后缀归类
    "喜剧": "其他",
    "漫剧": "其他",
}


def normalize(name: str | None) -> str:
    """分类名归一：去空白并处理常见别名。"""
    text = (name or "").strip()
    return _ALIASES.get(text, text)


def variants(name: str | None) -> list[str]:
    """返回归一后同名的全部原始写法（合并迁移影片时按这些写法匹配）。"""
    key = normalize(name)
    if not key:
        return []
    result = [key]
    for raw, target in _ALIASES.items():
        if normalize(raw) == key and raw not in result:
            result.append(raw)
    return result


@dataclass(frozen=True)
class MergeTarget:
    """合并规则解析后的目标分类。"""

    name: str
    is_parent: bool
    parent: str


def _suffix_bucket(key: str) -> str:
    if key.endswith("纪录片"):
        return "纪录片"
    if key.endswith("动漫"):
        return "动漫"
    if key.endswith("综艺"):
        return "综艺"
    if key.endswith("电视剧"):
        return "电视剧"
    if key.endswith("剧"):
        return "电视剧"
    if key.endswith("电影"):
        return "电影"
    if key.endswith("片"):
        return "电影"
    return "其他"


def strong_bucket(name: str | None) -> str | None:
    """返回能明确判定的父分类；题材词等无法确定的返回 None。"""
    key = normalize(name)
    if not key:
        return None
    if key in PARENTS:
        return key
    if key in _EXPLICIT:
        return _EXPLICIT[key]
    parent = _suffix_bucket(key)
    return None if parent == "其他" else parent


def bucket(name: str | None) -> str:
    """按内置规则返回父分类（无法明确的归「其他」）。"""
    return strong_bucket(name) or "其他"


class CategoryMapping:
    """进程级分类映射：合并规则 + 文件覆盖 + 数据库全局分类缓存 + 内置规则。"""

    def __init__(self, path: str | None = None) -> None:
        self._path = Path(path or settings.category_map)
        self._lock = threading.Lock()
        self._file: dict[str, str] = {}
        self._database: dict[str, str] = {}
        self._merge: dict[str, MergeTarget] = {}
        self._load()

    def _load(self) -> None:
        """加载人工覆盖表；文件不存在时直接使用内置规则。"""
        if not self._path.exists():
            return
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as exc:
            log.warning("分类映射文件读取失败，使用内置规则：%s", exc)
            return
        if not isinstance(data, dict):
            log.warning("分类映射文件格式无效，使用内置规则")
            return
        self._file = {
            normalize(key): str(value).strip()
            for key, value in data.items()
            if normalize(key) and str(value).strip() in PARENTS
        }

    def refresh(self, db) -> None:  # noqa: ANN001
        """从数据库刷新全局分类与合并规则缓存（同步分类、合并分类后调用）。"""
        rows = db.execute(
            select(
                VideoCategory.type_name,
                VideoCategory.parent_category,
                VideoCategory.is_parent,
            ).where(VideoCategory.site_id == "")
        ).all()
        cache = {
            normalize(type_name): parent
            for type_name, parent, is_parent in rows
            if not is_parent and normalize(type_name) and parent in PARENTS
        }
        parents = {
            normalize(type_name)
            for type_name, _, is_parent in rows
            if is_parent and normalize(type_name)
        }
        merge: dict[str, MergeTarget] = {}
        for rule in db.execute(select(CategoryMergeRule)).scalars().all():
            key = normalize(rule.source_name)
            if not key:
                continue
            target = normalize(rule.target_name)
            is_parent = bool(rule.target_is_parent) or target in parents
            if is_parent:
                parent = target if target in PARENTS else (rule.target_parent or "其他")
            else:
                parent = cache.get(target) or rule.target_parent or bucket(target)
            merge[key] = MergeTarget(
                name=(rule.target_name or "").strip(),
                is_parent=is_parent,
                parent=parent if parent in PARENTS else "其他",
            )
        with self._lock:
            self._database = cache
            self._merge = merge

    def merged(self, name: str | None) -> MergeTarget | None:
        """返回该分类命中的合并目标；没有规则时返回 None。"""
        key = normalize(name)
        with self._lock:
            return self._merge.get(key)

    def type_name(self, name: str | None) -> str:
        """合并后的规范类型名：目标是具体类型时统一成目标名；目标是父分类时保留原名。"""
        rule = self.merged(name)
        if rule is not None and not rule.is_parent:
            return rule.name
        return (name or "").strip()

    def parent_target(self, name: str | None) -> str:
        """父分类名本身若是合并规则的源，统一到目标父分类。"""
        key = normalize(name)
        with self._lock:
            rule = self._merge.get(key)
        if rule is not None and rule.is_parent:
            return rule.name
        return (name or "").strip()

    def base_category(self, name: str | None) -> str:
        """只按人工覆盖表与内置规则判断（供分类合并脚本使用）。"""
        key = normalize(name)
        with self._lock:
            parent = self._file.get(key)
        return parent or bucket(key)

    def strong_category(self, name: str | None) -> str | None:
        """能明确判定时返回父分类：合并规则优先，其次人工覆盖表与内置规则。"""
        key = normalize(name)
        with self._lock:
            rule = self._merge.get(key)
            parent = self._file.get(key)
        if rule is not None:
            return rule.parent
        return parent or strong_bucket(key)

    def category(self, name: str | None) -> str:
        """返回父分类：合并规则优先，其次数据库口径、文件覆盖，最后内置规则。"""
        key = normalize(name)
        with self._lock:
            rule = self._merge.get(key)
            parent = self._database.get(key) or self._file.get(key)
        if rule is not None:
            return rule.parent
        return parent or bucket(key)
