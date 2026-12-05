"""播放列表解析：兼容标准、三美元、量子源、反向 hash 及liangzi 格式（移植旧 PlaySources）。

输入为 MacCMS 的 vod_play_from（线路名）与 vod_play_url（播放串），
输出统一为 [{"vod_play_from": 线路名, "vod_play_url": [{"name": 剧集名, "play_url": 地址}]}]。
"""
from __future__ import annotations

import re

_HTTP_URL = re.compile(r"https?://.*", re.DOTALL)
_DIRECT_MEDIA = re.compile(r".*\.(m3u8|mp4|webm)([?#].*)?$", re.IGNORECASE | re.DOTALL)
_ALIAS_ZH = {"汉语普通话": "国语", "普通话": "国语", "英文": "英语", "日文": "日语", "韩文": "韩语"}


def _direct(url: str) -> bool:
    """常见直链媒体格式（m3u8/mp4/webm）。"""
    return bool(_DIRECT_MEDIA.fullmatch(url or ""))


def first_url(source: dict) -> str:
    """取线路第一集地址。"""
    episodes = source.get("vod_play_url") or []
    if not episodes:
        return ""
    return str(episodes[0].get("play_url", ""))


def _add(result: list, seen: set, name: str, url: str) -> None:
    """写入非空且唯一的剧集。"""
    name, url = name.strip(), url.strip()
    if name and url and url not in seen:
        seen.add(url)
        result.append({"name": name, "play_url": url})


def parse(from_line: str | None, raw: str | None) -> list[dict]:
    """按线路与剧集解析、去重，直链线路优先。"""
    if not from_line or not raw or not from_line.strip() or not raw.strip():
        return []

    # 多线路：from 与 raw 都以 $$$ 分隔，逐线路递归后按直链优先排序
    if "$$$" in from_line:
        names = from_line.split("$$$")
        lines = raw.split("$$$")
        result: list[dict] = []
        for index, name in enumerate(names):
            result.extend(parse(name, lines[index] if index < len(lines) else ""))
        result.sort(key=lambda source: _direct(first_url(source)), reverse=True)
        return result

    episodes: list[dict] = []
    seen: set[str] = set()

    if from_line.strip().lower() == "liangzi" and _HTTP_URL.fullmatch(raw):
        # 量子源特殊格式：$ 分隔，段内 # 后是下一集名字
        for line in raw.split("$$$"):
            if ".m3u8" not in line:
                continue
            next_name = "第01集"
            for segment in line.split("$"):
                pos = segment.find("#")
                url = segment if pos < 0 else segment[:pos]
                _add(episodes, seen, next_name, url)
                next_name = "" if pos < 0 else segment[pos + 1:]
    else:
        triple = "$$$" in raw
        reverse_count = sum(1 for part in raw.split("$") if _HTTP_URL.fullmatch(part) and "#" in part)
        reverse = not triple and reverse_count >= 2
        separator = "$$$" if triple else "$" if reverse else "#"
        for entry in raw.split(separator):
            pos = entry.find("#" if reverse else "$")
            if pos < 0:
                continue
            if reverse:
                _add(episodes, seen, entry[pos + 1:], entry[:pos])
            else:
                _add(episodes, seen, entry[:pos], entry[pos + 1:])

    if not episodes:
        return []
    return [{"vod_play_from": from_line.strip(), "vod_play_url": episodes}]


def languages(value: str | None) -> list[str]:
    """分割中英文多值元数据并规范化语言别名（移植旧 VideoImporter.languages/split）。"""
    if not value:
        return []
    parts = re.split(r"[,，/、;；|]+", value)
    out: list[str] = []
    for part in parts:
        text = part.strip()
        if not text:
            continue
        text = _ALIAS_ZH.get(text, text)
        if text not in out:
            out.append(text)
    return out


def split_values(value: str | None) -> list[str]:
    """分割中英文多值元数据（移植旧 VideoImporter.split）。"""
    if not value:
        return []
    out: list[str] = []
    for part in re.split(r"[,，/、;；|]+", value):
        text = part.strip()
        if text and text not in out:
            out.append(text)
    return out
