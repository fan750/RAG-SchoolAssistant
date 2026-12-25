# `zhenluo` 分支开发记录与 `tongji-cli` 集成说明

本说明记录本地 `zhenluo` 分支在 [概要设计规约](概要设计规约-v0.1-草稿.md)、[详细设计规约](详细设计规约-v0.1-草稿.md)、[ADR 提案](ADR-v0.1-草稿.md)、[API 契约](API契约-v0.1-草稿.md) 与 [Tongji HUD 桌面软件与界面设计说明](Tongji-HUD桌面软件与界面设计说明.md) 基础上落地的全栈与桌面软件实现、同济统一身份认证接入方案、三栏桌面工作台与刘海悬浮 HUD、多轮追问与只读工具编排、50 题三路检索评测、安全与非功能自检，以及后续向 `main` 拆分 PR 的路线。

## 1. 同济统一身份认证登录机制

后端 `DES-01` 模块保留标准 OAuth2 回调与本地 Mock 降级测试路径，并在 `backend/app/modules/auth/tongji_iam.py` 接入同济统一身份认证 `iam.tongji.edu.cn`：

- **快速状态探查。** `GET /api/v1/auth/tongji/status` 校验应用 `campus_session` Cookie 并返回 `tongji-cli` 安装状态与各站点会话缓存，默认不主动拉起无头浏览器以保证首屏加载速度；传入 `probe=true` 时触发 `tongji status --json` 刷新 `jw` 与 `canvas` 会话状态，结果缓存 60 秒。
- **官方窗口认证登录。** `POST /api/v1/auth/tongji/login` 先核验本机同济会话，未登录且 `interactive=true` 时调用 `tongji login --site jw --json` 打开同济官方认证窗口，账号密码与二次验证均停留在浏览器内，不经过本项目服务端表单。认证完成后通过 `hash_campus_uid` 将本地主体映射为内部 `users.id` 并签发 `HttpOnly`、`SameSite=Lax` 的 `campus_session` Cookie。

## 2. `tongji-cli` 只读适配、深度校园查询与安全边界

`backend/app/modules/campus_adapter/` 遵循 `ADR-004` 与 `Issue #12` 维持只读适配端口与共享知识库的物理隔离：

- **严格只读白名单与参数防护。** `runner.py` 仅放行 `status`、`login`、`calendar`、`today`、`week`、`jw` 只读查询、`canvas` 只读查询、`library` 只读查询、`bus next` 与 `bus shuttle`、`rooms` 公开教室查询、`sports hours` 与 `sports venues`、`clinic`、`card balance`、`notices search`、`service find` 以及 `yourtj` 公开只读命令。`classify_whitelisted_command` 拒绝 `sports reserve`、`library seats reserve` 等一切写操作，拦截 `--password`、`--cookie`、`--token`、`--apply`、`--submit` 等禁止参数，并拒绝所有参数中的 Shell 元字符。
- **浏览器锁与分类缓存。** 依赖 Chrome 配置目录的命令统一竞争模块级 `BROWSER_LOCK`，避免并发触发 `SingletonLock` 冲突；纯 HTTP 公开命令并发执行并启用 60 至 300 秒内存 TTL 缓存。
- **深度校园工作台接口。** `deep_queries.py` 与 `deep_router.py` 提供 `GET /api/v1/campus-services/week-digest` 七日课表摘要与跨校区连课风险检测、`GET /api/v1/campus-services/courses/explore` 聚合 YourTJ 评课与 PK 公开排课目录、`GET /api/v1/campus-services/life/shuttle` 11 与 14 号线地铁短驳及 6 秒限时降级定班车、`GET /api/v1/campus-services/life/rooms` 教学楼与教室查询，以及 `GET /api/v1/campus-services/life/sports` 体育场馆开放时段。
- **隐私与知识库隔离。** 个人课表、成绩、作业、借阅与一卡通数据仅实时返回给当前已认证用户，绝不写入 `knowledge_entries`、`document_chunks` 或 `qa_turns` 日志。`backend/app/core/privacy.py` 在写日志和持久层前脱敏 18 位身份证号、11 位手机号与学工号。

## 3. 精炼校园工作台与 HeroUI 风格前端

前端 `frontend/` 使用 Vue 3、严格模式 TypeScript、Tailwind CSS v4 与 `lucide-vue-next`，在 `frontend/src/components/ui/` 提供 `HCard`、`HBadge`、`HButton`、`HTabs`、`HChip`、`HSkeleton`、`HModal` 基础组件，并在全局挂载 `CommandPalette.vue` 与 `QuickAskDrawer.vue`：

| 页面路由 | 核心能力 | 相对传统 1 系统的精炼点 |
| --- | --- | --- |
| 全局顶栏与浮层 | 顶部教学周胶囊、`Command+K` 全局指令面板与右侧滑出式流式快捷问答抽屉 | 任意页面按下 `Command+K` 或 `Ctrl+K` 即可跳转模块或直接调用 `tongji-cli` 与知识库发起流式问答 |
| `/portal` | 助手直达栏、焦点四卡、周一至周日 12 节可视化课表矩阵、7 日作业紧急度视图、跨校区连课告警、校园生活速查卡与选课决策探索器 | 一屏汇总个人日程、跨校区风险、校车短驳与降级提示、教学楼教室、体育场馆、成绩隐私遮罩、YourTJ 社区评课与 PK 排课，以及 `BR-09` 改址待核实公告 |
| `/chat` | 多会话侧栏、场景筛选、`tongji-cli` 开关、多轮追问、SSE 流式输出与刷新历史恢复 | 实时展示 `tongji-cli` 工具调用徽标、校方与社区来源标识、五类互斥结果标签、原文引用定位、有用性反馈、纠错与拒答咨询 |
| `/organizer` | 活动与讲座发布、有效期校验、活动发现与订阅管理、变更通知徽标、归属权编辑以及场馆路线抽屉 | 落实 `DES-07` 与 `BR-10` 归属权控制，地图坐标缺失或服务降级时按 `D-3` 展示文字交通指引 |
| `/admin` | 知识治理与审核工作台、问答质量看板、50 题三路检索对比基准与敏感内容复核队列 | 同页复演改址待审、索引重试、过期清理 `UC-10`，并可一键运行 `keyword`、`vector` 与 `hybrid` 三路对比柱状图 |

## 4. 后端模块结构与质量评测闭环

后端按 `ADR-001` 划分为清晰的模块化单体子域，由 `backend/app/main.py` 统一挂载路由与组合工具调度器：

- `backend/app/modules/knowledge/ingest/` 与 `publish/` 分别实现 `DES-02` 采集导入与 `DES-03` 切片索引、RRF 混合检索、`BR-09` 待核实字段隔离与单事务切版。
- `backend/app/modules/qa/orchestrator/planner.py` 与 `agent_tools.py` 实现最多 5 轮已完成历史的指代消解规划器与只读工具调度器。规划器仅读取历史用户问题与引用条目标题，严禁把旧回答正文当作检索证据；`turns.py` 在检索与工具调用前使用消解后的查询，同时在 `QaTurn` 中保留脱敏后的原始提问。
- `backend/app/modules/events/service.py` 与 `navigation_and_subs.py` 实现 `DES-07` 活动更新鉴权、订阅与变更提醒、场馆管理、`D-3` 降级导航以及 `POST /api/v1/admin/entries/run-expiry` 过期清理。
- `backend/app/modules/ops/` 实现 `DES-08` 问答质量聚合看板、敏感内容复核处理与 50 题同济离线评测基准，详见 [离线评测集 50 题说明](../05-测试/离线评测集-50题-v0.1.md)。
- `scripts/audit_pii_and_security.py` 与 `backend/tests/test_nfr_concurrency_and_security.py` 提供密钥与隐私静态审计、`UNF-01` 时延基线、`UNF-03` 50 并发压测及 `UNF-04` 权限与脱敏矩阵回归，详见 [自动化验收与非功能自检说明](../05-测试/自动化验收与非功能自检说明.md)。

## 5. 本地一键启动与自检命令

在仓库根目录依次执行以下命令即可启动本机前后端服务：

1. 初始化本地 SQLite 数据库并写入固定角色与演示知识条目：

```sh
DATABASE_URL=sqlite+pysqlite:///./campus_rag_dev.db uv --directory backend run alembic upgrade head
DATABASE_URL=sqlite+pysqlite:///./campus_rag_dev.db uv --directory backend run python -m app.cli seed --with-demo-data
```

2. 启动后端 API 服务：

```sh
DATABASE_URL=sqlite+pysqlite:///./campus_rag_dev.db uv --directory backend run uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

如需连接本机兼容大模型网关，启动后端时额外传入 `LLM_PROVIDER=openai_compatible` 与 `LLM_BASE_URL=http://127.0.0.1:3425/v1`。

3. 另开终端启动前端开发服务器，随后在浏览器访问 `http://127.0.0.1:5173/portal`：

```sh
npm --prefix frontend run dev
```

4. 全量静态与自动化回归门禁命令：

```sh
python3 scripts/check_docs_and_contracts.py
python3 scripts/audit_pii_and_security.py
uv --directory backend run ruff check app tests alembic
uv --directory backend run mypy app
uv --directory backend run pytest -q
npm --prefix frontend run typecheck && npm --prefix frontend run test && npm --prefix frontend run build
```

## 6. 面向 `main` 的清晰 PR 拆分建议

待基础 PR `#81` 与 `#82` 合入 `main` 后，可按 [AGENTS.md](../../AGENTS.md) 规范将 `zhenluo` 上的提交拆为 6 个职责清晰的 PR 逐步送审：

1. `feat/campus-tongji-adapter`：包含同济统一认证、`tongji-cli` 只读适配器、深度校园查询接口与对应单测。
2. `feat/rag-publish-and-qa`：包含 `DES-02`、`DES-03`、`DES-05`、`DES-06`、多轮规划器、工具调度器与改址测试。
3. `feat/events-venues-and-subs`：包含 `DES-07` 活动发布更新、订阅通知、场馆降级导航与 `UC-10` 过期清理。
4. `feat/ops-quality-and-eval50`：包含 `DES-08` 50 题评测集、三路检索对比基准、质量看板与复核接口。
5. `feat/frontend-heroui-cockpit`：包含全部 HeroUI 风格组件、专业版校园工作台、`Command+K` 面板、快捷抽屉与管理面板。
6. `feat/security-nfr-and-docs`：包含隐私安全静态审计脚本、50 并发与权限回归套件、主路由接线以及配套设计测试文档。

## AI 使用声明

- 工具与用途：Antigravity 基于 Gemini 4 通过多波次 `/swarm` 并行协作完成两轮全栈编码、评测基准建设、安全自检脚本与本说明文档更新。
- 人工审定人：待 `TTAWDTT` 审阅并在向 `main` 发起 PR 前人工确认签字。
