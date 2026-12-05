"""协议解析：MacCMS JSON API 与 XML API 统一为影片/分类结构（移植旧 ProtocolParser）。

- JSON：{"code":1,"pagecount":N,"list":[...],"class":[...]}
- XML：<list pagecount="N"><video>...<dl><dd flag="线路名">播放串</dd></dl></video><ty id="1">分类</ty></list>
  解析时禁用 DTD/外部实体（defusedxml），防止 XXE。
"""
from __future__ import annotations

import json
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import defusedxml.ElementTree as ET

from collector.fetcher import read as http_read
from collector.play_sources import parse as parse_play_sources

# JSON 响应体大小上限 8MB（对齐旧 HttpFetcher 调用）
_JSON_LIMIT = 8 * 1024 * 1024

# MacCMS XML 的 <video> 子元素 -> 统一 vod_* 字段名（对齐旧 ProtocolParser.fields）
_XML_FIELDS = {
    "id": "vod_id",
    "name": "vod_name",
    "type": "type_name",
    "tid": "type_id",
    "pic": "vod_pic",
    "year": "vod_year",
    "area": "vod_area",
    "lang": "vod_lang",
    "actor": "vod_actor",
    "director": "vod_director",
    "des": "vod_content",
    "note": "vod_remarks",
    "tag": "vod_tag",
    "score": "vod_score",
}


class ParseError(Exception):
    """资源站数据解析失败。"""


class SourcePage:
    """资源站页面：总页数 + 影片行 + 分类行。"""

    __slots__ = ("pagecount", "videos", "categories")

    def __init__(self, pagecount: int, videos: list[dict], categories: list[dict]) -> None:
        self.pagecount = pagecount
        self.videos = videos
        self.categories = categories


def parameter(url: str, key: str, value: str) -> str:
    """替换请求参数，避免重复 pg、h 或 ac。"""
    parts = urlsplit(url)
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k != key]
    query.append((key, value))
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))


def remove(url: str, key: str) -> str:
    """移除请求参数。"""
    parts = urlsplit(url)
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k != key]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))


def _page_count(value, fallback: int = -1) -> int:
    """校验总页数，缺失或越界以 -1 标记，不误报零页成功。"""
    try:
        count = float(value)
    except (TypeError, ValueError):
        return fallback
    if count != count or count in (float("inf"), float("-inf")):
        return fallback
    if 0 <= count <= 1_000_000 and count == int(count):
        return int(count)
    return fallback


def _as_rows(value) -> list[dict]:
    """把 JSON 数组规整为 dict 列表（对齐旧 Values.rows）。"""
    if not isinstance(value, list):
        return []
    return [dict(item) for item in value if isinstance(item, dict)]


def fetch(url: str, api_type: str | None, page: int | None, task, deadline: float) -> SourcePage:
    """下载并解析列表（page=None）或某一页详情（page=N）。"""
    from collector.task import TaskContext  # 延迟导入避免循环

    assert isinstance(task, TaskContext)
    target = url if page is None else parameter(url, "pg", str(page))
    body = http_read(target, _JSON_LIMIT, deadline, task, range_request=False)

    try:
        if api_type != "xml":
            data = json.loads(body.decode("utf-8", errors="replace"))
            if not isinstance(data, dict):
                raise ParseError("接口返回不是 JSON 对象")
            try:
                code = float(data.get("code", 0))
            except (TypeError, ValueError):
                code = 0
            if code != 1:
                raise ParseError("接口 code 异常")
            count = _page_count(data.get("pagecount"))
            videos = _as_rows(data.get("list"))
            categories = _as_rows(data.get("class"))
            if page is not None and not isinstance(data.get("list"), list):
                raise ParseError("详情列表无效")
            if page is None and not isinstance(data.get("class"), list):
                raise ParseError("分类列表无效")
            return SourcePage(count, videos, categories)

        root = ET.fromstring(body)
        list_nodes = root.findall(".//list")
        count = -1 if not list_nodes else _page_count(list_nodes[0].get("pagecount"))
        videos: list[dict] = []
        categories: list[dict] = []

        for item in root.findall(".//video"):
            row: dict = {}
            for xml_tag, field in _XML_FIELDS.items():
                node = item.find(xml_tag)
                row[field] = (node.text or "").strip() if node is not None else ""
            if not row.get("vod_id") or not row.get("vod_name"):
                continue
            row["vod_class"] = row.get("type_name", "")
            sources: list[dict] = []
            for line in item.findall(".//dd"):
                sources.extend(parse_play_sources(line.get("flag") or "", line.text or ""))
            row["playSources"] = sources
            videos.append(row)

        for node in root.findall(".//ty"):
            categories.append({"type_id": node.get("id") or "", "type_name": (node.text or "").strip()})

        # XML 无分类节点时，从影片的类型名派生（对齐旧实现）
        if not categories and page is None:
            names: list[str] = []
            for video in videos:
                name = str(video.get("type_name", "")).strip()
                if name and name not in names:
                    names.append(name)
            categories = [{"type_id": str(index + 1), "type_name": name} for index, name in enumerate(names)]
        if page is None and not categories:
            raise ParseError("XML 分类为空")
        return SourcePage(count, videos, categories)
    except ParseError:
        raise
    except Exception as exc:
        raise ParseError(f"资源站数据解析失败：{exc}") from exc
