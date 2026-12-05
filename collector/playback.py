"""播放地址校验：抽样探测媒体文件、HLS 子清单与 AES-128 分片（移植旧 PlaybackValidator）。

采集前先验证资源站真实可播：抽样前三页最多 12 个播放地址，
任一通过（直链媒体文件 / 可解析的 m3u8 / 可解密的 AES-128 分片）即放行。
"""
from __future__ import annotations

import re
import time
from urllib.parse import urljoin

from collector.fetcher import read as http_read
from collector import parser as protocol_parser
from collector.play_sources import parse as parse_play_sources, first_url

# 单个媒体样本读取上限 256KB（Range 请求只取头部）
_SAMPLE_LIMIT = 256 * 1024
_URI_ATTR = re.compile(r'URI="([^"]+)"')
_IV_ATTR = re.compile(r"\bIV=0x([\da-f]+)", re.IGNORECASE)


class PlaybackError(Exception):
    """播放验证失败。"""


def _media(data: bytes) -> bool:
    """识别 MP4、WebM/Matroska 与 TS 文件头。"""
    if len(data) > 12 and data[4:8] in (b"ftyp", b"styp", b"moof"):
        return True
    if len(data) > 4 and data[:4] == b"\x1a\x45\xdf\xa3":
        return True
    if len(data) > 376 and data[0] == 0x47 and data[188] == 0x47 and data[376] == 0x47:
        return True
    return False


def _attribute(line: str, pattern: re.Pattern) -> str | None:
    match = pattern.search(line)
    return match.group(1) if match else None


def _probe(url: str, task, deadline: float, depth: int) -> None:
    """递归识别 HLS 与视频文件头。"""
    if depth > 4:
        raise PlaybackError("HLS 清单嵌套过深")
    data = http_read(url, _SAMPLE_LIMIT, deadline, task, range_request=True)
    content = data.decode("utf-8", errors="replace").lstrip()
    if not content.startswith("#EXTM3U"):
        if not _media(data):
            raise PlaybackError("响应不是可识别的视频内容")
        return

    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

    key_line: str | None = None
    init_uri: str | None = None
    sequence = 0
    for raw in content.splitlines():
        line = raw.strip()
        if line.startswith("#EXT-X-MEDIA-SEQUENCE:"):
            try:
                sequence = int(line.split(":", 1)[1])
            except ValueError:
                sequence = 0
        if line.startswith("#EXT-X-KEY:"):
            key_line = line
        if line.startswith("#EXT-X-MAP:"):
            init_uri = _attribute(line, _URI_ATTR)
        if not line or line.startswith("#"):
            continue
        if init_uri is not None:
            _probe(urljoin(url, init_uri), task, deadline, depth + 1)
        child = urljoin(url, line)
        if key_line is not None and "METHOD=NONE" not in key_line:
            if "METHOD=AES-128" not in key_line:
                raise PlaybackError("不支持该加密方式")
            address = _attribute(key_line, _URI_ATTR)
            if address is None:
                raise PlaybackError("缺少密钥地址")
            secret = http_read(urljoin(url, address), _SAMPLE_LIMIT, deadline, task, range_request=True)
            if len(secret) != 16:
                raise PlaybackError("HLS 密钥无效")
            hex_iv = _attribute(key_line, _IV_ATTR) or format(sequence, "x")
            if len(hex_iv) > 32:
                raise PlaybackError("HLS IV 无效")
            iv = bytes.fromhex("0" * (32 - len(hex_iv)) + hex_iv)
            segment = http_read(child, _SAMPLE_LIMIT, deadline, task, range_request=True)
            aligned = segment[: len(segment) - len(segment) % 16]
            cipher = Cipher(algorithms.AES(secret), modes.CBC(iv))
            decoded = cipher.decryptor().update(aligned) + cipher.decryptor().finalize()
            if not _media(decoded):
                raise PlaybackError("加密分片不是可识别的视频")
        else:
            _probe(child, task, deadline, depth + 1)
        return
    raise PlaybackError("HLS 清单没有媒体地址")


def validate(url: str, api_type: str | None, task) -> None:
    """抽样验证详情接口的播放地址，全部失败则中止采集。"""
    deadline = time.monotonic() + 90
    seen: set[str] = set()
    reason = "没有播放地址"
    base = protocol_parser.remove(protocol_parser.remove(url, "pg"), "h")

    for page in range(1, 4):
        if len(seen) >= 12:
            break
        task.check()
        if time.monotonic() > deadline:
            break
        result = protocol_parser.fetch(base, api_type, page, task, deadline)
        if not result.videos:
            break
        for video in result.videos:
            sources = video.get("playSources") or []
            if not sources:
                sources = parse_play_sources(video.get("vod_play_from"), video.get("vod_play_url"))
            for source in sources:
                address = first_url(source)
                if not address or address in seen or len(seen) >= 12:
                    continue
                seen.add(address)
                try:
                    _probe(address, task, min(time.monotonic() + 12, deadline), 0)
                    return
                except Exception as exc:  # noqa: BLE001 —— 单地址失败继续抽样
                    task.check()
                    reason = str(exc)
    raise PlaybackError(f"播放验证未通过，已跳过采集（抽样 {len(seen)} 个地址：{reason}）")
