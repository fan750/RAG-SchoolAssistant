# 同济校园 HUD 桌面客户端

macOS 使用 Swift 原生应用。Windows x64 使用 Tauri v2 宿主，安装和分发见 [Windows 指南](WINDOWS.md)。两端从本机 FastAPI 加载同一份 Vue 前端，校务查询由后端调用内置的同济查询工具。

| 操作 | 桌面行为 |
| --- | --- |
| 看下一节课 | 常驻竖条停靠屏幕左侧或右侧，显示课程和时间 |
| 临时展开 | 悬停后显示课表和 Canvas 待办，鼠标离开后自动收起 |
| 拖动浮窗 | 按住竖条顶部的拖柄移动，松手后贴向屏幕边缘 |
| 进入工作台 | 从速览点击课程或作业，主窗口定位到对应项目 |
| 隐藏、恢复和退出 | 使用菜单栏或系统托盘 |

主窗口默认大小为 1360 × 860，最小为 960 × 640。浮窗在 560 × 448 的透明区域内展示 40 × 196 的竖条或 516 × 372 的面板。窗口尺寸采用逻辑像素，原生层负责鼠标穿透和屏幕贴边。

## 从源码运行

在仓库根目录准备依赖和网页资源。

```sh
uv --directory backend sync
npm --prefix frontend ci
npm --prefix frontend run build
```

### macOS

macOS 14 或更新版本需要 Swift 编译器和系统 AppKit、WebKit。运行下列命令构建或启动应用。

```sh
bash scripts/run_tongji_hud_app.sh --rebuild
```

若只需构建和无图形界面自检，运行 `bash scripts/build_macos_app.sh`。脚本生成并本地签名 `desktop/macos/build/TongjiHUD.app`，用 `--verify-build` 检查窗口几何和组件注册。可用 `OUT_DIR` 调整输出位置。独立复制应用时，用 `TONGJI_HUD_REPO` 指向包含后端和已构建前端的仓库。

在装有 uv 管理的 Python 3.12 的 Mac 上，先构建前端，再运行 `BUNDLE_ENGINE=1 bash scripts/build_macos_app.sh` 可把当前架构的 Python、锁定的运行时依赖、查询工具、前端和后端放入应用。这个版本优先从包内启动，不需要在用户的 Documents 目录里查找源代码。学校登录仍使用本机 Chrome 或已安装的 Playwright Chromium。仅编译 Swift 的开发版本优先使用仓库虚拟环境，缺失时才通过 uv 启动。

### Tauri

使用 Rust 稳定版，当前锁定的 Tauri 依赖最低要求 Rust 1.90。运行源码需要系统 WebView 和 Tauri 对应平台的开发依赖，Windows 上使用 MSVC 工具链和 WebView2。

```sh
cd desktop/tauri
cargo check --locked
cargo test --locked
cargo run --locked
```

开发构建默认从仓库读取 `backend/.venv` 和 `frontend/dist`。更新前端后需重新执行网页构建命令。Windows 安装包使用 [专用脚本](../scripts/build_windows_app.py) 将 Python、应用、浏览器和前端一起打包。单独运行 `cargo build --release` 只生成宿主，不含校务引擎。Linux 的分发和原生交互尚需独立验证。

## 服务与窗口

- `TONGJI_HUD_PORT` 可覆盖默认端口 8765，`TONGJI_HUD_DB` 可指定 SQLite 文件的绝对路径。不同版本需要并行运行时应分别设置端口和数据库。
- [Tauri 服务管理](tauri/src/engine.rs) 先检查 `/api/v1/health`。如果服务已就绪，宿主直接复用。否则宿主在用户数据目录建库并执行迁移、初始化角色、启动 Uvicorn。退出时仅终止本实例启动的服务。日志为应用数据目录中的 `engine.log`。
- [窗口与托盘](tauri/src/main.rs) 由同一地址加载 `/workbench` 和 `/hud`，共享应用登录与相对 API 路径。Windows 上关闭主窗口会保留托盘和浮窗，托盘菜单提供退出入口。
- [窗口权限](tauri/capabilities/default.json) 只为两个本地视图授权 `hud_message`。应用内路由通过 `tongji-hud:navigate` 传递，并保留课程和作业参数。外部 HTTP 和 HTTPS 链接交给系统浏览器。
- [浮窗交互](tauri/src/overlay.rs) 在显示器工作区内定位浮窗，按缩放比例计算命中范围。拖柄不触发悬停展开。模式、可见性和悬浮状态由宿主回传到前端。

## AI 使用声明

Antigravity 参与初始桌面工程。Codex 协助更新 Tauri 服务启动、窗口交互、测试和使用说明。平台安装、统一认证和多屏操作由项目负责人实机审定。
