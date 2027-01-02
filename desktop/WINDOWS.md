# 同济校园 HUD · Windows x64

## 安装和启动

安装版运行 `*-setup.exe`。安装器包含 Python、后端、内置同济查询工具、Chromium 和 WebView2 离线安装程序。无需另装 Python、Chrome、Node.js 或 tongji-cli。学校登录和实时数据仍需要网络。

如果拿到的是便携版 ZIP，请先完整解压，再双击 `tongji-hud.exe`。不要只复制这个文件。请保留旁边的 `runtime`、`frontend` 和 DLL。便携版使用系统已有的 Microsoft Edge WebView2 Runtime。

首次打开会在用户目录建库。右上角关闭按钮将窗口收到托盘。点击托盘图标重新打开工作台，右键菜单可以显示或隐藏浮窗、打开设置、退出。正常退出只停止应用自己启动的本地后端。

## 在 Windows 上构建安装包

准备 Windows x64、Visual Studio C++ 生成工具和 Windows SDK、Node.js 22、uv、Rust 的 MSVC 工具链及 Tauri CLI v2。已有 Tauri CLI 时可跳过第一条。以下命令在仓库根目录执行。

```powershell
cargo install tauri-cli --version "^2" --locked
uv run --no-project --python 3.12 scripts/build_windows_app.py
```

安装包在 `desktop/tauri/target/release/bundle/nsis/`。打包器使用前端锁文件执行 `npm ci` 和构建，按 `backend/uv.lock` 安装 Windows x64 运行时依赖。独立的 Python、Chrome for Testing 和应用代码位于 `desktop/tauri/target/windows-hud/runtime/`。Tauri 使用同目录的 `bundle.json` 将运行时和前端产物放入安装包。

只需检查资源时，可在 macOS 或 Windows 上执行下列命令。这一步不编译 Windows 程序。

```sh
uv run --no-project --python 3.12 scripts/build_windows_app.py --stage-only
```

如已编译 Windows x64 宿主，可把 `tongji-hud.exe` 和对应的 `WebView2Loader.dll` 放在同一目录，执行以下命令生成 `desktop/tauri/target/windows-hud/TongjiHUD-Windows-x64.zip`。

```sh
uv run --no-project --python 3.12 scripts/build_windows_app.py --portable-host <宿主目录>
```

## 验收和排查

Windows HUD 工作流在 Windows runner 上执行 Rust 测试，构建 NSIS，静默安装到含中文和空格的临时目录，然后从安装目录调用随包 Python。它检查后端启动和 SQLite、内置 CLI、两个可见原生窗口、工作台加载和 560 × 448 浮窗展开。浏览器检查使用随包 Chromium。它不会登录真实账号。

发布前仍须手动检查 Windows 原生交互。请在 100%、125% 和 150% 缩放下试一次左右贴边、双屏拖动、鼠标移出自动折叠、点击课程定位、托盘恢复、休眠唤醒。从资源管理器把截图拖到竖条，确认浮窗展开且能收到截图。检查工作台和浮窗中的附件多选、取消选择和日程文件下载。用自己的同济账号确认登录窗口能出现，课表和作业先后到达时两个窗口都能更新。

默认服务地址为 `127.0.0.1:8765`。启动异常时查看 `%APPDATA%\cn.edu.tongji.campus-hud\engine.log`。如需与开发服务器隔离，在启动进程前设置 `TONGJI_HUD_PORT` 和绝对路径 `TONGJI_HUD_DB`。

## AI 使用声明

Codex 协助编写打包脚本、验收工作流和操作说明。Windows 实机体验及分发签名由项目负责人审定。
