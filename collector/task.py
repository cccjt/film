"""采集任务上下文：所有权与取消信号（移植旧 TaskContext）。

每次启动采集创建独立实例；停止时关闭在途请求并取消分页任务，
停止后迟到的线程不允许再写进度（由 CollectorService 校验 tasks 归属）。
"""
from __future__ import annotations

import threading


class CancelledError(Exception):
    """采集被中止（对齐 Java CancellationException 语义）。"""


class TaskContext:
    def __init__(self) -> None:
        self._cancelled = threading.Event()
        self._lock = threading.Lock()
        self._connections: set = set()  # httpx.Response，停止时强制关闭
        self._workers: set = set()  # concurrent.futures.Future，停止时取消

    def check(self) -> None:
        """校验任务仍有效，否则抛出 CancelledError。"""
        if self._cancelled.is_set():
            raise CancelledError("采集被中止")

    def register_connection(self, response) -> None:  # noqa: ANN001
        """注册在途响应，保证停止后不遗留新请求。"""
        self.check()
        with self._lock:
            self._connections.add(response)

    def remove_connection(self, response) -> None:  # noqa: ANN001
        with self._lock:
            self._connections.discard(response)

    def register_worker(self, future) -> None:  # noqa: ANN001
        """注册分页任务；已取消的立即取消。"""
        with self._lock:
            if self._cancelled.is_set():
                future.cancel()
            else:
                self._workers.add(future)

    def cancel(self) -> None:
        """停止请求与分页任务。"""
        self._cancelled.set()
        with self._lock:
            for response in list(self._connections):
                try:
                    response.close()
                except Exception:
                    pass
            self._connections.clear()
            for future in list(self._workers):
                future.cancel()
            self._workers.clear()

    def cancelled(self) -> bool:
        return self._cancelled.is_set()
