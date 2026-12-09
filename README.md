# move — 电影采集与播放数据服务（Python 独立版）

由 ycwlsoft 工作区「电影」板块整体迁出改造而成的**独立 Python 项目**：
自带 MacCMS 资源站采集引擎、数据库与**迷你后台**，可单独部署在其他服务器。

![Python](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688?logo=fastapi&logoColor=white)
![MySQL](https://img.shields.io/badge/MySQL-5.7+-4479A1?logo=mysql&logoColor=white)
![Android TV](https://img.shields.io/badge/Android%20TV-Kotlin%20%2B%20Compose-3DDC84?logo=android&logoColor=white)

| 电影站首页 | 分类 + 筛选 |
| --- | --- |
| ![电影站首页](docs/screenshots/01-home.png) | ![分类与筛选](docs/screenshots/02-category-movie.png) |

| 影片播放 | 后台影片管理 |
| --- | --- |
| ![播放页](docs/screenshots/04-play.png) | ![后台影片管理](docs/screenshots/07-admin-videos.png) |

## 功能

- **采集引擎**：支持 MacCMS JSON API 与 XML API 资源站；采集前先做播放地址抽样校验
  （直链媒体 / m3u8 / AES-128 解密分片），通过才拉取；同名影片自动合并播放线路。
- **全量 + 增量采集**：手动采集一律全量（分页并发 10、失败页登记待采、下轮续采）；
  定时轮次先把未完成全量的站点（含待采页）补齐，已完成全量的站点按 `h=小时数` 增量；
  定时轮次默认 180 分钟（启动后 1 分钟补跑首轮），可由开关关闭。
- **影片管理**：列表 / 搜索 / 筛选 / 编辑 / 删除 / 发布状态 / 排序，播放源可视化。
- **分类管理**：全局分类树、按采集站筛选、可见性开关（父分类联动子分类）、
  从采集站同步分类并按名称合并。
- **采集站管理**：增改删、启停、手动采集、停止 / 全部停止、运行中状态、采集进度。
- **公开 API**：与旧官网协议完全一致（`{code,message,data}` + `list/total/page/pageSize`），
  归档的 Vue 电影页可直接对接。

## 技术栈

| 层 | 选型 |
| --- | --- |
| Web | FastAPI + uvicorn（单端口 8000，页面与 API 同源） |
| 数据库 | MySQL 5.7+（默认，原业务库）；SQLite 亦可（改 `DATABASE_URL` 即可，双方言查询自动切换） |
| ORM | SQLAlchemy 2.0 |
| HTTP 采集 | httpx |
| XML 解析 | defusedxml（禁 DTD，防 XXE） |
| 加密 | cryptography（HLS AES-128 分片校验） |
| 前端 | 无构建静态 HTML + 原生 JS（`admin/` + `static/`） |
| 客户端 | Android TV 原生 Kotlin（Compose for TV + Media3） |

## 界面预览

> 截图取自本地启动的服务（21.9 万条真实影片数据），详见「快速开始」。

### 电影站（前台）

| 搜索 | 浅色主题 |
| --- | --- |
| ![搜索结果](docs/screenshots/03-search.png) | ![浅色主题](docs/screenshots/05-light.png) |

- 左侧分类栏（首页 / 电影 / 电视剧 / 动漫 / 综艺 / 纪录片 / 其他）+ 顶部搜索框。
- 分类页提供类型、语言、排序三维筛选；顶部实时显示影片总数与今日更新数。
- 播放页为覆盖层：左侧影片信息、中间播放器、右侧线路与选集、下方相关推荐；
  播放进度、收藏、历史只存在浏览器 `localStorage`，不上报服务端。
- 支持深色 / 浅色主题一键切换。

### 后台（管理端）

| 登录 | 采集站管理 |
| --- | --- |
| ![后台登录](docs/screenshots/06-admin-login.png) | ![采集站管理](docs/screenshots/08-admin-collectors.png) |

| 分类管理 |
| --- |
| ![分类管理](docs/screenshots/09-admin-categories.png) |

- 后台入口：`/admin/`（未登录自动跳登录页，**只需密码，无用户名**）。
- 影片管理支持搜索、分类/采集站/状态筛选、编辑、发布、排序、删除与播放源查看。
- 分类管理为全局分类树：按采集站筛选、父分类联动子分类、右键分类可合并到另一个分类。
- 采集站管理展示每个站点的采集状态（空闲/采集中/失败）、进度与累计条数，可手动采集 / 停止。

## 快速开始

```bash
# 1) 安装依赖（uv；也可用 pip install -r <(uv export)）
uv sync
# 或已有虚拟环境：uv pip install -e .

# 2) 配置
#    创建 .env 并填入必要配置（见下方配置表）
#    ⚠️ 必须自行设置 ADMIN_PASSWORD、USER_PASSWORD 和 APP_ACCESS_KEY；代码不再提供可登录默认值

# 3) 启动
.venv/Scripts/python.exe app.py          # Windows
# .venv/bin/python app.py                # Linux
# 或：uv run app.py

# 4) 打开页面
#    电影站：http://127.0.0.1:8000/site/   （需登录，或开启 AUTH_DISABLED 免登录）
#    迷你后台：http://127.0.0.1:8000/admin/ （自动跳转登录页）
```

生产部署示例：

```bash
DATABASE_URL=sqlite:////data/movie.db ADMIN_PASSWORD=你的管理员密码 \
USER_PASSWORD=你的用户密码 APP_ACCESS_KEY=你的App只读密钥 \
COLLECTOR_ENABLED=true COLLECTOR_INTERVAL_MINUTES=180 \
.venv/Scripts/python.exe app.py
```

## 配置（.env）

| 项 | 默认 | 说明 |
| --- | --- | --- |
| `DATABASE_URL` | `sqlite:///./data/movie.db` | SQLite 文件路径；也支持 MySQL（`mysql+pymysql://...`） |
| `HOST` / `PORT` | `0.0.0.0` / `8000` | 监听地址与端口 |
| `ADMIN_PASSWORD` | 无（必须配置） | 管理员密码（**只需密码，无用户名**）；为空时回退 `ACCOUNTS` 第一个账号的密码，未配置则管理员不可用 |
| `USER_PASSWORD` | 无（必须配置） | 普通用户密码（只进电影站）；未配置则用户角色不可用 |
| `SESSION_DAYS` | `7` | 登录会话有效期（天） |
| `COLLECTOR_ENABLED` | `true` | 自动采集总开关；关闭后定时轮次不注册，手动采集仍可用 |
| `COLLECTOR_INTERVAL_MINUTES` | `180` | 自动采集间隔（分钟）；服务启动 1 分钟后补跑首轮，之后按间隔循环 |
| `CATEGORY_MAP` | `./data/category-map.json` | 分类映射文件；采集到新分类会按「其他」登记并写回 |
| `APP_ACCESS_KEY` | 空 | 安卓 TV 端只读密钥；App 用请求头 `X-App-Key` 拉数据，为空时关闭该放行方式 |
| `AUTH_DISABLED` | `false` | 免登录预览开关：`true` 时根路径直接进电影站、公开读接口对游客放行；**后台页面与写接口仍需登录**。仅建议本地截图/演示时开启，线上保持 `false` |

## 安卓 TV 端

`android-tv/` 是独立的原生 Kotlin 工程（Compose for TV + Media3 ExoPlayer），只做浏览与播放，
不做管理、不需要登录：

- 默认服务地址为占位符 `https://YOUR_DOMAIN/api`，本地构建请在 `android-tv/local.properties` 配置 `API_BASE_URL`；也可在 App 设置页修改；服务端由 nginx 把 `/api/` 反代到 8000。
- 请求统一带 `X-App-Key`（值等于后端 `.env` 的 `APP_ACCESS_KEY`），网页密码门不受影响。
- 功能：分类/列表/搜索/详情/选集、本地播放历史与续播、自动下一集、收藏、线路切换。
- 播放只保留 m3u8/mp4/webm 直链线路，分享页地址（非直链）不展示，避免播放器报错。
- 支持 Android TV 桌面（`LEANBACK_LAUNCHER`）与普通安卓盒子桌面（`LAUNCHER`），最低 Android 6.0。

```bash
cd android-tv
./gradlew assembleRelease        # 产物：app/build/outputs/apk/release/app-release.apk
adb install -r app/build/outputs/apk/release/app-release.apk
```

签名配置在 `android-tv/keystore.properties`（keystore 与密码都在项目内，换机升级需保持一致）。
安卓端地址与 `APP_ACCESS_KEY` 不再写入源码：在 `android-tv/local.properties` 配置 `API_BASE_URL` 与 `APP_ACCESS_KEY`（该文件已 gitignore），改动后重新打包。

## 登录与 IP 锁定

### 免登录预览（AUTH_DISABLED）

本地需要截图、演示或做前端调试时，在 `.env` 加一行即可让**前台电影站**免登录：

```bash
AUTH_DISABLED=true
```

效果：

- `/` 直接重定向到 `/site/`，不再跳登录页；
- `GET /api/videos`、`/api/videos/{id}`、`/api/video-stats`、`/api/video-categories/front`、`/api/config`
  对游客放行（`/api/config` 返回 `authDisabled: true`，前端据此隐藏「退出登录」按钮）；
- 后台 `/admin/*` 与所有写接口（增删改、采集）**仍然要求密码登录**，不受影响；
- 安卓 TV 的 `X-App-Key` 逻辑不变。

恢复登录只需把该行改成 `false` 或删除后重启服务；生产 `.env` 不要开启。

### 密码与锁定

后台登录只需密码（无用户名）。防爆破按 IP 逐级升级锁定：

| 连续输错次数 | 锁定时长 |
| --- | --- |
| 第 1 轮错 3 次 | 1 分钟 |
| 第 2 轮错 3 次 | 30 分钟 |
| 第 3 轮起错 3 次 | 24 小时 |

- 锁定期内直接拒绝（HTTP 429，返回剩余秒数，登录页显示倒计时），不做密码校验；
- 每轮密码错误时会提示「还可尝试 N 次」；登录成功即清零该 IP 的失败计数与锁定级别；
- 识别客户端 IP：优先 `X-Forwarded-For` 首段，其次 `X-Real-IP`，最后直连地址
  （反向代理部署靠这两个头；服务直接裸露公网时可伪造这两个头，那种场景应改为只取直连地址）。

## 目录结构

```
move/
├── app.py                  # FastAPI 入口（路由 / 异常 / 静态页 / lifespan）
├── config.py               # 环境配置（含极简 .env 加载）
├── database.py             # 引擎 / 会话 / 建表补列 / WAL
├── models.py               # video_item / video_category / video_collector_site / admin_session
├── protocol.py             # {code,message,data} 协议、公开 ID、白名单投影、分页
├── schemas.py              # 后台接口请求体
├── security.py             # ACCOUNTS 登录、服务端会话、鉴权依赖
├── collector/              # 采集引擎（parser/play_sources/playback/fetcher/importer/category_map/task）
├── services/               # video / category / collector 三个业务服务
├── routers/                # public（公开 API）+ admin_auth/videos/categories/collectors
├── admin/                  # 迷你后台页面（login/index/videos/categories/collectors.html）
├── site/                   # 电影站页面（index.html）
├── static/                 # app.js / movie.js / site.js 与样式、播放器
├── android-tv/             # 安卓 TV 原生 App（Kotlin + Compose for TV + ExoPlayer）
├── docs/screenshots/       # README 用的界面截图
├── data/                   # movie.db 与 category-map.json（运行时生成/扩展）
```

## API 一览

公开（登录会话、TV 端 `X-App-Key`、或开启 `AUTH_DISABLED` 的游客任一满足即可）：

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/video-stats` / `?category=` | 统计（总量/今日更新，按上海自然日） |
| GET | `/api/videos` | 影片列表（category/typeName/language/keyword/sort/分页） |
| GET | `/api/videos/{id}` | 影片详情（草稿不暴露；id 支持 legacyId 或主键） |
| GET | `/api/video-categories/front` | 公开分类树 |
| GET | `/api/config` | 运行配置（采集开关/间隔） |

后台（cookie 或 `Authorization: Bearer <token>`）：

| 方法 | 路径 |
| --- | --- |
| POST | `/api/admin/auth/login`（只需密码）/ `logout`，GET `/api/admin/auth/me` |
| GET/POST | `/api/admin/videos`，GET/PUT/DELETE `/api/admin/videos/{id}` |
| PUT | `/api/admin/videos/{id}/status`、`/api/admin/videos/{id}/sort`、GET `/api/admin/videos/count` |
| GET | `/api/admin/categories?siteId=`，PUT `/{id}/visible`，POST `/sync` |
| GET/POST | `/api/admin/collector-sites`，PUT/DELETE `/{id}` |
| PUT | `/api/admin/collector-sites/{id}/status` |
| POST | `/api/admin/collector-sites/{id}/collect`、`/{id}/stop`、`/stop-all`，GET `/running` |

## 数据存放与迁移

**当前数据在原 MySQL 库**（地址与库名见服务端 `.env` 的 `DATABASE_URL`，
包含 `video_item` / `video_category` / `video_collector_site` 三表，219,129 部影片）。

- 2026-10-18：电影数据曾迁入过一次 SQLite；因单库 784MB 过大不适合部署，
  已按需求方决定**原路还原回 MySQL**（保留自增主键、legacy_id、JSON 列、
  UTC 时间列，行数校验一致），本地 SQLite 已删除。
- 切换数据库只改 `DATABASE_URL`：MySQL 与 SQLite 的表结构、列名一致，
  代码里的 JSON 查询按方言自动切换（MySQL `JSON_CONTAINS` / SQLite `json_each`）。
- 表由启动时 `create_all` 自动创建；`admin_session`（后台会话）、`login_attempt`（登录锁定）
  为 Python 版新增表，首次启动自动建。

## 采集机制要点

1. **播放校验先行**：抽样前三页最多 12 个播放地址，任一可播即放行；m3u8 会解析子清单，
   AES-128 会取密钥解密首个分片验证（深度 ≤ 4）。
2. **全量 / 增量**：手动采集始终全量；定时轮次对 `is_initial_collected=0` 或有待采页的站点全量补齐，
   其余站点按距上次更新的小时数（至少 2 小时）拉 `h=` 参数做增量。
3. **断点续采**：全量采集把未完成页写入 `pending_pages`，下轮页数不变时自动续采。
4. **任务所有权**：停止后迟到的线程不能再写进度（epoch + tasks 归属校验）。
5. **统计缓存**：进程内 5 分钟 TTL，影片写入即失效。

## 注意事项

- **改密码**：`.env` 的 `ACCOUNTS` 是明文存储，上线前务必修改；不要提交 `.env`（已在 .gitignore）。
- **备份**：SQLite 单文件，定期拷贝 `data/movie.db` 即可（WAL 模式下连带 `-wal`/`-shm`）。
- **表名前缀**：与旧库一致（`video_*`）。
- **已知差异**：Redis 统计缓存改进程内缓存；
  会话表 `admin_session`、登录锁定表 `login_attempt` 为新增表；采集线程池参数为协调 1 + 工人 10。
