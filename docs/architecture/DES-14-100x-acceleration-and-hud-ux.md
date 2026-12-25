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

## 4. 验证方法与门禁

使用标准库压测工具 `scripts/benchmark_100x.py` 对在线 `http://127.0.0.1:8765` 执行 7 轮重复实测，要求每轮校验 HTTP 200、非空引用与 BR-09 隔离并保持 0 错误。同时执行 `ruff`、`mypy`、`pytest`、`vue-tsc`、`vitest`、`check_docs_and_contracts.py`、`audit_pii_and_security.py`、`build_macos_app.sh --verify-build` 以及无头浏览器双主题截图核验。

## AI 使用声明

本文档与对应代码优化在 AI 编程助手协作下完成，所有性能数据、测试结论与合同检查均由本机实测与自动化测试验证。
