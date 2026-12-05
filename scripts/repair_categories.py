"""合并采集站分类到全局分类，并按可确认的来源分类校验/修复影片库。

默认 dry-run，只读（会访问采集站拉取分类，但不写数据库）：
    cd /opt/film
    .venv/bin/python scripts/repair_categories.py

确认报告后写库：
    .venv/bin/python scripts/repair_categories.py --apply

处理口径：
- 全局分类：同名分类只保留一条，type_id = 分类名；父级优先按名称规则，其次按资源站 type_pid 层级；
- 站点分类：保留各站点记录，供后台按站点筛选与采集时 type_id 回查；
- 影片：扫描全部影片，从 tags 中识别可确认的来源分类；只做「其他 -> 具体分类」或
  「具体分类 -> 另一个具体分类」的修正，不把已归类影片降级成「其他」。
"""
from __future__ import annotations

import argparse
import collections
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sqlalchemy import select, update  # noqa: E402

from collector.category_map import PARENTS, CategoryMapping  # noqa: E402
from collector.task import TaskContext  # noqa: E402
from database import SessionLocal  # noqa: E402
from models import CollectorSite, Video, VideoCategory  # noqa: E402
from services import category_service  # noqa: E402

BUCKET_ORDER = {name: index for index, name in enumerate(PARENTS)}
# 资源站分类表里没有、但影片 tags 大量使用且语义明确的来源分类，补进全局分类树
EXTRA_CATEGORIES = {
    "动画": "动漫",
    "惊悚": "电影",
    "真人秀": "综艺",
}
BATCH_SIZE = 5000
SAMPLE_LIMIT = 3


def public_id(site: CollectorSite) -> str:
    return str(site.legacy_id) if site.legacy_id else str(site.id)


def fetch_categories(db) -> tuple[list[CollectorSite], dict[str, list[dict]], list[tuple[str, str]]]:
    """拉取所有启用站点的分类；单站失败只记录，不阻塞。"""
    sites = db.execute(
        select(CollectorSite)
        .where(CollectorSite.status == 1)
        .order_by(CollectorSite.sort.desc(), CollectorSite.id)
    ).scalars().all()
    fetched: dict[str, list[dict]] = {}
    errors: list[tuple[str, str]] = []
    print("=== 1. 拉取采集站分类 ===")
    for site in sites:
        try:
            values = category_service._fetch(site, TaskContext())
            fetched[public_id(site)] = values
            print(f"  [OK]   {site.name or site.id}: {len(values)} 个分类")
        except Exception as exc:  # noqa: BLE001 —— 单站失败继续
            errors.append((site.name or str(site.id), str(exc) or exc.__class__.__name__))
            print(f"  [FAIL] {site.name or site.id}: {exc}")
    return sites, fetched, errors


STRONG_WEIGHT = 10  # 名称规则或 type_pid 层级能明确判定
WEAK_WEIGHT = 1  # 只能落到「其他」的默认值


def resolve_parent(value: dict, by_id: dict[str, dict], mapping: CategoryMapping) -> tuple[str, int]:
    """按名称规则 + type_pid 层级确定父级，并返回可信权重（不读数据库）。"""
    name = str(value.get("type_name") or "").strip()
    own = mapping.strong_category(name)
    if own is not None:
        return own, STRONG_WEIGHT
    pid = value.get("type_pid")
    if pid in (None, "", 0, "0"):
        return "其他", WEAK_WEIGHT
    seen: set[str] = set()
    current = str(pid)
    root = ""
    while current and current not in seen:
        seen.add(current)
        node = by_id.get(current)
        if node is None:
            break
        root = str(node.get("type_name") or "").strip()
        parent_id = node.get("type_pid")
        if parent_id in (None, "", 0, "0"):
            break
        current = str(parent_id)
    if root:
        parent = mapping.strong_category(root)
        if parent is not None:
            return parent, STRONG_WEIGHT
    return "其他", WEAK_WEIGHT


def build_canonical(
    existing: list[VideoCategory],
    fetched: dict[str, list[dict]],
    mapping: CategoryMapping,
) -> tuple[dict[str, str], dict[str, collections.Counter]]:
    """汇总各站分类与旧库记录，按 (名称, 父级) 加权投票得到统一父级。"""
    votes: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)

    for values in fetched.values():
        by_id = {
            str(value.get("type_id") or ""): {
                "type_name": str(value.get("type_name") or "").strip(),
                "type_pid": value.get("type_pid"),
            }
            for value in values
            if str(value.get("type_name") or "").strip()
        }
        seen: set[str] = set()
        for value in values:
            name = str(value.get("type_name") or "").strip()
            if not name or name in seen:
                continue
            seen.add(name)
            parent, weight = resolve_parent(value, by_id, mapping)
            votes[name][parent] += weight

    for row in existing:
        name = str(row.type_name or "").strip()
        if not name:
            continue
        parent = row.parent_category if row.parent_category in BUCKET_ORDER else mapping.base_category(name)
        votes[name][parent] += WEAK_WEIGHT

    canonical: dict[str, str] = {}
    for name, counter in votes.items():
        top = max(counter.values())
        candidates = [parent for parent, count in counter.items() if count == top]
        base = mapping.base_category(name)
        if base in candidates:
            canonical[name] = base
        else:
            canonical[name] = min(candidates, key=lambda parent: BUCKET_ORDER.get(parent, 99))

    # 补入资源站分类表没有、但影片 tags 中大量使用的明确分类
    for name, parent in EXTRA_CATEGORIES.items():
        canonical.setdefault(name, parent)
    return canonical, votes


def report_categories(canonical: dict[str, str], votes: dict[str, collections.Counter]) -> None:
    print("\n=== 2. 全局分类合并口径 ===")
    print(f"  全局分类共 {len(canonical)} 个")
    distribution = collections.Counter(canonical.values())
    for parent in PARENTS:
        print(f"    {parent}: {distribution.get(parent, 0)}")

    conflicts = [
        (name, counter, canonical[name])
        for name, counter in sorted(votes.items())
        if len({parent for parent in counter if counter[parent] > 0}) > 1
    ]
    print(f"  父级存在冲突的名称 {len(conflicts)} 个：")
    for name, counter, chosen in conflicts[:60]:
        detail = " / ".join(f"{parent}×{count}" for parent, count in counter.most_common())
        print(f"    {name}: {detail} -> {chosen}")
    if len(conflicts) > 60:
        print(f"    ... 其余 {len(conflicts) - 60} 个省略")

    print("\n  各父级下分类：")
    for parent in PARENTS:
        names = sorted(name for name, value in canonical.items() if value == parent)
        if names:
            print(f"    [{parent}] " + "、".join(names))


def now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def apply_categories(db, canonical: dict[str, str], fetched: dict[str, list[dict]], apply: bool) -> tuple[int, int]:
    """写入全局分类与站点映射，返回（新增, 更新）数量。"""
    existing = db.execute(select(VideoCategory)).scalars().all()
    by_key = {(row.site_id, row.type_id): row for row in existing}
    created = updated = 0
    stamp = now()

    # 全局分类：每个名称一条，type_id = 分类名
    for name, parent in canonical.items():
        row = by_key.get(("", name))
        if row is None:
            created += 1
            if apply:
                db.add(
                    VideoCategory(
                        type_id=name,
                        type_name=name,
                        parent_category=parent,
                        site_id="",
                        is_parent=False,
                        visible=True,
                        sort=0,
                        create_time=stamp,
                        update_time=stamp,
                    )
                )
        elif row.parent_category != parent or row.type_name != name:
            updated += 1
            if apply:
                row.type_name = name
                row.parent_category = parent
                row.update_time = stamp

    # 六大父分类：固定排序，便于前台侧栏稳定展示
    for parent in PARENTS:
        sort = BUCKET_ORDER[parent] + 1
        row = by_key.get(("", "parent_" + parent))
        if row is None:
            created += 1
            if apply:
                db.add(
                    VideoCategory(
                        type_id="parent_" + parent,
                        type_name=parent,
                        parent_category=parent,
                        site_id="",
                        is_parent=True,
                        visible=True,
                        sort=sort,
                        create_time=stamp,
                        update_time=stamp,
                    )
                )
        elif row.parent_category != parent or row.type_name != parent or row.is_parent is not True:
            updated += 1
            if apply:
                row.type_name = parent
                row.parent_category = parent
                row.is_parent = True
                row.sort = sort
                row.update_time = stamp
        elif row.sort != sort:
            updated += 1
            if apply:
                row.sort = sort
                row.update_time = stamp

    # 站点分类映射：保留原 type_id，父级统一成全局口径
    for site_id, values in fetched.items():
        used_parents: set[str] = set()
        seen: set[str] = set()
        for value in values:
            type_id = str(value.get("type_id") or "").strip()
            name = str(value.get("type_name") or "").strip()
            if not name:
                continue
            key = type_id or name
            if key in seen:
                continue
            seen.add(key)
            parent = canonical.get(name, "其他")
            used_parents.add(parent)
            row = by_key.get((site_id, key))
            if row is None:
                created += 1
                if apply:
                    db.add(
                        VideoCategory(
                            type_id=key,
                            type_name=name,
                            parent_category=parent,
                            site_id=site_id,
                            is_parent=False,
                            visible=True,
                            sort=0,
                            create_time=stamp,
                            update_time=stamp,
                        )
                    )
            elif row.type_name != name or row.parent_category != parent:
                updated += 1
                if apply:
                    row.type_name = name
                    row.parent_category = parent
                    row.update_time = stamp

        # 站点父分类：保证后台按站点筛选时仍能组成完整分类树
        for parent in used_parents:
            sort = BUCKET_ORDER.get(parent, len(PARENTS)) + 1
            key = "parent_" + parent
            row = by_key.get((site_id, key))
            if row is None:
                created += 1
                if apply:
                    db.add(
                        VideoCategory(
                            type_id=key,
                            type_name=parent,
                            parent_category=parent,
                            site_id=site_id,
                            is_parent=True,
                            visible=True,
                            sort=sort,
                            create_time=stamp,
                            update_time=stamp,
                        )
                    )
            elif row.parent_category != parent or row.type_name != parent or row.is_parent is not True:
                updated += 1
                if apply:
                    row.type_name = parent
                    row.parent_category = parent
                    row.is_parent = True
                    row.sort = sort
                    row.update_time = stamp

    if apply:
        db.commit()
    return created, updated


def detect_parent(tags, canonical: dict[str, str]) -> tuple[str, str] | None:
    """从影片 tags[0] 识别来源分类，返回（分类名, 父分类）。

    采集器入库时总会把资源站的 type_name 放在 tags[0]；后面的标签是题材/语言，
    再往后找容易把「日剧」「短片」这类题材词误当分类，因此只认第一个标签。
    """
    if isinstance(tags, str):
        try:
            tags = json.loads(tags)
        except (TypeError, ValueError):
            return None
    if not isinstance(tags, list) or not tags:
        return None
    name = str(tags[0] or "").strip()
    if name and name in canonical:
        return name, canonical[name]
    return None


def repair_videos(db, canonical: dict[str, str], apply: bool) -> dict:
    """全量扫描影片并按可确认的来源分类修正 category。"""
    transitions: collections.Counter = collections.Counter()
    samples: dict[tuple[str, str], list[str]] = collections.defaultdict(list)
    scanned = 0
    changed = 0
    last_id = 0

    while True:
        rows = db.execute(
            select(Video.id, Video.title, Video.category, Video.tags)
            .where(Video.id > last_id)
            .order_by(Video.id)
            .limit(BATCH_SIZE)
        ).all()
        if not rows:
            break
        last_id = rows[-1][0]
        updates: dict[str, list[int]] = collections.defaultdict(list)
        for video_id, title, category, tags in rows:
            scanned += 1
            current = category or "其他"
            hit = detect_parent(tags, canonical)
            if hit is None:
                continue
            name, target = hit
            if target == current:
                continue
            # 不把已经归到具体分类的影片降级成「其他」
            if target == "其他":
                continue
            # 动画/惊悚/真人秀是补充的标签分类：只把「其他」里的影片归位，
            # 不把已经明确归类的电影/电视剧/动漫/综艺改到另一个父级。
            if name in EXTRA_CATEGORIES and current != "其他":
                continue
            transitions[(current, target)] += 1
            changed += 1
            if len(samples[(current, target)]) < SAMPLE_LIMIT:
                tag_text = "、".join(str(tag) for tag in (tags or [])[:4])
                samples[(current, target)].append(f"《{title}》[{tag_text}]")
            updates[target].append(video_id)
        if apply and updates:
            table = Video.__table__
            # 按目标分类分组更新：每批最多 6 条 UPDATE，避免逐条往返拖慢远程库
            for target, ids in updates.items():
                db.execute(
                    update(table).where(table.c.id.in_(ids)).values(category=target)
                )
            db.commit()

    print("\n=== 4. 影片库校验 ===")
    print(f"  扫描影片：{scanned} 部")
    print(f"  需要修正：{changed} 部")
    if not transitions:
        print("  没有需要修正的影片")
    for (source, target), count in transitions.most_common():
        print(f"    {source} -> {target}: {count} 部")
        for sample in samples[(source, target)]:
            print(f"      {sample}")
    return {"scanned": scanned, "changed": changed, "transitions": transitions}


def ensure_coverage(db, canonical: dict[str, str], apply: bool) -> dict:
    """确保每部影片的 category 都有可见父分类、每个子分类都有父级。"""
    print("\n=== 分类覆盖检查 ===")
    parents = {
        row.type_name: row
        for row in db.execute(
            select(VideoCategory).where(VideoCategory.site_id == "", VideoCategory.is_parent.is_(True))
        ).scalars().all()
    }
    video_categories = sorted({
        str(name).strip()
        for name in db.execute(select(Video.category).distinct()).scalars().all()
        if name and str(name).strip()
    })
    missing_parents = [name for name in video_categories if name not in parents]
    hidden_parents = [name for name in video_categories if name in parents and not parents[name].visible]

    children = db.execute(
        select(VideoCategory).where(VideoCategory.site_id == "", VideoCategory.is_parent.is_(False))
    ).scalars().all()
    orphan_child_parents = sorted({
        child.parent_category
        for child in children
        if child.parent_category
        and child.parent_category not in parents
        and child.parent_category not in missing_parents
    })
    global_names = {child.type_name for child in children}
    site_names = db.execute(
        select(VideoCategory.type_name).where(
            VideoCategory.site_id != "", VideoCategory.is_parent.is_(False)
        )
    ).scalars().all()
    missing_global = sorted({
        str(name).strip()
        for name in site_names
        if name and str(name).strip() not in global_names and str(name).strip() not in canonical
    })

    print(f"  影片分类 {len(video_categories)} 种：缺父分类 {len(missing_parents)}，父分类被隐藏 {len(hidden_parents)}")
    print(f"  全局子分类 {len(children)} 个：缺父级 {len(orphan_child_parents)}，站点分类未合并 {len(missing_global)}")
    if missing_parents:
        print("    缺父分类：", "、".join(missing_parents))
    if hidden_parents:
        print("    被隐藏：", "、".join(hidden_parents))
    if orphan_child_parents:
        print("    缺父级：", "、".join(orphan_child_parents))
    if missing_global:
        print("    未合并：", "、".join(missing_global))

    fixed = 0
    if apply:
        stamp = now()
        for name in sorted(set(missing_parents) | set(orphan_child_parents)):
            db.add(
                VideoCategory(
                    type_id="parent_" + name,
                    type_name=name,
                    parent_category=name,
                    site_id="",
                    is_parent=True,
                    visible=True,
                    sort=BUCKET_ORDER.get(name, len(PARENTS)) + 1,
                    create_time=stamp,
                    update_time=stamp,
                )
            )
            fixed += 1
        for name in missing_global:
            db.add(
                VideoCategory(
                    type_id=name,
                    type_name=name,
                    parent_category=canonical.get(name, "其他"),
                    site_id="",
                    is_parent=False,
                    visible=True,
                    sort=0,
                    create_time=stamp,
                    update_time=stamp,
                )
            )
            fixed += 1
        if fixed:
            db.commit()
    print(f"  覆盖修复：{fixed if apply else 0} 条" + ("" if apply else "（dry-run 未写库）"))
    return {
        "missingParents": missing_parents,
        "hiddenParents": hidden_parents,
        "missingGlobal": missing_global,
        "fixed": fixed if apply else 0,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="合并分类并修复影片库（默认 dry-run）")
    parser.add_argument("--apply", action="store_true", help="写库执行；不加时为只读 dry-run")
    args = parser.parse_args()

    print(f"模式：{'APPLY（会写库）' if args.apply else 'DRY-RUN（只读）'}\n")
    mapping = CategoryMapping()
    db = SessionLocal()
    try:
        sites, fetched, errors = fetch_categories(db)
        existing = db.execute(select(VideoCategory).where(VideoCategory.is_parent.is_(False))).scalars().all()
        canonical, votes = build_canonical(existing, fetched, mapping)
        report_categories(canonical, votes)

        created, updated = apply_categories(db, canonical, fetched, args.apply)
        print("\n=== 3. 分类入库 ===")
        print(f"  全局分类 + 站点映射：新增 {created} 条，更新 {updated} 条")

        result = repair_videos(db, canonical, args.apply)
        coverage = ensure_coverage(db, canonical, args.apply)
        print("\n=== 5. 结果 ===")
        print(f"  采集站：{len(sites)} 个，失败 {len(errors)} 个")
        if errors:
            for name, error in errors:
                print(f"    失败 {name}: {error}")
        print(
            f"  分类覆盖：缺父分类 {len(coverage['missingParents'])}，"
            f"隐藏父分类 {len(coverage['hiddenParents'])}，"
            f"未合并分类 {len(coverage['missingGlobal'])}"
        )
        if args.apply:
            print(f"  已写库：分类 {created + updated} 条，影片 {result['changed']} 部，覆盖修复 {coverage['fixed']} 条")
        else:
            print("  DRY-RUN 未写库；确认后加 --apply 执行。")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
