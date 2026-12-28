# AGENTS.md

本仓库是软件工程课程设计项目「基于 RAG 的校园学习生活信息问答系统」。项目章程、工程规范与团队分工见 [README.md](README.md)，文档目录与编号约定见 [docs/README.md](docs/README.md)。课程规则里和 agent 直接相关的三条：不在仓库里发生的事视为没有发生；AI 产出必须声明；架构决策、需求确认、合并放行由人签字。

## 分支与 PR

- 不直推 `main`。功能走 `feat/<模块>-<简述>`，修复走 `fix/<编号>`，仓库配置走 `chore/<简述>`。
- 开 PR 用 `gh pr create`，正文必须包含 `.github/PULL_REQUEST_TEMPLATE.md` 的五段，标题照抄：
  1. 第一行写 `关联 Issue：Closes #N`。没有对应 Issue 的先建 Issue，纯仓库配置写「无」。
  2. `## 变更内容`
  3. `## 变更类型`
  4. `## 自查`。CI 没配置时如实留空。
  5. `## AI 使用声明`，写明工具、用途、人工评审要点。
- 每张图、每份规约单独一个 PR。PR 至少 1 人评审后由人合并，agent 不执行 `gh pr merge`。
- 不改写提交历史，不伪造提交日期。补交材料在正文里写明「补交」。

## Issue

`gh issue create` 建的 Issue 不走网页表单，正文按对应表单的字段写，字段用二级标题：

- 需求，标签 `需求`，标题前缀 `[REQ]`：需求描述、类型、验收标准（Given / When / Then）、来源、目标增量。
- 需求变更申请，标签 `变更`，前缀 `[变更]`：涉及的需求编号、变更原因、变更内容、影响评估、流程。
- 缺陷，标签 `缺陷`，前缀 `[缺陷]`：现象（对应的 UC 编号）、复现步骤、环境、日志或截图。

SRS v1.0 之前直接改 `docs/02-SRS/`。之后的需求改动一律先开变更申请 Issue，批准后再开 PR。

## 文档与编号

- REQ-F / REQ-N 是需求，UC / UNF 是用例，DES 是设计条目，TC 是测试用例，Q 是待确认事项。规则见 [docs/README.md](docs/README.md)。
- 改 `docs/02-SRS/SRS-*.md` 时同步更新 `docs/02-SRS/追溯矩阵-v1.md`，并在文档末尾的变更记录登记。
- 每份新文档末尾加「AI 使用声明」：工具、用途、人工审定人。
- 测试计划与用例目录放 `docs/05-测试/`，沿用已分配的 TC 编号，执行结果另行记录。
- 模型图源放 `models/`。PlantUML 加 `!pragma layout smetana`，不依赖 Graphviz。
- 分析类图源和 SVG 放 `models/类图/`；`python models/类图/render_analysis.py` 生成固定分区预览，PlantUML 校验命令见 `docs/03-需求分析/分析类图-v1.0.md` §7，提交前运行 `git diff --check`。
- 第 13 周分析模型定稿：`docs/03-需求分析/分析类图-v1.0.md`；`知识条目状态图-v1.0.md`、`问答轮次状态图-v1.0.md`；`公告采集审核顺序图-v1.0.md`、`讲座问答顺序图-v1.0.md`、`访客浏览顺序图-v1.0.md`；`活动发布活动图-v1.0.md`、`信息纠错活动图-v1.0.md`、`自然语言提问活动图-v1.0.md`。统一口径与第 14 周交接见 `docs/03-需求分析/需求分析规约-v1.0.md`，全链路追溯见 `docs/02-SRS/追溯矩阵-v1.md`。
- 上述各图的图源与预览放 `models/` 对应目录；生成命令、追溯和检查范围见 `docs/03-需求分析/` 中同名配套说明。
- 第 15 周部署图源与 SVG 放 `models/部署图/`，运行 `python models/部署图/render_deployment.py` 更新预览，校验方法见 `docs/04-设计规约/部署图-v0.1-草稿.md` §6。

## 代码约定

技术栈以 [README.md](README.md) §7 为准：Vue 3 + TypeScript，FastAPI，PostgreSQL + pgvector，大模型与 Embedding 走 API。目录与检查命令如下：

- `backend/`：Python 3.12 + FastAPI 模块化单体，按 `app/modules/` 划分 `DES-01` 至 `DES-12`，32 表 ORM 与首版迁移位于 `app/persistence/` 与 `alembic/`。安装依赖 `uv --directory backend sync`，迁移 `uv --directory backend run alembic upgrade head`，初始化固定角色 `uv --directory backend run python -m app.cli seed`，本地检查 `uv --directory backend run ruff check app tests alembic`、`uv --directory backend run ruff format --check app tests alembic`、`uv --directory backend run mypy app`、`uv --directory backend run pytest`。
- `frontend/`：Vue 3 + TypeScript 严格模式客户端，包含 `/portal`、`/chat`、`/organizer`、`/admin` 路由。安装依赖 `npm --prefix frontend ci`，本地检查 `npm --prefix frontend run typecheck`、`npm --prefix frontend run test`、`npm --prefix frontend run build`。
- `deploy/`：单机 Docker Compose 编排与 Nginx TLS、SSE 配置，说明见 `deploy/README.md`。
- macOS 本机版在前端构建后使用 `BUNDLE_ENGINE=1 bash scripts/build_macos_app.sh` 打包 Python、前端和后端。
- Windows x64 桌面构建见 [desktop/WINDOWS.md](desktop/WINDOWS.md)，在 Windows 仓库根目录执行 `uv run --no-project --python 3.12 scripts/build_windows_app.py`。
- 文档与契约门禁：`python3 scripts/check_docs_and_contracts.py` 与 `git diff --check`。CI 工作流位于 `.github/workflows/ci.yml`，推送与 PR 自动在真实 `pgvector/pgvector:pg16` 容器上执行迁移与测试。

现在就生效的几条：

- 密钥只放环境变量或 GitHub Secrets，不进代码、提示词、日志和文档。
- 问答日志不写学工号、手机号等个人信息。
- 核心算法与关键模块要能被人手讲，答辩会问。

## 维护

- 仓库约定变了就改本文：新增目录、命令、检查项时在对应小节补一行，不写教程。
- 课程要求原文和 README 才是依据，本文只写 agent 每次都要知道的事。
