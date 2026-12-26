# Tongji HUD 桌面软件与界面设计说明

本说明记录同济大学校园信息问答与驾驶舱系统向桌面端软件形态演进的界面映射、模块衔接、原生与跨平台构建方案及同源安全边界。设计在 [概要设计规约](概要设计规约-v0.1-草稿.md)、[详细设计规约](详细设计规约-v0.1-草稿.md)、[ADR 提案](ADR-v0.1-草稿.md)、[API 契约](API契约-v0.1-草稿.md) 与 [zhenluo 分支集成说明](zhenluo分支开发记录与tongji-cli集成说明.md) 之上扩展，参照 `jazzenchen/agent-hud-open` 的三界面交互范式落地同济校园桌面客户端。

## 1. 学生端的三种窗口

| 界面 | 任务 | 交互 |
| --- | --- | --- |
| 状态一，贴边竖条 | 看正在上或下一节的课和时间 | 无课时提示临近截止的作业。未登录、同步中、查询失败和无课分别显示 |
| 状态二，悬停速览 | 查看本周课表、待交作业、YourTJ 热门和余额 | 不滚动。指针移出自动收起，停在拖柄上可拖动。点具体条目，传课程或作业标识进入大窗 |
| 状态三，完整窗口 | 看教室、截止时间，在原地处理事项 | 左周表，右作业和社区。选中课程后右侧列出可匹配的未交作业。底部一行查余额、找座和核对空教室 |

首页和百宝箱将 YourTJ 常驻在找座、查教室和校车之前。社区信息可点回帖子，不充当校方结论。百宝箱还提供教务通知、考试与成绩、办事、图书馆、出行和就医入口。

主导航保留今日与课表、校园百宝箱、统计和设置。通过全局搜索进入问答与历史。作业和教务公告在原位摘取原文，点击后再读指定课程、作业的正文。未配置模型时支持本地原文查找。配置模型后，只有主动点击发送问题和节选才调用模型。该操作不写入通用问答历史，不复用共享推理缓存。

## 2. 与后端 DES-01 至 DES-13 模块的衔接关系

桌面三界面完全复用模块化单体后端的现有业务规则与安全隔离，不绕过任何鉴权或审核闸口。

| 后端设计模块 | 关键路由与实现 | 桌面端消费方式与安全约束 |
| --- | --- | --- |
| `DES-01` 同济统一认证与鉴权 | `/api/v1/auth/tongji/status`、`/api/v1/auth/tongji/login/start`、`progress`、`cancel` | 用户在学校官方窗口完成身份认证，实际打开窗口才提示用户操作。新建应用用户默认只有普通用户角色 |
| `DES-02` 与 `DES-03` 采集、审核与 `BR-09` 混合检索 | `/api/v1/admin/sources`、`/api/v1/admin/imports`、`/api/v1/admin/reviews/pending`、`read_service.py` | 待审改址字段在 HUD 悬浮卡、工作台动作卡与公开门户均保持隐藏，严禁泄漏旧地点或未审新地点 |
| `DES-04` 公开门户 | `/api/v1/public/entries`、`/api/v1/public/calendar` | 未登录状态下也可驱动教学周胶囊、公开公告列表与 `BR-09` 待核实提示 |
| `DES-05` 与 `DES-06` 问答编排与反馈 | `/api/v1/conversations`、`/api/v1/conversations/{id}/turns`、多轮规划器与反馈纠错 | 最多回溯 5 轮已完成用户问题与实体标题，绝不将历史回答正文作为检索证据；每轮提问前执行 [privacy.py](../../backend/app/core/privacy.py) 脱敏，拦截 18 位身份证号、11 位手机号与学工号 |
| `DES-07` 活动订阅与降级导航 | `/api/v1/events`、`/api/v1/events/subscriptions/me`、`/api/v1/venues/{id}/navigation` | 工作台嵌入活动发现、归属权编辑 `BR-10` 与 `D-3` 坐标缺失文字路线降级 |
| `DES-08` 运营质量 | `/api/v1/admin/eval/runs`、`/api/v1/hud/statistics` | 问答按本人统计，校园活动和公告按实际记录汇总。检索评测仅展示给有管理权限的用户，缺失记录不补造样本 |
| `DES-11` 与 `DES-12` 模型与 `tongji-cli` 适配 | `llm_client.py`、`/api/v1/campus-services/*`、`runner.py` | 仅放行只读白名单命令，写操作与敏感参数一律拦截，浏览器命令由模块级锁串行防 `SingletonLock`，个人校园数据绝不落入共享知识库 |
| `DES-13` HUD 聚合接口 | `GET /api/v1/hud/student-board` 和 `GET /api/v1/hud/updates?since=…` | 看板携带各来源的状态、获取时间和是否在刷新。版本变化唤醒两个窗口，长轮询最长等待 20 秒。指定 `refresh` 时重新查询该来源 |

## 3. 双形态桌面宿主架构与构建方式

两端共享 Vue 前端和 FastAPI 本机服务。

### 3.1 macOS 原生应用 TongjiHUD.app

原生实现位于 `desktop/macos/Sources/main.swift` 与 `desktop/macos/Info.plist`，直接调用系统 `/usr/bin/swiftc` 链接 AppKit、WebKit 与 Foundation 编译，无外部 Swift 包依赖。

1. **非激活悬浮层 `TongjiOverlayPanel`。** 继承 `NSPanel`，采用 `.borderless` 与 `.nonactivatingPanel` 样式，窗口层级置于状态栏之上，支持全空间常驻与透明背景。仅在用户点击面板内快捷输入框时临时开启键盘焦点，输入结束后归还。
2. **窗口与网页通信**。左右贴边均使用 560 × 448 的固定透明区域。两个 WebView 就绪后接收显隐、导航、认证和原生悬停事件。点击条目时只切换应用内路由，不重载窗口。
3. **菜单栏与伴生服务管理。** `NSStatusBar` 提供工作台、统计窗体、显隐悬浮 HUD、形态切换与同济统一认证快捷菜单。`LocalEngineManager` 监听默认本机端口 `8765`，探测 `/api/v1/health` 未就绪时自动初始化数据库并拉起 `uvicorn`，退出应用时清理子进程。可执行文件内置 `--verify-build` 无头自检模式，供自动化测试验证构建完整性。

本地构建与启动命令如下：

```sh
npm --prefix frontend run build
BUNDLE_ENGINE=1 bash scripts/build_macos_app.sh
bash scripts/run_tongji_hud_app.sh
```

### 3.2 跨平台 Tauri v2 桌面壳

Windows x64 使用 Tauri v2。窗口通过 `hud_message` 接收命令，主窗和透明浮窗共用本机服务地址。宿主启动随包 Python 服务，复用已运行的后端，退出时只停止自己创建的服务。构建、安装与真机检查见 [Windows 指南](../../desktop/WINDOWS.md)。

## 4. 同源静态托管与桌面安全门禁

桌面宿主通过单端口 `127.0.0.1:8765` 同时访问后端 API 与编译后的 Vue 前端，避免跨域 Cookie 丢失和额外启动前端开发服务器。

1. **自包含 SPA 静态托管。** [spa_static.py](../../backend/app/core/spa_static.py) 提供 `resolve_frontend_dist_dir` 与 `mount_spa_static`。当 `frontend/dist` 包含 `index.html` 时挂载 `/assets` 静态资源目录，并注册 `include_in_schema=False` 的兜底路由，确保 OpenAPI 3.1 契约不被污染。所有以 `/api` 或 `/api/` 开头的未命中请求严格抛出 `AppError` 返回标准 JSON `404`；静态文件解析先校验原始路径与规范化路径是否含 `..`、反斜杠或空字节，再通过 `is_relative_to` 阻断路径穿越与符号链接逃逸，其余前端历史路由返回 `index.html`。相关回归用例位于 [test_spa_static.py](../../backend/tests/test_spa_static.py)。
2. **桌面端静态安全与隐私审计。** [audit_pii_and_security.py](../../scripts/audit_pii_and_security.py) 在原有后端、前端与文档巡检基础上扩展覆盖 `desktop/` 目录下的 `.swift`、`.rs`、`.json`、`.sh` 与 `.md` 文件，统一检查硬编码密钥、原始个人敏感信息，以及 Swift、Rust 与 Shell 脚本中的危险 Shell 执行和命令字符串插值。完整门禁步骤与非功能基线参见 [自动化验收与非功能自检说明](../05-测试/自动化验收与非功能自检说明.md)。

## 5. 数据口径与复测

- 个人课表保留日期，查看下周不会改变今天的课程预告。未获下周数据不能直接沿用本周第一节课。
- Canvas 在读课程中的普通作业以北京时间今天零点起七个自然日为窗口，额外保留更早的欠交与提交待核实记录。未确认提交状态不计入明确欠交。免交、测验、讨论和无截止日期条目不计入该清单。
- 本机按来源刷新。课表和余额默认新鲜期为 180 秒，作业为 60 秒。网络异常时可以保留最近半小时内的结果，过期与故障以来源状态为准。手动刷新指定来源会跳过新鲜期。学校系统没有接入推送，窗口之间即时同步已取回的结果。
- 学生服务按本机单人使用设计。切换和注销时清理应用缓存，内置查询工具仍依赖浏览器本地资料，不能将一个共享主机当成多用户隔离的校园服务。
- 复测入口为 `test_hud_refresh.py`、`test_student_timetable_dates.py`、`test_canvas_student_board.py`、`student-board-refresh.spec.ts`、`hud-workbench.spec.ts` 和 `hud-island.spec.ts`。真实登录耗时须与本地缓存和模拟上游分开报告。

## AI 使用声明

Codex 协助实现桌面三态、数据同步、原文问答、平台构建及自动化测试，维护本说明。

- 工具与用途：Antigravity 辅助完成自包含 SPA 静态托管模块 [spa_static.py](../../backend/app/core/spa_static.py)、安全回归测试 [test_spa_static.py](../../backend/tests/test_spa_static.py)、桌面端安全巡检扩展 [audit_pii_and_security.py](../../scripts/audit_pii_and_security.py) 及本设计说明文档编写。
- 人工审定人：待项目负责人审阅签字，并在合并前核对各桌面构建产物的本地运行表现。
