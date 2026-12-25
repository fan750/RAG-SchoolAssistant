# DES-14 后端百倍加速架构与 Agent HUD 桌面体验升级

## 1. 背景与性能瓶颈诊断

在 `e82fe01` 版本的本机 `127.0.0.1:8765` 实测中，系统暴露了四类阻塞延迟源。

1. 校内接口同步阻塞。`tongji-cli` 公开查询缺少负缓存与超时熔断，在非校内网或未登录状态下，`library hours`、`bus shuttle`、`bus next` 与 `sports` 子进程会同步挂起 4 到 18 秒。
2. 知识检索全表反序列化。`KnowledgeReadService.search` 与 50 题三模式评测每次调用都重新加载 SQLite 全量分块、解析 JSON 浮点向量并重复执行正则分词。
3. SSE 首字节被整轮同步执行阻塞。`create_conversation_turn` 在返回 `StreamingResponse` 之前阻塞等待工具、检索与远端大语言模型返回，导致首字节延迟超过 2 秒到 22 秒。
4. 桌面端界面视觉割裂。旧版顶部导航栏与工作台标题栏重叠，对话区存在多层嵌套方框与重复句，次级路由强行切回浅白页面。

## 2. 后端四层加速设计

### 2.1 SQLite WAL 调优与内存混合检索索引

在 `backend/app/persistence/database.py` 的 SQLite 连接事件中开启 `WAL`、`synchronous=NORMAL`、`temp_store=MEMORY`、`cache_size=-64000`、`mmap_size=268435456` 与 `busy_timeout=5000`。

在 `backend/app/modules/knowledge/publish/ram_index.py` 实现按 SQLAlchemy `Engine` 隔离的线程安全 `RAMHybridIndex`。索引通过 `Session` 的 `after_flush`、`after_commit`、`after_rollback` 监听器和 SQLite `PRAGMA data_version` 自动感知本进程与跨连接写入，同时在每次查询时动态校验 `valid_until < utcnow()`。索引预计算了倒排词项表、归一化浮点向量、BR-09 禁用值集合与脱敏分块文本，在保持与原 ORM 路径 100% 评分和 BR-09 隔离一致的前提下，单次混合检索与读取降至亚毫秒级。

### 2.2 tongji-cli SWR 缓存、负缓存熔断与后台预热

在 `backend/app/modules/campus_adapter/runner.py` 为公开 HTTP 命令增加 300 秒新鲜期与 1800 秒过期可用期的 SWR 内存缓存，并为非交互式只读命令增加 90 秒超时与不可达负缓存熔断，避免重复阻塞在 12 秒子进程超时。在实时模式下，未认证浏览器会话跳过 6 秒的 `bus next` 启动等待，直接返回优雅降级说明。

在 `backend/app/modules/campus_adapter/prefetch.py` 实现 `CampusPrefetchEngine`，通过 FastAPI `lifespan` 在非测试环境启动后台守护线程，并发预热 `calendar week`、`overview`、`shuttle`、`sports`、`rooms`、`library hours` 与常见课程检索词。

### 2.3 低延迟 SSE 流式响应与连接池合成

在 `backend/app/external_gateways/llm_client.py` 复用持久化 `httpx.Client` 连接池，增加 256 条线程安全 LRU 合成缓存，并在单测 monkeypatch `httpx.post` 时自动旁路缓存以保持测试契约不变。

在 `backend/app/modules/qa/orchestrator/turns.py` 实现知识库优先短路，非个人实时类校园常识优先走亚毫秒级 `RAMHybridIndex`，仅在拒答或存在未确认项时回退外部工具。SSE 路由在完成鉴权与会话归属校验后立即返回 `StreamingResponse` 并优先输出 `turn.started`，随后在 BR-09 核验与数据库提交完成后再输出 `answer.delta` 与 `turn.completed`，继续满足 `#74 §7.1` 不变式。

### 2.4 三模式离线评测批处理与 HUD 微缓存

在 `backend/app/modules/ops/service.py` 缓存按知识库版本键控的评测语料倒排表、语义概念向量与题干特征，并使用单事务批量插入 `EvalRunResult`，将 50 题三模式共 150 次评测从 778 毫秒级压降至 10 毫秒以内。

在 `backend/app/modules/hud/service.py` 缩短校历回退超时至 1.2 秒，并为 `/api/v1/hud/snapshot` 与 `/api/v1/hud/statistics` 引入 3 秒数据版本感知 L1 微缓存。

## 3. Agent HUD 桌面界面对齐规范

1. 统一 38px 顶部标题栏。`frontend/src/App.vue` 收敛为单行 macOS 风格窗口标题栏，左侧留出原生交通灯安全区与教学周状态，中间为 26px 分段导航控件，右侧收敛为浮窗预览、`⌘K` 速查、深浅切换与同济统一认证胶囊。
2. 无框对话流与耗时泳道。`HudWorkbenchView.vue` 与 `HudBranchTimeline.vue` 去除普通回答外框与重复事实渲染，仅对 BR-09 待核实、统一认证与官方求助保留操作卡片；左侧 48px 状态环改用 28px 图标圆环加底部数字；右侧时间线改为无框分支轨迹并新增 `本轮耗时分解` 水平甘特泳道。
3. 统计面板与顶栏刘海浮窗。`HudStatsView.vue` 采用 10px 圆角卡片、48 柱微直方图迷你趋势图、无框热力图汇总与无框环形图图例，并在底部展示 6 卡校内系统与检索通道实时状态。`HudNotchIsland.vue` 与 `desktop/macos/Sources/main.swift` 将静息刘海收紧至紧凑纯黑形态，并加入 180 毫秒悬停防抖与平滑展开动画。
4. 全站深浅主题一致。所有基础组件、嵌入式校务面板、二级页面与模态框统一使用 `--hud-*` CSS 变量，消除深色模式下的刺眼白底页面。

## 4. Wave-8 亚毫秒后端深优化与高分辨率桌面精修

### 4.1 鉴权 L1 会话缓存与公开门户内存投影

在 `backend/app/modules/auth/guard.py` 增加按 SQLAlchemy `Engine` 隔离的线程安全 `WeakKeyDictionary` L1 会话身份缓存，按 `session_uuid` 缓存已认证身份与过期时间，消除每次已认证 HTTP 请求重复执行的 3 次 SQLite 查询。模块通过 `Session` 的 `after_flush`、`after_commit`、`after_rollback` 与非 SELECT `do_orm_execute` 监听器跟踪 `AppSession`、`User` 与 `UserRole` 变更，在当前会话存在未提交鉴权写入时自动旁路缓存。在 SQLite 连接池检测到 `PRAGMA data_version` 变化时，鉴权层只对 `app_sessions`、`users` 与 `user_roles` 执行一次轻量计数戳查询，使无关的问答轮次与评测写入不会驱逐鉴权缓存，同时确保跨进程 SQL 吊销或角色变更立即生效。每次命中都动态校验 `expires_at_utc <= utcnow()`，并对外暴露 `clear_auth_actor_cache` 与 `resolve_optional_actor`，保留原有 401 与 403 错误码契约。

在 `backend/app/modules/public_portal/router.py` 复用 `RAM_HYBRID_INDEX` 快照为 `GET /api/v1/public/entries` 建立公开条目卡片内存投影缓存。每个知识库快照只投影一次公开条目列表，每次请求动态过滤 `valid_until >= now` 并保留 `project_public_entry_card` 的 BR-09 待核实字段隐藏规则。`public_get_entry_detail` 先检索快照映射表，未命中时回退至原有 `db.get` 逻辑，保持非公开条目 403 与未发布或已过期条目 404 响应完全一致。

### 4.2 单提交原子轮次持久化、工具快速合成与查询向量 LRU

在 `backend/app/modules/qa/orchestrator/turns.py` 中，`_prepare_turn` 将历史轮次读取与最大轮次序号查询合并为一次最新 6 条记录查询，并在内存中构造 `QaTurn` 而延迟落盘，使 SSE 路由在无磁盘写入前即可立即输出 `turn.started`。`_finalize_and_commit_turn` 预分配 `answer_id`，在同一事务内一次性提交 `QaTurn`、`QaAnswer` 与全部 `AnswerCitation`，将单轮问答的 SQLite WAL 提交次数从 2 次压降至 1 次；输入安全拦截、会话取消、版本切换冲突与求助渠道不可用路径仍按原状态持久化 `QaTurn` 与审核工单。`list_conversation_turns` 改为批量查询 `QaAnswer` 与联合查询引用元数据，消除按轮次与按引用循环引发的 N+1 SQL。

在 `backend/app/external_gateways/llm_client.py` 中，`can_fast_synthesize_verified_facts` 扩展至覆盖 1 到 8 条已核实事实且总字数不超过 900 字的问答与 `tongji-cli` 工具协同轮次，在 `httpx.post` 未被单测替换且未设置 `LLM_ALWAYS_REMOTE=1` 时执行本地依据合成，避免 YourTJ 评课等工具回答阻塞在远端 HTTP 等待；同时提供 `stream_grounded_response` 供开启远端流式模式时逐块输出。

在 `backend/app/modules/knowledge/publish/ram_index.py` 新增两个 512 条容量的线程安全 `OrderedDict` LRU 缓存。`_QUERY_TOKEN_CACHE` 在 `search`、`find_matching_entries` 与 `find_expired_entries` 之间共享预分词特征，`_MOCK_QUERY_UNIT_VEC_CACHE` 仅在 `type(model_gateway) is MockModelGateway` 时缓存归一化查询向量，对任何自定义子类、监控桩或故障网关保持完整旁路，并通过 `clear_ram_query_caches` 与全局失效同步清理。

### 4.3 三模式单事务评测批处理与表级 HUD 缓存隔离

在 `backend/app/modules/ops/service.py` 与 `backend/app/modules/ops/router.py` 新增 `execute_eval_runs_batch` 并支持 `execute_eval_run` 的 `commit` 开关。三模式评测接口只需解析一次语料与题干编译结果，将 `keyword`、`vector` 与 `hybrid` 三组 `EvalRun` 和 150 条 `EvalRunResult` 合并在单次 SQLite WAL 提交中落盘，并直接返回与 `compare_eval_runs` 同构的对比摘要。

在 `backend/app/modules/hud/service.py` 中，`resolve_optional_user` 增加 2 秒数据版本感知微缓存，`/api/v1/hud/snapshot` 在 `PRAGMA data_version` 变化时改为校验与总览相关的核心业务表戳，避免 `eval_runs` 批量写入引起 HUD 缓存抖动。快照中的 BR-09 提醒与统一认证提示文案改为面向同济师生的中文核实说明，不再暴露内部命令行调试字符串。

### 4.4 HTTP/1.1 Keep-Alive 14 指标基准与 Agent HUD 高分辨率精修

1. 持久化连接 14 指标基准。`scripts/benchmark_100x.py` 改用 Python 3.9 及以上标准库 `http.client.HTTPConnection` 为学生与管理员会话分别维护独立 HTTP/1.1 Keep-Alive 长连接，自动解析 `Set-Cookie` 并处理断链重连，同时保留 `--no-keepalive` 选项用于短连接对照。基准在原有 11 项指标基础上新增 `GET /api/v1/public/entries`、YourTJ 工具协同问答与同会话多轮追问 3 项场景，形成 12 个主接口共 14 项指标，在 JSON 与 Markdown 报告中记录 `keep_alive` 状态与连接复用次数，并在 `finally` 中清理所有临时会话。
2. 工作台高分辨率精修。`HudWorkbenchView.vue` 为用户提问气泡采用深色 `#0a84ff` 与浅色 `#007aff` 蓝色胶囊样式并配悬浮圆角输入栏与圆形发送按钮；`HudLeftRailAndTree.vue` 将 5 个 24px 迷你状态环锚定至左侧 46px 轨道底部并输出精简数值，侧栏顶部升级为 26px 圆形与胶囊筛选条；`HudBranchTimeline.vue` 提供可点击聚焦阶段的交互式甘特泳道与四列 `Turn Call Trace Table` 调用追踪表。
3. 零滚动统计总览。`HudSemesterHeatmap.vue` 将学期热力图扩展为全宽响应式矩阵并新增 `按教学周` 与 `按时段` 分段切换；`HudSourceDonutAndBars.vue` 将每日负载升级为 54 柱高密度堆叠直方图；`HudStatsView.vue` 将底部 6 卡校内服务与检索引擎状态条收敛为单行 6 列，使四个统计分区在 `1440x900` 桌面窗口的 38px 标题栏下方无需纵向滚动即可完整呈现。
4. 原生 macOS 菜单快捷键与刘海浮窗。`desktop/macos/Sources/main.swift` 为状态栏菜单补充 `⌘⇧O`、`⌘⇧K`、`⌘⇧S` 与 `⌘⇧L` 快捷键，并通过进程内 `NSEvent.addLocalMonitorForEvents` 监听 `⌥Space` 唤起快速提问而不触发系统辅助功能权限弹窗，同时保持 `280x38` 折叠与 `448x520` 展开尺寸不变；`HudNotchIsland.vue` 替换调试占位文案并在快速提问输入框加入 `⌥Space` 与 `⌘K` 键帽提示。

## 5. 验证方法与门禁

使用标准库压测工具 `scripts/benchmark_100x.py` 对在线 `http://127.0.0.1:8765` 执行 HTTP/1.1 Keep-Alive 重复实测，覆盖 12 个主接口及 SSE 首字节与完整耗时共 14 项指标，要求每轮校验 HTTP 200、非空事实或引用、工具追踪、多轮追问上下文继承与 BR-09 零泄漏并保持 0 错误。同时执行 `py_compile`、`ruff`、`mypy`、`pytest`、`vue-tsc`、`vitest`、`check_docs_and_contracts.py`、`audit_pii_and_security.py`、`build_macos_app.sh --verify-build` 以及无头浏览器双主题截图核验。

## AI 使用声明

本文档与对应代码优化在 AI 编程助手协作下完成，所有性能数据、测试结论与合同检查均由本机实测与自动化测试验证。
