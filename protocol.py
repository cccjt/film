"""接口协议与输出投影：完整保留旧官网 {code,message,data} 与 list/total/page/pageSize 结构。

公开 ID 口径（Values.publicId）：legacy_id 优先，为空回退自增主键——
旧库 20.7 万条历史影片靠它保持对外 ID 不变。
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import status as http_status
from sqlalchemy.orm import InstanceState

# 业务异常：区分 HTTP 状态码与旧协议业务码（对齐 Java ApiException 双构造）
BUSINESS_ERROR_STATUS = http_status.HTTP_200_OK  # 旧官网参数类错误：HTTP 200 + code 400


class MovieException(Exception):
    """业务异常。status=HTTP 状态码，code=响应体业务码，data=附加数据（如锁定剩余秒数）。"""

    def __init__(self, message: str, code: int = 400, status_code: int = BUSINESS_ERROR_STATUS, data: Any = None) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code
        self.data = data


def ok(data: Any = None, message: str = "success") -> dict:
    """成功响应。"""
    return {"code": 200, "message": message, "data": data}


def public_id(row: dict) -> str:
    """公开 ID：legacy_id 优先，回退主键。"""
    legacy = row.get("legacyId") or row.get("legacy_id")
    if legacy is not None and str(legacy).strip():
        return str(legacy)
    return str(row.get("id", ""))


def json_value(value: Any) -> Any:
    """递归转换：datetime -> UTC ISO 字符串（对齐旧 Values.json）。"""
    if isinstance(value, datetime):
        utc = value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
        return utc.isoformat().replace("+00:00", "Z")
    if isinstance(value, dict):
        return {str(k): json_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_value(v) for v in value]
    if isinstance(value, InstanceState):  # 防御：误传 ORM 状态对象
        return None
    return value


def to_dict(entity: Any) -> dict:
    """SQLAlchemy 实体 -> 驼峰字段字典（对齐旧 Values.toMap）。"""
    out: dict[str, Any] = {}
    for column in entity.__table__.columns:
        out[column.name] = getattr(entity, column.name)
    return to_camel(out)


def to_camel(row: dict) -> dict:
    """蛇形键 -> 驼峰键（仅输出层使用）。"""
    out: dict[str, Any] = {}
    for key, value in row.items():
        head, *rest = key.split("_")
        out[head + "".join(part.title() for part in rest)] = value
    return out


# view 输出的字段别名：输出名 -> 存储名（对齐旧 Values.view）
_VIEW_ALIAS = {
    "createdAt": "createTime",
    "updatedAt": "updateTime",
    "type_id": "typeId",
    "type_name": "typeName",
}


def view(row: dict, fields: str) -> dict:
    """白名单投影：id 固定为公开 ID，其余按 fields 列表输出，缺列跳过。"""
    out: dict[str, Any] = {"id": public_id(row)}
    for field in fields.split():
        stored = _VIEW_ALIAS.get(field, field)
        if stored in row:
            out[field] = json_value(row[stored])
    return out


def list_page(items: list[dict], total: int, page: int, page_size: int) -> dict:
    """旧官网分页结构。"""
    return {"list": items, "total": total, "page": page, "pageSize": page_size}


def resolve_page(page: int | None, page_size: int | None, current: int | None, size: int | None, fallback: int) -> tuple[int, int]:
    """同时兼容 page/pageSize 与 current/size，容量上限 200（对齐旧 BasePageParams）。"""
    number = max(1, current if current is not None else page if page is not None else 1)
    raw = size if size is not None else page_size if page_size is not None else fallback
    limit = max(1, min(200, raw))
    return number, limit


def as_text(value: Any) -> str:
    """空安全文本（对齐旧 Values.str / Row.text）。"""
    return "" if value is None else str(value)


class QueryParams:
    """列表查询参数容器：同时兼容 page/pageSize 与 current/size 两套分页参数。"""

    __slots__ = (
        "category", "typeName", "language", "keyword", "sort", "status", "siteId",
        "apiType", "page", "pageSize", "current", "size",
    )

    def __init__(
        self,
        category: str | None = None,
        type_name: str | None = None,
        language: str | None = None,
        keyword: str | None = None,
        sort: str | None = None,
        status: str | int | None = None,
        site_id: str | None = None,
        api_type: str | None = None,
        page: int | None = None,
        page_size: int | None = None,
        current: int | None = None,
        size: int | None = None,
    ) -> None:
        self.category = category
        self.typeName = type_name
        self.language = language
        self.keyword = keyword
        self.sort = sort
        self.status = status
        self.siteId = site_id
        self.apiType = api_type
        self.page = page
        self.pageSize = page_size
        self.current = current
        self.size = size


def as_number(value: Any, fallback: float = 0.0) -> float:
    """空安全数值（对齐旧 Values.number）。"""
    try:
        number = float(str(value))
        return number if number == number and abs(number) != float("inf") else fallback
    except (TypeError, ValueError):
        return fallback


def required(*values: str | None) -> None:
    """必填校验（对齐旧 Values.required）。"""
    for value in values:
        if value is None or not str(value).strip():
            raise MovieException("必填字段不能为空")


def allowed(value: Any, options: set) -> Any:
    """枚举校验（对齐旧 Values.allowed）。"""
    if value is None or value not in options:
        raise MovieException("字段取值无效")
    return value
