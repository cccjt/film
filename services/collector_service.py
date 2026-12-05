"""采集站服务：有界工作队列、可取消任务、全量/增量采集与定时轮次（移植旧 CollectorServiceImpl）。

架构（与旧版一致）：
- coordinator 线程池（1 线程）：串行调度「手动单站任务」与「自动轮次」，避免互相踩踏；
- workers 线程池（10 线程）：分页并发拉取与入库；
- TaskContext：任务所有权与取消信号，停止后迟到的线程不允许再写进度；
- epoch：轮次代号，stop-all 后旧轮次立即退出。

SQLite 适配：每个工作线程使用独立短会话，入库临界区由 importer 的锁串行化。
"""
from __future__ import annotations

import logging
import math
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import datetime, timezone
from urllib.parse import urlparse

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from collector.category_map import CategoryMapping
from collector.importer import save as import_video
from collector import parser as protocol_parser
from collector.playback import validate as validate_playback
from collector.task import CancelledError, TaskContext
from config import settings
from database import session_scope
from models import CollectorSite
from protocol import (
    MovieException,
    list_page,
    required,
    resolve_page,
    to_dict,
    view,
)
from schemas import SiteParams, SiteStatusParams
from services import category_service
from services.video_service import invalidate_stats

log = logging.getLogger("move.collector")

# 站点列表输出字段（对齐旧 AdminCollectorController 投影）
SITE_FIELDS = (
    "name listUrl detailUrl sourceUrl apiType status remark sort sourceCount lastCollectTime "
    "lastUpdateTime lastNewCount createdAt updatedAt lastPageCount lastCompletedPage "
    "lastSuccessPage pendingPages isInitialCollected collectStatus collectError"
)
ALLOWED_API_TYPES = {"json", "xml", "other"}
ALLOWED_STATUS = {0, 1}
# 启动后补跑首轮的等待秒数：避免重启把首轮一直往后推
FIRST_ROUND_DELAY = 60


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _public_id(site: CollectorSite) -> str:
    return str(site.legacy_id) if site.legacy_id else str(site.id)


class CollectorService:
    """单例：随 FastAPI lifespan 启动调度器、停机时收尾。"""

    def __init__(self) -> None:
        self._tasks: dict[int, TaskContext] = {}
        self._lock = threading.RLock()
        self._coordinator = ThreadPoolExecutor(max_workers=1, thread_name_prefix="collector-coordinator")
        self._workers = ThreadPoolExecutor(max_workers=10, thread_name_prefix="collector-worker")
        # 协调器在途任务（含排队未启动的），stop-all 时逐个取消
        self._coordinator_futures: list[Future] = []
        self._auto_round = False
        self._epoch = 0
        self._mapping = CategoryMapping()
        self._stop_event = threading.Event()
        self._scheduler: threading.Thread | None = None

    # ===== 查询 =====

    @property
    def mapping(self) -> CategoryMapping:
        """分类映射实例（供分类同步等接口复用）。"""
        return self._mapping

    def page(self, db: Session, params) -> dict:
        """站点分页与运行状态。"""
        page, size = resolve_page(params.page, params.pageSize, params.current, params.size, 20)
        stmt = select(CollectorSite)
        if params.status is not None:
            stmt = stmt.where(CollectorSite.status == params.status)
        if params.apiType:
            stmt = stmt.where(CollectorSite.api_type == params.apiType)
        if params.keyword:
            like = f"%{params.keyword}%"
            stmt = stmt.where(
                or_(
                    CollectorSite.name.like(like),
                    CollectorSite.list_url.like(like),
                    CollectorSite.detail_url.like(like),
                    CollectorSite.source_url.like(like),
                )
            )
        stmt = stmt.order_by(CollectorSite.sort.desc(), CollectorSite.create_time.desc(), CollectorSite.id.desc())

        total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
        rows = db.execute(stmt.offset((page - 1) * size).limit(size)).scalars().all()
        items = []
        for row in rows:
            item = view(to_dict(row), SITE_FIELDS)
            item["collecting"] = row.id in self._tasks
            item["pendingPagesCount"] = len(row.pending_pages or [])
            items.append(item)
        return list_page(items, total, page, size)

    def running(self) -> list[str]:
        """运行中采集任务的公开 ID 列表。"""
        with self._lock:
            site_ids = list(self._tasks.keys())
        result = []
        with session_scope() as session:
            for site_id in site_ids:
                site = session.get(CollectorSite, site_id)
                if site is not None:
                    result.append(_public_id(site))
        return result

    # ===== 站点管理 =====

    def create(self, db: Session, params: SiteParams) -> dict:
        site = self._payload(params)
        site.source_count = 0
        site.last_new_count = 0
        site.last_completed_page = 0
        site.last_page_count = 0
        site.last_success_page = 0
        site.pending_pages = []
        site.is_initial_collected = False
        site.collect_status = "idle"
        site.collect_error = ""
        site.create_time = _now()
        site.update_time = _now()
        db.add(site)
        db.commit()
        db.refresh(site)
        return {"id": _public_id(site)}

    def edit(self, db: Session, id_value: str, params: SiteParams) -> None:
        """修改站点前先停止任务，避免请求参数在执行中漂移。"""
        site = self._require(db, id_value, "采集站不存在")
        payload = self._payload(params)
        self.stop(db, id_value)
        site.name = payload.name
        site.list_url = payload.list_url
        site.detail_url = payload.detail_url
        site.source_url = payload.source_url
        site.api_type = payload.api_type
        site.remark = payload.remark
        site.status = payload.status
        site.sort = payload.sort
        site.update_time = _now()
        db.commit()

    def delete(self, db: Session, id_value: str) -> None:
        """删除站点前停止请求与写入。"""
        site = self._require(db, id_value, "采集站不存在")
        self.stop(db, id_value)
        db.delete(site)
        db.commit()

    def status(self, db: Session, id_value: str, params: SiteStatusParams) -> None:
        """禁用采集站时停止任务。"""
        if params.status not in ALLOWED_STATUS:
            raise MovieException("字段取值无效")
        site = self._require(db, id_value, "采集站不存在")
        if params.status == 0:
            self.stop(db, id_value)
        site.status = params.status
        site.update_time = _now()
        db.commit()

    def _payload(self, params: SiteParams) -> CollectorSite:
        """校验站点名称、协议和 URL 并构建实体。"""
        required(params.name, params.listUrl, params.detailUrl)
        if params.apiType not in ALLOWED_API_TYPES:
            raise MovieException("字段取值无效")
        if params.status not in ALLOWED_STATUS:
            raise MovieException("字段取值无效")
        for url in (params.listUrl, params.detailUrl):
            parsed = urlparse(url)
            if parsed.scheme not in ("http", "https") or not parsed.netloc:
                raise MovieException("采集地址必须是 HTTP 或 HTTPS")
        return CollectorSite(
            name=params.name,
            list_url=params.listUrl,
            detail_url=params.detailUrl,
            source_url=params.sourceUrl,
            api_type=params.apiType,
            remark=params.remark,
            status=params.status,
            sort=params.sort,
        )

    # ===== 任务控制 =====

    def start(self, db: Session, id_value: str) -> None:
        """新手动任务中止旧轮次并立即占位，避免重复启动。"""
        site = self._require(db, id_value, "采集站不存在")
        self.stop_all()
        task = TaskContext()
        with self._lock:
            self._tasks[site.id] = task
        self._set_status(site.id, "running", "")
        future = self._coordinator.submit(self._run, site.id, task, False)
        with self._lock:
            self._coordinator_futures.append(future)
        task.register_worker(future)

    def stop(self, db: Session, id_value: str) -> bool:
        """停止指定任务并保留未完成页。"""
        site = self._find(db, id_value)
        if site is None:
            return False
        with self._lock:
            task = self._tasks.get(site.id)
            if task is None:
                return False
            task.cancel()
            self._tasks.pop(site.id, None)
        self._set_status(site.id, "error", "采集被手动中止")
        return True

    def stop_all(self) -> int:
        """中止自动轮次和全部在途请求（含排队未启动的协调器任务）。"""
        with self._lock:
            self._epoch += 1
            site_ids = list(self._tasks.keys())
            futures = list(self._coordinator_futures)
            self._coordinator_futures.clear()
        stopped = 0
        for future in futures:
            future.cancel()
        for site_id in site_ids:
            with self._lock:
                task = self._tasks.pop(site_id, None)
            if task is not None:
                task.cancel()
                stopped += 1
                self._set_status(site_id, "error", "采集被手动中止")
        return stopped

    def scheduled_round(self) -> None:
        """触发一轮自动采集：正在采集时跳过该轮次。"""
        if not settings.collector_enabled:
            return
        with self._lock:
            if self._tasks or self._auto_round:
                return
            self._auto_round = True
            generation = self._epoch
        log.info("自动采集轮次已触发")
        try:
            future = self._coordinator.submit(self._auto_round_worker, generation)
            with self._lock:
                self._coordinator_futures.append(future)
        except RuntimeError:
            with self._lock:
                self._auto_round = False

    def _auto_round_worker(self, generation: int) -> None:
        """自动轮次：依次采集所有启用站点，未完成全量的补齐，其余增量。"""
        try:
            with session_scope() as session:
                site_ids = [
                    site.id
                    for site in session.execute(
                        select(CollectorSite)
                        .where(CollectorSite.status == 1)
                        .order_by(CollectorSite.sort.desc(), CollectorSite.id.desc())
                    ).scalars().all()
                ]
            for site_id in site_ids:
                with self._lock:
                    if self._epoch != generation or self._tasks:
                        return
                task = TaskContext()
                with self._lock:
                    if self._epoch != generation or self._tasks:
                        return
                    self._tasks[site_id] = task
                self._run(site_id, task, True)
        finally:
            with self._lock:
                self._auto_round = False

    # ===== 采集执行 =====

    def _run(self, site_id: int, task: TaskContext, update_only: bool) -> None:
        """执行单站任务，只有当前任务所有者允许写进度。"""
        try:
            with session_scope() as session:
                site = session.get(CollectorSite, site_id)
                if site is None:
                    return
                site_id_public = _public_id(site)
                api_type = site.api_type
                detail_url = site.detail_url or ""
                # 手动采集一律全量；定时轮次只在「已完成全量且没有待采页」时走增量，
                # 未完成全量的站点（含待采页）每轮继续全量补齐。
                incremental = bool(update_only and site.is_initial_collected and not site.pending_pages)
                last_update_time = site.last_update_time

            self._progress(site_id, task, status="running", error="")

            # 每轮采集前先同步本站分类：新分类入库、已有分类合并到全局分类。
            # 分类同步失败不阻塞影片采集（对齐旧实现）。
            try:
                with session_scope() as session:
                    site = session.get(CollectorSite, site_id)
                    if site is not None:
                        category_service.sync_site(session, site, task, self._mapping)
            except CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001
                log.warning("站点 %s 分类同步失败：%s", site_id, exc)
                task.check()

            validate_playback(detail_url, api_type, task)
            task.check()

            started = _now()
            url = detail_url
            if incremental:
                if last_update_time is not None:
                    hours = max(2, math.ceil((started - last_update_time).total_seconds() / 3600) + 1)
                else:
                    hours = 24
                url = protocol_parser.parameter(protocol_parser.remove(url, "pg"), "h", str(hours))

            first = protocol_parser.fetch(url, api_type, 1, task, time.monotonic() + 30)
            total = first.pagecount
            if total < 0 or (not incremental and total == 0):
                raise ValueError("详情接口返回无效页数")

            # 待采页：全量且页数未变时续采未完成页，否则重建队列
            pending: set[int] = set()
            resume = False
            with session_scope() as session:
                site = session.get(CollectorSite, site_id)
                if (
                    not incremental
                    and site is not None
                    and site.last_page_count == total
                    and site.pending_pages
                ):
                    pending = {p for p in site.pending_pages if isinstance(p, int) and 1 <= p <= total}
                    resume = bool(pending)
            if not resume:
                pending = set(range(1, total + 1))

            if not incremental:
                self._progress(site_id, task, last_page_count=total, pending_pages=sorted(pending))

            counters = {"count": 0, "added": 0}
            self._pages(site_id, site_id_public, task, url, api_type, pending, total, incremental, counters)
            task.check()
            if pending:
                # 首轮 10 并发后有失败页：降低并发重试一轮
                self._pages(site_id, site_id_public, task, url, api_type, pending, total, incremental, counters)
            task.check()
            if pending:
                raise ValueError(f"采集未完成，{len(pending)} 页失败，下轮继续重试")

            self._progress(
                site_id, task,
                status="idle",
                error="",
                last_collect_time=_now(),
                last_new_count=counters["added"],
                last_update_time=started if incremental else None,
                is_initial_collected=None if incremental else True,
                pending_pages=None if incremental else [],
                last_completed_page=None if incremental else total,
                last_success_page=None if incremental else total,
                source_count=None if incremental else counters["count"],
            )
            invalidate_stats()
        except CancelledError:
            pass
        except Exception as exc:  # noqa: BLE001 —— 采集失败落状态，不抛出到 API
            invalidate_stats()
            if not task.cancelled():
                try:
                    self._progress(
                        site_id, task,
                        status="error",
                        error=str(exc) or "采集失败",
                        last_collect_time=_now(),
                    )
                except CancelledError:
                    pass
        finally:
            with self._lock:
                self._tasks.pop(site_id, None)

    def _pages(
        self,
        site_id: int,
        site_id_public: str,
        task: TaskContext,
        url: str,
        api_type: str | None,
        pending: set[int],
        total: int,
        incremental: bool,
        counters: dict,
    ) -> None:
        """启动固定数量的消费者，每个消费者从共享页队列取下一页。"""
        queue = list(pending)
        queue_lock = threading.Lock()

        def consume() -> None:
            while True:
                with queue_lock:
                    if not queue:
                        return
                    page = queue.pop(0)
                try:
                    task.check()
                    result = protocol_parser.fetch(url, api_type, page, task, time.monotonic() + 30)
                    added = 0
                    for video in result.videos:
                        task.check()
                        with session_scope() as session:
                            if import_video(video, site_id_public, task, session, self._mapping):
                                added += 1
                    with queue_lock:
                        counters["count"] += len(result.videos)
                        counters["added"] += added
                        pending.discard(page)
                        # 每页入库后失效统计缓存，保证后台「今日更新」实时
                        invalidate_stats()
                        if not incremental:
                            completed = total if not pending else min(pending) - 1
                            self._progress(
                                site_id, task,
                                pending_pages=sorted(pending),
                                last_completed_page=completed,
                                last_success_page=completed,
                                source_count=counters["count"],
                                last_new_count=counters["added"],
                            )
                except CancelledError:
                    return
                except Exception as exc:  # noqa: BLE001 —— 单页失败继续其他页
                    if task.cancelled():
                        return
                    log.warning("站点 %s 第 %s 页采集失败：%s", site_id, page, exc)

        futures: list[Future] = []
        for _ in range(2 if incremental else 10):
            future = self._workers.submit(consume)
            task.register_worker(future)
            futures.append(future)
        for future in futures:
            future.result()

    def _progress(self, site_id: int, task: TaskContext, **fields) -> None:
        """只允许当前任务写入状态，避免停止后迟到的线程覆盖新任务。

        字段名到列名的映射：status -> collect_status、error -> collect_error
        （站点的启用/禁用状态列叫 status，采集状态列叫 collect_status，不能混）。
        """
        with self._lock:
            if self._tasks.get(site_id) is not task:
                raise CancelledError("任务所有权已变更")
        task.check()
        with session_scope() as session:
            site = session.get(CollectorSite, site_id)
            if site is None:
                return
            for key, value in fields.items():
                column = {"status": "collect_status", "error": "collect_error"}.get(key, key)
                # None 表示不更新；采集状态两列始终写入
                if value is not None or key in ("status", "error"):
                    setattr(site, column, value)
            site.update_time = _now()
            session.commit()

    def _set_status(self, site_id: int, status: str, error: str) -> None:
        """无任务上下文的状态写入（接口层使用）。"""
        with session_scope() as session:
            site = session.get(CollectorSite, site_id)
            if site is None:
                return
            site.collect_status = status
            site.collect_error = error
            site.update_time = _now()
            session.commit()

    # ===== 查询辅助 =====

    def _find(self, db: Session, id_value: str) -> CollectorSite | None:
        if id_value.isdigit() and len(id_value) <= 19:
            site = db.get(CollectorSite, int(id_value))
            if site is not None:
                return site
        return db.execute(
            select(CollectorSite).where(CollectorSite.legacy_id == id_value).order_by(CollectorSite.id).limit(1)
        ).scalar_one_or_none()

    def _require(self, db: Session, id_value: str, message: str) -> CollectorSite:
        site = self._find(db, id_value)
        if site is None:
            raise MovieException(message, code=404, status_code=404)
        return site

    # ===== 调度器 =====

    def start_scheduler(self) -> None:
        """启动定时采集（守护线程）：首次等待一个完整周期。"""
        # 先把库里已有的全局分类载入映射缓存，避免首轮采集前映射为空。
        with session_scope() as session:
            self._mapping.refresh(session)
        if not settings.collector_enabled:
            log.info("采集器开关已关闭（COLLECTOR_ENABLED=false），定时轮次不注册")
            return
        self._scheduler = threading.Thread(target=self._scheduler_loop, name="collector-scheduler", daemon=True)
        self._scheduler.start()
        log.info("定时采集已启动：每 %d 分钟一轮", settings.collector_interval_minutes)

    def _scheduler_loop(self) -> None:
        """启动后先补跑首轮（等待 1 分钟），之后按配置间隔循环。"""
        interval = settings.collector_interval_minutes * 60
        if self._stop_event.wait(FIRST_ROUND_DELAY):
            return
        while True:
            try:
                self.scheduled_round()
            except Exception:  # noqa: BLE001 —— 调度循环不退出
                log.exception("自动采集轮次调度异常")
            if self._stop_event.wait(interval):
                return

    def shutdown(self) -> None:
        """停机：停止全部任务与在途请求，不遗留后台采集。"""
        self._stop_event.set()
        self.stop_all()
        self._coordinator.shutdown(wait=False, cancel_futures=True)
        self._workers.shutdown(wait=False, cancel_futures=True)


# 进程级单例
collector_service = CollectorService()
