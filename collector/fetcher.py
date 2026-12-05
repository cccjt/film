"""有超时、响应大小上限与取消能力的 HTTP 采集器（移植旧 HttpFetcher）。

- deadline 为整条调用链共同的截止时间（单调时钟，不受系统时间调整影响）；
- limit 为响应字节上限；探测播放地址时用 Range 头只取头部样本；
- 读取过程中响应 task.check()，停止后立即中断。
"""
from __future__ import annotations

import time

import httpx

from collector.task import TaskContext

USER_AGENT = "HomeCollector/1.0"
_CONNECT_TIMEOUT = 10.0

_client: httpx.Client | None = None
_client_lock = __import__("threading").Lock()


def _shared_client() -> httpx.Client:
    """进程级共享客户端（httpx.Client 线程安全，内部维护连接池）。"""
    global _client
    with _client_lock:
        if _client is None or _client.is_closed:
            _client = httpx.Client(
                headers={"User-Agent": USER_AGENT},
                follow_redirects=True,
                limits=httpx.Limits(max_connections=32, max_keepalive_connections=16),
            )
        return _client


class FetchError(Exception):
    """资源站请求失败（对齐旧 IllegalStateException 包装）。"""


def read(url: str, limit: int, deadline: float, task: TaskContext, range_request: bool = False) -> bytes:
    """限量下载响应体并关闭连接。

    :param url: 目标地址（仅 http/https）
    :param limit: 响应字节上限
    :param deadline: time.monotonic() 截止时间
    :param task: 任务上下文，用于取消
    :param range_request: 是否发送 Range 头只取前 limit 字节
    """
    task.check()
    if not url.lower().startswith(("http://", "https://")):
        raise FetchError("不是 HTTP 地址")

    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise FetchError("请求超时")

    headers = {"Range": f"bytes=0-{limit - 1}"} if range_request else {}
    timeout = httpx.Timeout(connect=min(_CONNECT_TIMEOUT, remaining), read=min(_CONNECT_TIMEOUT, remaining),
                            write=min(_CONNECT_TIMEOUT, remaining), pool=min(_CONNECT_TIMEOUT, remaining))
    try:
        with _shared_client().stream("GET", url, headers=headers, timeout=timeout) as response:
            task.register_connection(response)
            try:
                if response.status_code < 200 or response.status_code >= 300:
                    raise FetchError(f"HTTP {response.status_code}")
                chunks: list[bytes] = []
                total = 0
                for chunk in response.iter_bytes():
                    task.check()
                    if time.monotonic() > deadline:
                        raise FetchError("请求超时")
                    chunks.append(chunk)
                    total += len(chunk)
                    if total >= limit:
                        break
                body = b"".join(chunks)
                if not range_request and len(body) >= limit:
                    # 非 Range 请求达到上限：再读一块，仍有数据则判超限
                    if next(response.iter_bytes(), b""):
                        raise FetchError("响应超过大小限制")
                return body[:limit] if range_request else body
            finally:
                task.remove_connection(response)
    except FetchError:
        task.check()
        raise
    except httpx.HTTPError as exc:
        task.check()
        raise FetchError(f"资源站请求失败：{exc}") from exc
    except Exception as exc:
        task.check()
        raise FetchError(f"资源站请求失败：{exc}") from exc
