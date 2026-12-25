# `zhenluo` 分支开发记录与 `tongji-cli` 集成说明

本说明记录本地 `zhenluo` 分支在 [概要设计规约](概要设计规约-v0.1-草稿.md)、[详细设计规约](详细设计规约-v0.1-草稿.md)、[ADR 提案](ADR-v0.1-草稿.md) 与 [API 契约](API契约-v0.1-草稿.md) 基础上落地的全栈实现、同济统一身份认证接入方案、精炼校园工作台设计、助手工具路由机制，以及后续向 `main` 拆分 PR 的路线。

## 1. 同济统一身份认证登录机制

后端 `DES-01` 模块在保留标准 OAuth2 回调与本地 Mock 降级测试路径的基础上，新增 `backend/app/modules/auth/tongji_iam.py` 对接同济统一身份认证 `iam.tongji.edu.cn`：

- **快速状态探查。** `GET /api/v1/auth/tongji/status` 检查应用 `campus_session` Cookie 并返回 `tongji-cli` 安装状态及各站点会话缓存，默认不主动拉起无头浏览器以保证首屏秒开；传入 `probe=true` 时触发 `tongji status --json` 刷新 `jw` 与 `canvas` 会话状态，结果缓存 60 秒。
- **官方窗口认证登录。** `POST /api/v1/auth/tongji/login` 先核验本地同济会话，未登录且 `interactive=true` 时调用 `tongji login --site jw --json` 唤起同济官方认证窗口，密码与二次验证均停留在浏览器内，绝不经过本项目服务端表单。认证成功后通过 `hash_campus_uid` 将本地主体映射为内部 `users.id` 并签发 `HttpOnly`、`SameSite=Lax` 的 `campus_session` Cookie。

## 2. `tongji-cli` 只读适配与数据隔离

`backend/app/modules/campus_adapter/` 按 `ADR-004` 与 `Issue #12` 实现物理隔离的只读适配端口：

- **白名单与无 Shell 调用。** `runner.py` 仅允许 `status`、`login`、`calendar`、`today`、`week`、`jw` 只读查询、`canvas` 只读查询、`library` 只读查询、`bus`、`clinic`、`card balance`、`notices search`、`service find` 与 `yourtj` 公开只读命令，禁止任何 `shell=True` 调用与续借、提交、选课、预约等写操作。
- **浏览器锁与分类缓存。** 所有依赖 Chrome 专用配置目录的命令共用模块级 `threading.Lock`，避免并发触发 `SingletonLock` 冲突；纯 HTTP 公开命令并发执行并启用 60 至 300 秒内存 TTL 缓存。
- **隐私与知识库隔离。** 个人课表、成绩、作业、借阅与一卡通数据仅实时透传给当前已认证用户，绝不写入 `knowledge_entries`、`document_chunks` 或 `qa_turns` 日志，落实 `ADR-004` 与 `UNF-04`。

## 3. 精炼校园工作台与 HeroUI 风格前端

前端 `frontend/` 引入 Tailwind CSS v4 与 `lucide-vue-next`，在 `frontend/src/components/ui/` 沉淀 `HCard`、`HBadge`、`HButton`、`HTabs`、`HChip`、`HSkeleton`、`HModal` 一组 HeroUI 风格无冗余原语，将分散在 1 系统、Canvas、图书馆与社区的常用信息整合到单一工作台：

| 页面路由 | 核心能力 | 相对传统 1 系统的精炼点 |
| --- | --- | --- |
| `/portal` | 顶部教学周胶囊、助手直达提问栏、今日焦点四卡与 5 个分栏工作台 | 一屏汇总当日课表、7 天内 Canvas 作业倒计时、成绩默认隐私遮罩、图书馆余座与找书、YourTJ 社区评课速查及 `BR-09` 改址待核实公告 |
| `/chat` | 多会话侧栏、场景筛选、`tongji-cli` 开关、SSE 流式输出与停止生成 | 同步展示 `tongji-cli` 实时工具调用徽标、校方与社区来源区分、五类互斥结果标签、可折叠原文引用卡片、有用性反馈、纠错与拒答人工咨询 |
| `/admin` | 待审版本队列、版本差异、切片预览、低置信海报字段标红与快速导入 | 直接在界面复演同 URL 讲座从 A 改址到 B 的待审、索引失败重试与单事务切版全链路 |
| `/organizer` | 活动发布与有效期规则入口 | 与组织者权限 `GuardG0` 衔接，为后续 `v0.2` 活动服务增量预留界面位 |

## 4. 后端模块结构与可维护性边界

后端坚持 `ADR-001` 模块化单体边界，各子域互不直接跨表写数据：

- `backend/app/modules/knowledge/ingest/` 负责 `DES-02` 来源限速同步、SHA-256 去重、批量导入与海报低置信抽取。
- `backend/app/modules/knowledge/publish/` 负责 `DES-03` 段落与表头保留切片、RRF 混合检索 `K=20, k0=60, N=5`、`BR-09` 待核实字段隔离、单事务切版与 `retry-index` 无伪造审核重试。
- `backend/app/modules/qa/orchestrator/turns.py` 负责 `DES-05` 问答轮次编排，通过 `set_campus_tool_runner` 依赖注入接入 `route_and_execute_tongji_tools`，在不耦合 `campus_adapter` 内部实现的前提下让助手同时掌握校内审核知识库与 `tongji-cli` 实时查询。
- `backend/app/modules/qa/feedback_support/` 负责 `DES-06` 幂等反馈、非空纠错单与拒答咨询工单。
- `backend/app/external_gateways/llm_client.py` 负责 `DES-11` OpenAI 兼容模型客户端，本地可对接 `http://127.0.0.1:3425/v1` 等兼容网关，离线或 `LLM_PROVIDER=mock` 时自动确定性降级，保证测试零抖动。

## 5. 本地一键启动与调试步骤

在仓库根目录执行以下命令即可在本机启动完整前后端服务：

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

## 6. 面向 `main` 的清晰 PR 拆分建议

待基础 PR `#81` 与 `#82` 合入 `main` 后，可按 [AGENTS.md](../../AGENTS.md) 分支命名规范将 `zhenluo` 上的提交拆为 4 个职责单一、互不冲突的 PR 送审：

1. `feat/campus-tongji-adapter`：包含 `backend/app/modules/campus_adapter/`、`backend/app/modules/auth/tongji_iam.py` 与 29 项单元测试。
2. `feat/rag-publish-and-qa`：包含 `DES-02`、`DES-03`、`DES-05`、`DES-06`、`llm_client.py`、`demo_seed.py` 与端到端改址测试。
3. `feat/frontend-heroui-cockpit`：包含 `frontend/` 全部 HeroUI 风格组件、校园工作台、助手界面、管理后台与 19 项 Vitest 测试。
4. `feat/app-integration-and-docs`：包含 `backend/app/main.py`、`backend/app/cli.py` 主路由串联与本开发说明文档。

## AI 使用声明

- 工具与用途：Antigravity 基于 Gemini 4 通过 `/swarm` 并行协作完成各模块编码、集成测试与本说明文档起草。
- 人工审定人：待 `TTAWDTT` 审阅并在向 `main` 发起 PR 前人工确认签字。
