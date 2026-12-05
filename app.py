"""FastAPI 应用入口：单端口同时服务电影站、迷你后台页面与 JSON API。

- 数据接口 /api/videos、/api/videos/{id}、/api/video-stats、/api/video-categories/front（需登录）
- 登录接口 /api/admin/auth/*（密码决定角色）；后台接口 /api/admin/*
- 页面 /site/*（电影站）、/admin/*（后台）、/static/*（样式与脚本）
- 根路径按登录态分流：已登录进电影站，未登录进登录页
- 响应协议 {code, message, data}；分页 list/total/page/pageSize（与旧官网一致）
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session
from starlette.exceptions import HTTPException as StarletteHTTPException

from config import settings
from database import get_db, init_db
from protocol import MovieException
from routers import admin_auth, admin_categories, admin_collectors, admin_videos, public
from security import extract_token, resolve_role
from services.collector_service import collector_service

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
log = logging.getLogger("move.app")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """启动：建表 + 启动定时采集；停机：收尾采集任务。"""
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    init_db()
    collector_service.start_scheduler()
    log.info("电影服务已启动：http://%s:%d（后台 /admin/）", settings.host, settings.port)
    try:
        yield
    finally:
        collector_service.shutdown()
        log.info("电影服务已停机")


app = FastAPI(title="move-movie", version="1.0.0", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

# 文本资源压缩：播放器脚本、样式和页面体积都不小，gzip 后首屏明显更快
app.add_middleware(GZipMiddleware, minimum_size=1024)


@app.middleware("http")
async def static_cache_headers(request: Request, call_next):
    """静态资源允许 1 小时缓存；页面 HTML 每次回源校验，避免改版后还看到旧页面。"""
    response = await call_next(request)
    path = request.url.path
    if path.startswith("/static/"):
        response.headers["Cache-Control"] = "public, max-age=3600"
    elif path.startswith("/site/") or path.startswith("/admin/"):
        response.headers["Cache-Control"] = "no-cache"
    return response

# 接口路由
app.include_router(public.router)
app.include_router(admin_auth.router)
app.include_router(admin_videos.router)
app.include_router(admin_categories.router)
app.include_router(admin_collectors.router)

# 静态资源、电影站、后台页面
app.mount("/static", StaticFiles(directory=str(settings.static_dir)), name="static")
app.mount("/site", StaticFiles(directory=str(settings.site_dir), html=True), name="site")
app.mount("/admin", StaticFiles(directory=str(settings.admin_dir), html=True), name="admin")


@app.get("/", include_in_schema=False)
def index(request: Request, db: Session = Depends(get_db)):
    """根路径按登录态分流：已登录进电影站，未登录进登录页。

    AUTH_DISABLED=true（本地截图/演示）时游客直接进电影站，后台仍需登录。
    跳转目标一律用相对地址，反代到子路径（如 /move/）时自然生效。
    """
    role = resolve_role(db, extract_token(request))
    if role or settings.auth_disabled:
        return RedirectResponse("site/")
    return RedirectResponse("admin/login.html")


# ===== 异常处理：统一 {code, message, data} =====

@app.exception_handler(MovieException)
def movie_exception_handler(_request: Request, exc: MovieException):
    """业务异常：HTTP 状态码与业务码分离（对齐旧 ApiExceptionHandler）。"""
    return JSONResponse(
        status_code=exc.status_code,
        content={"code": exc.code, "message": exc.message, "data": exc.data},
    )


@app.exception_handler(StarletteHTTPException)
def http_exception_handler(_request: Request, exc: StarletteHTTPException):
    """框架 HTTP 异常（404/405 等）转 JSON。"""
    messages = {404: "请求资源不存在", 405: "请求方法不支持", 415: "请求内容类型不支持"}
    return JSONResponse(
        status_code=exc.status_code,
        content={"code": exc.status_code, "message": messages.get(exc.status_code, "请求无效"), "data": None},
    )


@app.exception_handler(Exception)
def unhandled_exception_handler(_request: Request, exc: Exception):
    """未识别异常：记录日志并返回 500，不泄露细节。"""
    log.exception("接口执行失败")
    return JSONResponse(status_code=500, content={"code": 500, "message": "服务器内部错误", "data": None})


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host=settings.host, port=settings.port)
