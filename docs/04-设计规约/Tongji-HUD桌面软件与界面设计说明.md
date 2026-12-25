# Tongji HUD 桌面软件与界面设计说明

本说明记录同济大学校园信息问答与驾驶舱系统向桌面端软件形态演进的界面映射、模块衔接、原生与跨平台构建方案及同源安全边界。设计在 [概要设计规约](概要设计规约-v0.1-草稿.md)、[详细设计规约](详细设计规约-v0.1-草稿.md)、[ADR 提案](ADR-v0.1-草稿.md)、[API 契约](API契约-v0.1-草稿.md) 与 [zhenluo 分支集成说明](zhenluo分支开发记录与tongji-cli集成说明.md) 之上扩展，参照 `jazzenchen/agent-hud-open` 的三界面交互范式落地同济校园桌面客户端。

## 1. 三界面交互范式与同济校园映射

桌面软件保留深色默认令牌 `#282828`、`#1f1f1f`、`#191919` 与浅色外观切换，把 `Agent HUD` 的三类核心界面映射为同济日常教务、作业、生活服务与可信 RAG 治理入口。

| 桌面界面 | 前端路由与组件 | 对应的 Agent HUD 形态 | 同济校园数据与交互职责 |
| --- | --- | --- | --- |
| 刘海与侧边悬浮 HUD | `/hud`、`HudOverlayView.vue`、`HudNotchIsland.vue`、`HudVitalRing.vue` | 顶部刘海岛 `OverlayPanel` 与屏幕侧边圆环停靠条 | 常驻菜单栏与屏幕边缘，不抢占当前窗口焦点。展示教务课表、Canvas 作业、图书馆空间、校园卡余额与班车公告五项生命环，悬停或点击展开 470 像素面板，呈现同济统一身份认证四站点状态、`BR-09` 改址待核实拦截卡与单行快捷提问栏 |
| 三栏本机工作台 | `/workbench`、`HudWorkbenchView.vue`、`HudLeftRailAndTree.vue`、`HudActionStreamCard.vue`、`HudBranchTimeline.vue` | 三栏本地工作台主窗体 | 最左 52 像素窄轨收纳新建会话按钮与五个实时生命环；左侧 256 像素域目录树汇总教务、Canvas、校内公告 RAG、校园生活与历史会话；中央主舞台支持 SSE 流式问答、带 `#3ddc84` 确认操作卡的动作流，并可切换嵌入课表矩阵、选课探索、校园生活与活动订阅视图；右侧 316 像素检视栏展示多轨分支时间线、原文引用、实时脉搏与治理摘要 |
| 学期统计与学业节奏 | `/stats`、`HudStatsView.vue`、`HudSemesterHeatmap.vue`、`HudSourceDonutAndBars.vue` | 统计分析与活动热力图窗体 | 顶部五张带迷你折线图的 KPI 卡片，中部为 18 周乘 7 天共 126 格的祖母绿学期热力图及活跃日统计，底部左侧切换每日校务堆叠柱状图与 50 题三路检索对比，右侧以环形图展示各校园数据源占比 |

## 2. 与后端 DES-01 至 DES-13 模块的衔接关系

桌面三界面完全复用模块化单体后端的现有业务规则与安全隔离，不绕过任何鉴权或审核闸口。

| 后端设计模块 | 关键路由与实现 | 桌面端消费方式与安全约束 |
| --- | --- | --- |
| `DES-01` 同济统一认证与鉴权 | `/api/v1/auth/tongji/status`、`/api/v1/auth/tongji/login`、`GuardG0` | 桌面端通过官方浏览器窗口完成 `iam.tongji.edu.cn` 登录，密码与二次验证不经过本项目表单，认证后签发 `HttpOnly` 与 `SameSite=Lax` 会话 Cookie |
| `DES-02` 与 `DES-03` 采集、审核与 `BR-09` 混合检索 | `/api/v1/admin/sources`、`/api/v1/admin/imports`、`/api/v1/admin/reviews/pending`、`read_service.py` | 待审改址字段在 HUD 悬浮卡、工作台动作卡与公开门户均保持隐藏，严禁泄漏旧地点或未审新地点 |
| `DES-04` 公开门户 | `/api/v1/public/entries`、`/api/v1/public/calendar` | 未登录状态下也可驱动教学周胶囊、公开公告列表与 `BR-09` 待核实提示 |
| `DES-05` 与 `DES-06` 问答编排与反馈 | `/api/v1/conversations`、`/api/v1/conversations/{id}/turns`、多轮规划器与反馈纠错 | 最多回溯 5 轮已完成用户问题与实体标题，绝不将历史回答正文作为检索证据；每轮提问前执行 [privacy.py](../../backend/app/core/privacy.py) 脱敏，拦截 18 位身份证号、11 位手机号与学工号 |
| `DES-07` 活动订阅与降级导航 | `/api/v1/events`、`/api/v1/events/subscriptions/me`、`/api/v1/venues/{id}/navigation` | 工作台嵌入活动发现、归属权编辑 `BR-10` 与 `D-3` 坐标缺失文字路线降级 |
| `DES-08` 运营质量与 50 题评测 | `/api/v1/admin/metrics/quality`、`/api/v1/admin/eval/runs`、`/api/v1/admin/moderation` | 统计视图读取真实持久化 `EvalRun` 结果呈现 `keyword`、`vector` 与 `hybrid` 三路对比，无运行时回退到基准参考值 |
| `DES-11` 与 `DES-12` 模型与 `tongji-cli` 适配 | `llm_client.py`、`/api/v1/campus-services/*`、`runner.py` | 仅放行只读白名单命令，写操作与敏感参数一律拦截，浏览器命令由模块级锁串行防 `SingletonLock`，个人校园数据绝不落入共享知识库 |
| `DES-13` HUD 聚合接口 | `GET /api/v1/hud/snapshot`、`GET /api/v1/hud/statistics` | 未认证访问恒返回 `200` 而非 `401`，个人生命环置为 `idle` 且不伪造个人数据；快照仅读取缓存站点状态与快速无浏览器查询，避免阻塞首屏 |

## 3. 双形态桌面宿主架构与构建方式

系统同时提供面向 macOS 的原生零依赖封装和面向多平台的 Tauri v2 桌面壳，两者共享同一套 Vue 前端产物与本机 FastAPI 伴生引擎。

### 3.1 macOS 原生应用 TongjiHUD.app

原生实现位于 `desktop/macos/Sources/main.swift` 与 `desktop/macos/Info.plist`，直接调用系统 `/usr/bin/swiftc` 链接 AppKit、WebKit 与 Foundation 编译，无外部 Swift 包依赖。

1. **非激活悬浮层 `TongjiOverlayPanel`。** 继承 `NSPanel`，采用 `.borderless` 与 `.nonactivatingPanel` 样式，窗口层级置于状态栏之上，支持全空间常驻与透明背景。仅在用户点击面板内快捷输入框时临时开启键盘焦点，输入结束后归还。
2. **几何定位 `NotchGeometry` 与 JS 桥。** 自动读取主屏安全区与菜单栏高度，在顶部刘海 `notch`、左侧停靠 `edge-left` 与右侧停靠 `edge-right` 三形态间平滑调整尺寸。`WKWebView` 注册 `tongjiHud` 消息通道，响应前端发来的 `resize`、`setKeyboardFocus`、`openRoute`、`openExternal` 与 `openTongjiAuth` 指令，并在主窗口注入 `window.__TONGJI_HUD_DESKTOP__ = true` 以便顶栏预留红绿灯安全间距。
3. **菜单栏与伴生服务管理。** `NSStatusBar` 提供工作台、统计窗体、显隐悬浮 HUD、形态切换与同济统一认证快捷菜单。`LocalEngineManager` 监听默认本机端口 `8765`，探测 `/api/v1/health` 未就绪时自动初始化数据库并拉起 `uvicorn`，退出应用时清理子进程。可执行文件内置 `--verify-build` 无头自检模式，供自动化测试验证构建完整性。

本地构建与启动命令如下：

```sh
bash scripts/build_macos_app.sh
bash scripts/run_tongji_hud_app.sh
```

### 3.2 跨平台 Tauri v2 桌面壳

跨平台宿主位于 `desktop/tauri/`，包含 `tauri.conf.json`、`Cargo.toml`、`capabilities/default.json` 与 `src/main.rs`，面向 macOS、Windows 与 Linux 提供统一打包配置。配置定义两个窗体，其中 `main` 为 1360 乘 860 覆盖标题栏主工作台，指向 `/workbench`；`hud` 为 470 乘 440 无边框透明置顶浮层，指向 `/hud`。Rust 宿主暴露 `toggle_hud`、`open_workbench` 与 `open_stats` 命令，配合系统托盘与本机 FastAPI 健康探测协同工作。

## 4. 同源静态托管与桌面安全门禁

桌面宿主通过单端口 `127.0.0.1:8765` 同时访问后端 API 与编译后的 Vue 前端，避免跨域 Cookie 丢失和额外启动前端开发服务器。

1. **自包含 SPA 静态托管。** [spa_static.py](../../backend/app/core/spa_static.py) 提供 `resolve_frontend_dist_dir` 与 `mount_spa_static`。当 `frontend/dist` 包含 `index.html` 时挂载 `/assets` 静态资源目录，并注册 `include_in_schema=False` 的兜底路由，确保 OpenAPI 3.1 契约不被污染。所有以 `/api` 或 `/api/` 开头的未命中请求严格抛出 `AppError` 返回标准 JSON `404`；静态文件解析先校验原始路径与规范化路径是否含 `..`、反斜杠或空字节，再通过 `is_relative_to` 阻断路径穿越与符号链接逃逸，其余前端历史路由返回 `index.html`。相关回归用例位于 [test_spa_static.py](../../backend/tests/test_spa_static.py)。
2. **桌面端静态安全与隐私审计。** [audit_pii_and_security.py](../../scripts/audit_pii_and_security.py) 在原有后端、前端与文档巡检基础上扩展覆盖 `desktop/` 目录下的 `.swift`、`.rs`、`.json`、`.sh` 与 `.md` 文件，统一检查硬编码密钥、原始个人敏感信息，以及 Swift、Rust 与 Shell 脚本中的危险 Shell 执行和命令字符串插值。完整门禁步骤与非功能基线参见 [自动化验收与非功能自检说明](../05-测试/自动化验收与非功能自检说明.md)。

## AI 使用声明

- 工具与用途：Antigravity 辅助完成自包含 SPA 静态托管模块 [spa_static.py](../../backend/app/core/spa_static.py)、安全回归测试 [test_spa_static.py](../../backend/tests/test_spa_static.py)、桌面端安全巡检扩展 [audit_pii_and_security.py](../../scripts/audit_pii_and_security.py) 及本设计说明文档编写。
- 人工审定人：待项目负责人审阅签字，并在合并前核对各桌面构建产物的本地运行表现。
