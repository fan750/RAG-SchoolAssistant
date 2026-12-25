# 同济校园 HUD 桌面客户端指南

本目录存放同济校园 HUD 桌面软件的宿主工程。项目提供两套共享同一套前端构建产物与本地 FastAPI 后端的桌面壳方案：面向 macOS 用户的零依赖原生应用 `TongjiHUD.app`，以及面向 macOS、Windows 与 Linux 的跨平台 Tauri v2 宿主。

## 1. 架构与方案对比

两套桌面宿主都只连接本机回环地址上的 FastAPI 服务，共用 `frontend/dist` 静态页面、同济统一身份认证会话以及只读 `tongji-cli` 校园适配器。

| 维度 | macOS 原生应用 `TongjiHUD.app` | 跨平台 Tauri v2 宿主 |
| --- | --- | --- |
| 源码目录 | `desktop/macos/` | `desktop/tauri/` |
| 支持平台 | macOS 14 及以上 | macOS、Windows、Linux |
| 构建依赖 | 系统自带 `swiftc` 与 `AppKit`、`WebKit` | Rust 1.77 及以上、Tauri v2 CLI、Node.js |
| 主工作台窗口 | `1360x860` 深色无标题栏 `NSWindow`，加载 `/workbench` | `main` 窗口，`1360x860`，`Overlay` 标题栏，加载 `/workbench` |
| 悬浮 HUD 窗口 | 顶栏刘海岛与左右屏边 `NSPanel`，加载 `/hud` | `hud` 窗口，`470x440`，透明无边框置顶，加载 `/hud` |
| 状态栏与托盘 | `NSStatusBar` 菜单栏图标与原生菜单 | Tauri `TrayIconBuilder` 系统托盘菜单 |
| 后端托管方式 | `LocalEngineManager` 自动探测并拉起本地 FastAPI | 探测 `127.0.0.1:8765/api/v1/health` 并向前端广播健康状态 |

## 2. 目录结构

```text
desktop/
├── README.md
├── macos/
│   ├── Info.plist
│   └── Sources/
│       └── main.swift
└── tauri/
    ├── Cargo.toml
    ├── tauri.conf.json
    ├── capabilities/
    │   └── default.json
    └── src/
        └── main.rs
```

## 3. macOS 原生应用构建与启动

在 macOS 上无需安装 Rust 工具链，直接调用仓库脚本即可编译并运行 `TongjiHUD.app`。

### 3.1 编译原生应用包

```sh
bash scripts/build_macos_app.sh
```

脚本执行以下动作：

1. 使用 `swiftc -O` 编译 `desktop/macos/Sources/main.swift` 并组装应用包，默认输出至 `desktop/macos/build/TongjiHUD.app`，可通过环境变量 `OUT_DIR` 覆盖输出目录。
2. 复制 `desktop/macos/Info.plist`，在系统支持 `sips` 与 `iconutil` 时生成应用图标。
3. 使用本机临时签名执行 `codesign --force --deep --sign -`，满足本地启动校验。
4. 自动执行 `TongjiHUD --verify-build`，在无图形界面环境下校验窗口几何计算与组件注册并返回 JSON 结果。

### 3.2 一键启动桌面软件

```sh
bash scripts/run_tongji_hud_app.sh
```

脚本会检查 `frontend/dist` 与 `TongjiHUD.app` 是否存在，缺少时自动构建，随后打开应用包并传入仓库根目录。应用启动时读取以下可选环境变量：

- `TONGJI_HUD_PORT`：本地 FastAPI 监听端口，默认为 `8765`。
- `TONGJI_HUD_REPO`：仓库根目录路径，用于在独立 `.app` 位置启动时定位 `backend/`。
- `TONGJI_HUD_DB`：本地 SQLite 数据库文件路径，默认位于用户 `Library/Application Support/TongjiHUD/campus_hud.db`。

## 4. 跨平台 Tauri v2 宿主开发与构建

跨平台工程位于 [tauri.conf.json](tauri/tauri.conf.json)、[Cargo.toml](tauri/Cargo.toml)、[default.json](tauri/capabilities/default.json) 与 [main.rs](tauri/src/main.rs)。

### 4.1 准备前端产物与本地后端

先构建前端静态资源并在本机回环地址启动 FastAPI 后端：

```sh
npm --prefix frontend run build
uv --directory backend run uvicorn app.main:app --host 127.0.0.1 --port 8765
```

### 4.2 Tauri 命令与托盘能力

[main.rs](tauri/src/main.rs) 注册了四个前端可调用命令与系统托盘菜单：

- `toggle_hud`：切换 `hud` 悬浮窗口的显示与隐藏状态。
- `open_workbench`：激活 `main` 主工作台窗口，并将路由校验到内置白名单后发送 `tongji-hud:navigate` 事件。
- `open_stats`：激活主窗口并跳转到 `/stats` 学业与校园统计视图。
- `check_backend_health`：通过 `127.0.0.1` 回环 TCP 连接探测 `/api/v1/health`，返回结构化健康状态。

在安装好 Rust 工具链与 Tauri v2 CLI 后，可以在 `desktop/tauri/` 目录执行开发或打包命令：

```sh
cargo tauri dev
cargo tauri build
```

### 4.3 离线静态校验

在不下载 Rust 依赖包的离线或 CI 环境下，可直接验证配置 JSON 与 Rust 代码格式：

```sh
python3 -m json.tool desktop/tauri/tauri.conf.json > /dev/null
python3 -m json.tool desktop/tauri/capabilities/default.json > /dev/null
rustfmt --check desktop/tauri/src/main.rs
```

## 5. 安全与隐私边界

- **仅限本机回环通信。** `tauri.conf.json` 的内容安全策略与 Rust 健康探测代码只允许访问 `127.0.0.1`，不向第三方中转服务上报本地会话或教务数据。
- **最小权限能力集。** `capabilities/default.json` 只声明窗口展示、隐藏、聚焦、拖拽、事件与托盘权限，不授予任意 Shell 执行或文件系统写入权限。
- **路由与只读约束。** Rust 宿主只允许导航到 `/workbench`、`/stats`、`/hud`、`/portal`、`/chat`、`/admin` 与 `/organizer` 七条内部路径；底层校园查询仍由 FastAPI 中的只读 `tongji-cli` 白名单执行，绝不触发预约、提交或退课等写操作。

## AI 使用声明

- 工具与用途：Antigravity 辅助生成 `desktop/tauri/` 跨平台 Tauri v2 宿主配置、Rust 入口源码与本桌面端构建指南文档，并完成 JSON、格式化与文档契约校验。
- 人工审定人：待项目负责人评审签字，并在 Windows 与 Linux 目标环境执行完整 `cargo tauri build` 安装包实测。
