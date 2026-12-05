"""采集器包：MacCMS JSON/XML 解析、播放地址校验、影片入库、分类映射。

由旧 Java video 模块的 collector/ 逐件移植，行为保持一致：
- ProtocolParser -> parser.py
- PlaySources    -> play_sources.py
- PlaybackValidator -> playback.py
- VideoImporter  -> importer.py
- HttpFetcher    -> fetcher.py
- TaskContext    -> task.py
- CategoryMapping -> category_map.py
"""
from collector.task import CancelledError, TaskContext

__all__ = ["CancelledError", "TaskContext"]
