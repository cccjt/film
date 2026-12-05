# CHANGELOG

## 2026-12-05 · chore · 仓库迁移与初始化

- 需求：清空 GitHub 仓库 `cccjt/film`（原为 2021 年的旧 Vue 项目），将当前项目整体提交。
- 改动：
  - 新增本地 Git 仓库，初始提交包含后端服务（`app.py`/`routers`/`services`/`collector`）、管理端（`admin`）、前台站点（`site`/`static`）与 Android TV 客户端（`android-tv`）。
  - `.gitignore` 追加：`.trae-html-share-packages/`、`android-tv/keystore.properties`、`android-tv/local.properties`、`android-tv/dist/`、`android-tv/.gradle/`、`android-tv/build/`、`android-tv/app/build/`、`*.jks`、`*.keystore`（避免公开仓库泄漏签名密码与构建产物）。
  - 远程：推送 `main` 分支，默认分支由 `master` 切换为 `main`，删除旧 `master` 分支；远程无 Issue/Release/Tag 需清理。
