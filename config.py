"""运行配置：全部来自环境变量，默认值面向本地/单机部署。

与旧 Java 版的对应关系：
- home.collector.enabled        -> COLLECTOR_ENABLED
- home.collector.interval-minutes -> COLLECTOR_INTERVAL_MINUTES
- home.collector.category-map   -> CATEGORY_MAP
"""
from __future__ import annotations

import os
from pathlib import Path

# 项目根目录（config.py 所在目录）
BASE_DIR = Path(__file__).resolve().parent


def _load_dotenv() -> None:
    """极简 .env 加载：不引入 python-dotenv，只支持 KEY=VALUE 与 # 注释。"""
    env_file = BASE_DIR / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip().strip('"').strip("'")
        # 已存在的环境变量优先，方便 docker -e 覆盖
        os.environ.setdefault(key, value)


_load_dotenv()


def _bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, "").strip())
    except (ValueError, AttributeError):
        return default


class Settings:
    """进程级单例配置，避免各处散读环境变量。"""

    def __init__(self) -> None:
        self.database_url: str = os.environ.get("DATABASE_URL", "sqlite:///./data/movie.db")
        self.host: str = os.environ.get("HOST", "0.0.0.0")
        self.port: int = _int("PORT", 8000)

        # 账号（旧格式，兼容保留）：admin:EXAMPLE_PASSWORD;ops:EXAMPLE_PASSWORD2 —— 明文存储
        # 新版登录只认密码（无用户名），密码归属哪个角色决定权限：
        #   ADMIN_PASSWORD -> 管理员（进电影站，顶部多一个「后台管理」入口）
        #   USER_PASSWORD  -> 普通用户（只进电影站）
        self.accounts_raw: str = os.environ.get("ACCOUNTS", "admin:REMOVED_PASSWORD")
        self.admin_password: str = os.environ.get("ADMIN_PASSWORD", "").strip() or self._fallback_password()
        self.user_password: str = os.environ.get("USER_PASSWORD", "").strip() or "REMOVED_PASSWORD"
        self.session_days: int = _int("SESSION_DAYS", 7)

        # 安卓 TV 端只读密钥：App 携带 X-App-Key 拉列表/详情，无需登录。
        # 为空时该放行方式关闭，数据接口仍只认登录会话。
        self.app_access_key: str = os.environ.get("APP_ACCESS_KEY", "").strip()

        # 免登录预览开关（默认关闭，仅用于本地截图/演示）：
        # 开启后根路径直接进电影站，公开读接口（列表/详情/分类/统计/配置）无需登录放行；
        # 后台页面与写接口仍需密码登录，安卓 TV 的 X-App-Key 逻辑不变。
        self.auth_disabled: bool = _bool("AUTH_DISABLED", False)

        # 采集器
        self.collector_enabled: bool = _bool("COLLECTOR_ENABLED", True)
        self.collector_interval_minutes: int = max(1, _int("COLLECTOR_INTERVAL_MINUTES", 180))
        self.category_map: str = os.environ.get("CATEGORY_MAP", "./data/category-map.json")

        # 目录
        self.data_dir: Path = BASE_DIR / "data"
        self.admin_dir: Path = BASE_DIR / "admin"
        self.site_dir: Path = BASE_DIR / "site"
        self.static_dir: Path = BASE_DIR / "static"

    def accounts(self) -> dict[str, str]:
        """解析 ACCOUNTS 为 {小写用户名: 密码}；缺 ':' 的条目跳过。"""
        result: dict[str, str] = {}
        for item in self.accounts_raw.split(";"):
            item = item.strip()
            if not item or ":" not in item:
                continue
            user, _, password = item.partition(":")
            user = user.strip().lower()
            if user:
                result[user] = password
        return result

    def _fallback_password(self) -> str:
        """ADMIN_PASSWORD 未配置时，回退 ACCOUNTS 第一个账号的密码（兼容旧配置）。"""
        accounts = self.accounts()
        if accounts:
            return next(iter(accounts.values()))
        return "REMOVED_PASSWORD"


settings = Settings()
