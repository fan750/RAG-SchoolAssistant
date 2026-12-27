# Tongji HUD 桌面软件与界面设计说明

本说明记录同济大学校园信息问答与驾驶舱系统向桌面端软件形态演进的界面映射、模块衔接、原生与跨平台构建方案及同源安全边界。设计在 [概要设计规约](概要设计规约-v0.1-草稿.md)、[详细设计规约](详细设计规约-v0.1-草稿.md)、[ADR 提案](ADR-v0.1-草稿.md)、[API 契约](API契约-v0.1-草稿.md) 与 [zhenluo 分支集成说明](zhenluo分支开发记录与tongji-cli集成说明.md) 之上扩展，深浅色、图表颜色、浮窗轮廓与收放节奏参照 `jazzenchen/agent-hud-open`。各个窗口内部的导航、分段控件、悬停和按压反馈参照 `yetone/magpie`。

## 1. 学生端的三种窗口

| 界面 | 任务 | 交互 |
| --- | --- | --- |
| 状态一，贴边竖条 | 看正在上或下一节的课和时间 | 无课时提示临近截止的作业。未登录、同步中、查询失败和无课分别显示 |
| 状态二，悬停速览 | 查看本周课表、待交作业、YourTJ 热门和余额 | 不滚动。指针移出自动收起，停在拖柄上可拖动。点具体条目，传课程或作业标识进入大窗 |
| 状态三，完整窗口 | 看教室、截止时间，在原地处理事项 | 顶部放当前课程、最近截止、一卡通和宿舍水电。左周表，右作业和社区。点课程后右侧列出匹配的未交作业。底部直达公告、考试、图书馆和空教室 |

浮窗用同一块纯色底板从 40 × 196 展开到 516 × 372，收放时长 400 毫秒，曲线为 `cubic-bezier(.2,.8,.2,1)`。收放可以在中途反向。开启系统减弱动态选项时直接切换。边缘默认只向外投一层柔光。上课中、下一节课和临近截止分别取 Agent HUD 的浅绿、淡蓝和暖橙，外沿同一时间只用一种提示色。呼吸周期采用活跃 3 秒、空闲 7 秒，振幅 18%。面板内保持纯色。用户可在设置中关闭光效。

主导航保留今日与课表、校园百宝箱、统计和设置。默认顶部居中，保留用户明确选用的侧栏。顶栏和分段控件使用 280 毫秒的滑动选中块，连续操作从当前可见位置接续。侧栏使用 Magpie 的弹簧参数。展开窗、主窗和统计中的周表统一横向排列周一至周日，纵向排列课节。三处沿用教务原始课名，空间不足时换行或省略尾部，可悬停、聚焦或点击查看完整内容。主窗周课表保留日期、教室和当前课程浅底，不使用课程色边。搜索默认列出可直达的校园功能。输入“问答”或“历史”可以打开原有会话。作业详情显示截止时间、提交状态、要求和原文，教学公告保留校方原文和附件。打开这些详情无需向模型发送问题。

首页和百宝箱将 YourTJ 放在找座、查教室和校车之前，社区帖子与校方信息分开标明。百宝箱首屏并排展示教务公告、YourTJ 热门、讲座与公告、部门通知。各列表根据可用高度确定整页行数。讲座由服务端按页返回，并在 `X-Total-Count` 中返回筛选后的总条数。部门通知按来源分批取回，页码以当前已加载条目为准。读完教务公告或切换分区后保留筛选、页码和选中项。其余分区为考试与学业、选课、办事、图书馆、出行与场馆。

学习统计复用课表和 Canvas 的看板数据。按节次查看可以定位课程和空档，按天查看可以比较每日课时。教学周从上海时间周一开始。每天的占用节数按节次去重，同一门课用课名归组。选择某天即可查看课程和上午、下午各自连续两节以上的空档。点击课程可进入对应周次的详情。Canvas 独立展示从今天到第七天尚未截止的作业，提交状态不明的条目标明待确认，单独计算。未登录、同步中、数据不全和空列表分别处理。

## 2. 与后端 DES-01 至 DES-13 模块的衔接关系

桌面三界面完全复用模块化单体后端的现有业务规则与安全隔离，不绕过任何鉴权或审核闸口。

| 后端设计模块 | 关键路由与实现 | 桌面端消费方式与安全约束 |
| --- | --- | --- |
| `DES-01` 同济统一认证与鉴权 | `/api/v1/auth/tongji/status`、`/api/v1/auth/tongji/login/start`、`progress`、`cancel` | 用户在学校官方窗口完成身份认证，实际打开窗口才提示用户操作。新建应用用户默认只有普通用户角色 |
| `DES-02` 与 `DES-03` 采集、审核与 `BR-09` 混合检索 | `/api/v1/admin/sources`、`/api/v1/admin/imports`、`/api/v1/admin/reviews/pending`、`read_service.py` | 待审改址字段在 HUD 悬浮卡、工作台动作卡与公开门户均保持隐藏，严禁泄漏旧地点或未审新地点 |
| `DES-04` 公开门户 | `/api/v1/public/entries`、`/api/v1/public/calendar` | 未登录状态下也可驱动教学周胶囊、公开公告列表与 `BR-09` 待核实提示 |
| `DES-05` 与 `DES-06` 问答编排与反馈 | `/api/v1/conversations`、`/api/v1/conversations/{id}/turns`、多轮规划器与反馈纠错 | 最多回溯 5 轮已完成用户问题与实体标题，绝不将历史回答正文作为检索证据；每轮提问前执行 [privacy.py](../../backend/app/core/privacy.py) 脱敏，拦截 18 位身份证号、11 位手机号与学工号 |
| `DES-07` 活动订阅与降级导航 | `/api/v1/events`、`/api/v1/events/subscriptions/me`、`/api/v1/venues/{id}/navigation` | 工作台嵌入活动发现、归属权编辑 `BR-10` 与 `D-3` 坐标缺失文字路线降级 |
| `DES-08` 运营质量 | `/api/v1/admin/eval/runs`、`/api/v1/hud/statistics` | 保留运营统计接口和管理员评测入口。学生统计页仅读取个人看板，不请求问答、发布量或检索评测数据 |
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

- 公开学期目录按日缓存，未获取到真实教学周时只显示本周或下周。个人课表保留日期，查看下周不会改变今天的课程预告。未获下周数据不能直接沿用本周第一节课。
- Canvas 在读课程中的普通作业以北京时间今天零点起七个自然日为窗口，额外保留更早的欠交与提交待核实记录。未确认提交状态不计入明确欠交。免交、测验、讨论和无截止日期条目不计入该清单。
- 本机按来源刷新。课表和余额默认新鲜期为 180 秒，作业为 60 秒。网络异常时可以保留最近半小时内的结果，过期与故障以来源状态为准。手动刷新指定来源会跳过新鲜期。学校系统没有接入推送，窗口之间即时同步已取回的结果。
- 学生服务按本机单人使用设计。切换和注销时清理应用缓存，内置查询工具仍依赖浏览器本地资料，不能将一个共享主机当成多用户隔离的校园服务。
- 复测入口为 `test_hud_refresh.py`、`test_student_timetable_dates.py`、`test_canvas_student_board.py`、`student-board-refresh.spec.ts`、`hud-workbench.spec.ts`、`hud-island.spec.ts`、`hud-stats.spec.ts`、`study-week.spec.ts` 和 `portal-pagination.spec.ts`。真实登录耗时须与本地缓存和模拟上游分开报告。

## AI 使用声明

Codex 协助实现桌面三态、数据同步、学习统计、公告分页、作业详情、平台构建及自动化测试，维护本说明。

- 工具与用途：Antigravity 辅助完成自包含 SPA 静态托管模块 [spa_static.py](../../backend/app/core/spa_static.py)、安全回归测试 [test_spa_static.py](../../backend/tests/test_spa_static.py)、桌面端安全巡检扩展 [audit_pii_and_security.py](../../scripts/audit_pii_and_security.py) 及本设计说明文档编写。
- 人工审定人：待项目负责人审阅签字，并在合并前核对各桌面构建产物的本地运行表现。
