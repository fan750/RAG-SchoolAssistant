# API 契约说明 v0.1 草稿

> 项目：基于 RAG 的校园学习生活信息问答系统
>
> 课程：软件工程课程设计（户现锋班，CST3619）
>
> 分支：`feat/design-api-contract`
>
> 依据：SRS v1.0、[需求分析规约 v1.0](../03-需求分析/需求分析规约-v1.0.md)、[追溯矩阵 v1](../02-SRS/追溯矩阵-v1.md)
>
> 机器可读规范：[`openapi-v0.1.json`](openapi-v0.1.json)（OpenAPI 3.1.0，与 FastAPI 原生契约格式一致）
>
> 状态：v0.1 草稿，待第 14 周课堂点评与组内评审签字

## 1. 协议约定与错误契约

全部接口统一挂载在 `/api/v1` 前缀下，使用 UTF-8 JSON 通信；问答生成路由额外支持 `text/event-stream` 流式响应。认证依赖后端签发的 `HttpOnly`、`SameSite=Lax` 会话 Cookie `campus_session`，响应体与日志严禁输出学工号或手机号明文。

### 1.1 统一状态码与权限边界

| HTTP 状态码 | 语义与触发条件 | 对应基线规则 |
| --- | --- | --- |
| `400 Bad Request` | 请求格式错误或违反固定枚举边界，例如尝试创建自定义角色 | AC-03c |
| `401 Unauthorized` | 未登录或会话已过期；前端跳转校园登录并保留原路径或已输入问题 | UC-01、AC-02b、AC-11c |
| `403 Forbidden` | 已登录但角色无权限，或活动组织者尝试修改他人创建的活动，或访客读取非公开条目 | AC-01c、AC-03b、AC-05b、UNF-04、BR-10 |
| `404 Not Found` | 目标资源不存在，或已登录用户请求他人问答会话 ID 时固定返回 404 以防止枚举 | AC-04b、BR-08 |
| `409 Conflict` | 资源状态冲突，例如版本已审结、重复订阅同一活动，或问答提交前遭遇连续并发切版冲突 | UC-09、UC-19、#74 §4.4 |
| `422 Unprocessable Entity` | 业务字段校验失败，例如活动有效期早于开始时间、纠错说明为空或抓取间隔低于 1000 毫秒 | AC-05c、BR-12、C-4 |
| `503 Service Unavailable` | 上游大模型调用超时，或拒答所需有效求助渠道配置缺失且严禁伪造链接 | #74 §4.3、§4.5、§7.1 |

所有错误响应统一返回 `ErrorResponse`，包含 `code`、`message`、`detail` 与 `request_id`。

## 2. 分模块接口总览

### 2.1 `DES-01` 身份认证与访问控制

| 方法与路径 | 所需角色 | 覆盖用例 | 关键行为 |
| --- | --- | --- | --- |
| `GET /api/v1/auth/login` | 匿名 | UC-01、UC-02 | 记录 `redirect_path` 并跳转统一身份认证或本地 Mock OAuth2 |
| `GET /api/v1/auth/callback` | 匿名 | UC-01 | 映射内部 `user_id` 并写会话 Cookie；取消或失败返回 401 且不建会话、不写个人日志 |
| `POST /api/v1/auth/logout` | 已登录 | UC-01 | 吊销 `app_sessions` 并清除 Cookie |
| `GET /api/v1/auth/me` | 已登录 | UC-01 | 返回内部 UUID、显示名与角色列表 |
| `PUT /api/v1/admin/users/{user_id}/roles` | `sys_admin` | UC-03 | 仅允许分配 5 类固定角色，下一次请求立即生效并写 `audit_logs` |
| `GET /api/v1/admin/audit-logs` | `sys_admin` | UC-03、UC-04、UNF-04 | 查询脱敏操作审计日志 |

### 2.2 `DES-02` 与 `DES-03` 知识采集、导入与版本治理

| 方法与路径 | 所需角色 | 覆盖用例 | 关键行为 |
| --- | --- | --- | --- |
| `GET / POST /api/v1/admin/sources` | `kb_admin` | UC-23 | 管理公开网页抓取来源，强制 `request_delay_ms >= 1000` |
| `PATCH /api/v1/admin/sources/{source_id}` | `kb_admin` | UC-23 | 更新采集周期与限速配置 |
| `POST /api/v1/admin/sources/{source_id}/sync` | `kb_admin` | UC-23、UC-24 | 触发单来源增量抓取、指纹去重与海报抽取 |
| `POST /api/v1/admin/imports` | `kb_admin` | UC-07、UC-08 | 批量上传 PDF/Word/HTML/Markdown，按内容哈希去重，单文件失败隔离 |
| `GET /api/v1/admin/imports/{import_id}` | `kb_admin` | UC-07、UC-08 | 查询导入解析状态，无文本层扫描件标为 `needs_manual` |
| `GET /api/v1/admin/reviews/pending` | `kb_admin` | UC-09、UC-24 | 查看首次待审、改址新版与海报待确认队列 |
| `GET /api/v1/admin/entries/{entry_id}/versions/{version_id}` | `kb_admin` | UC-09、UC-24 | 对比当前发布版与待审版差异、查看原图快照、低置信标红字段、原始发布时间 `source_published_at`、切片预览 `chunk_previews` 与差异摘要 `diff_summary` |
| `POST /api/v1/admin/entries/{entry_id}/versions/{version_id}/review` | `kb_admin` | UC-09、UC-24 | 批准时先解析切片并建索引，再事务记录审核留痕并切换 `current_version_id` |
| `POST /api/v1/admin/entries/{entry_id}/versions/{version_id}/retry-index` | `kb_admin` | UC-05、UC-09 | 重试索引失败的版本，重试成功前不暴露为当前可检索版本 |
| `POST /api/v1/admin/entries/{entry_id}/withdraw` | `kb_admin` | UC-10 | 立即移出默认检索并置为 `withdrawn`，保留历史版本供引用查验 |

### 2.3 `DES-04` 公开校园信息只读投影

| 方法与路径 | 所需角色 | 覆盖用例 | 关键行为 |
| --- | --- | --- | --- |
| `GET /api/v1/public/entries` | 匿名 | UC-02 | 仅返回已发布、公开且未过期条目；改址待审时 `confirmed_location` 必为 `null` 并返回 `pending_notice` |
| `GET /api/v1/public/entries/{entry_id}` | 匿名 | UC-02 | 读取单条公开条目投影详情与原公告链接；访问非公开条目返回 403 |
| `GET /api/v1/public/calendar` | 匿名 | ADR-004 | 返回同济官方免登录校历接口缓存的日期类型 |
| `GET /api/v1/health` | 匿名 | DES-10 | 返回应用版本与数据库连通探针结果 `HealthStatusResponse`，供 Docker Compose 与 CI 核验 |

### 2.4 `DES-05` 与 `DES-06` 问答编排、反馈、纠错与咨询

| 方法与路径 | 所需角色 | 覆盖用例 | 关键行为 |
| --- | --- | --- | --- |
| `GET / POST /api/v1/conversations` | 已登录 | UC-04、UC-12、UC-14 | 按时间倒序读取本人会话，或新建清空上下文与筛选的会话 |
| `GET / PATCH / DELETE /api/v1/conversations/{conversation_id}` | 会话本人 | UC-04、UC-14 | 读取详情、设置或清除场景筛选、软删除并写审计；非本人一律 404 |
| `POST /api/v1/conversations/{conversation_id}/turns` | 会话本人 | UC-11、UC-12、UC-13 | 脱敏问题、查证当前有效切片、核验引用且最多补正一次、返回五类互斥结果 |
| `PUT /api/v1/answers/{answer_id}/feedback` | 会话本人 | UC-16 | 幂等写入或修改 `helpful` 布尔值 |
| `POST /api/v1/answers/{answer_id}/corrections` | 会话本人 | UC-06 | 提交非空类型与说明的纠错单，初始状态 `pending` |
| `GET / PATCH /api/v1/admin/corrections[/{correction_id}]` | `kb_admin` | UC-06、Q-6 | 查看队列并记录 `accepted` 或 `rejected`，不自动发布新知识版本 |
| `POST /api/v1/turns/{turn_id}/consultations` | 会话本人 | UC-15 | 拒答后生成人工咨询工单并附相近条目 ID |
| `GET /api/v1/consultations` | 已登录 | UC-15 | 查看本人咨询工单与管理员回复 |
| `PATCH /api/v1/admin/consultations/{ticket_id}` | `kb_admin` | UC-15 | 管理员回复咨询工单 |

### 2.5 `DES-07` 与 `DES-08` 活动服务、质量看板、评测与复核

| 方法与路径 | 所需角色 | 覆盖用例 | 关键行为 |
| --- | --- | --- | --- |
| `GET /api/v1/events`、`GET /api/v1/events/{event_id}` | 匿名或登录 | UC-02、UC-17 | 查询活动、讲座、赛程与外部报名入口 |
| `POST /api/v1/events`、`PUT /api/v1/events/{event_id}` | `organizer` | UC-05 | 校验 `valid_until >= starts_at`、检查本人归属，直接发布并同步条目有效期 |
| `GET /api/v1/venues/{venue_id}/navigation` | 匿名或登录 | UC-18 | 返回地图导航链接；无坐标或地图不可用时 `degraded=true` 并回退地址文字 |
| `POST / DELETE /api/v1/events/{event_id}/subscriptions` | 已登录 | UC-19 | 订阅或取消活动更新与提前 1 天提醒 |
| `GET /api/v1/admin/metrics/quality` | `kb_admin` / `sys_admin` | UC-20 | 查询日/周与分场景质量统计指标 |
| `GET / POST /api/v1/admin/eval/datasets` | `kb_admin` / `sys_admin` | UC-21 | 查询或新建不可变版本评测集 |
| `POST /api/v1/admin/eval/runs`、`GET /api/v1/admin/eval/runs/compare` | `kb_admin` / `sys_admin` | UC-21 | 按检索模式运行离线评测并对比任意两次运行指标 |
| `GET / PATCH /api/v1/admin/moderation[/{moderation_id}]` | `kb_admin` / `sys_admin` | UC-22 | 查看并人工处置被敏感规则拦截的问答轮次 |

### 2.6 `DES-12` 后续增量预留接口（`x-increment: future`）

`GET /api/v1/campus-services/connections`、`GET /api/v1/campus-services/timetable` 与 `GET /api/v1/campus-services/library/seats` 仅定义契约占位，统一返回 `CampusServiceEnvelope`，包含 `status`、`fetched_at`、`official_portal_url` 与业务数据。后端在后续增量中通过只读 `tongji-cli --json` 子进程实现，绝不写入共享知识库或问答日志。

## 3. 问答五类结果与 SSE 流式事件契约

`POST /api/v1/conversations/{conversation_id}/turns` 在 `Accept: text/event-stream` 且 `stream=true` 时按以下顺序推送 SSE 事件，保证前端中途停止生成和引用卡片渲染有确定语义：

1. `event: turn.started`：下发 `turn_id` 与是否触发学工号/手机号脱敏提示 `pii_sanitized_warning`。
2. `event: evidence.retrieved`：下发检索命中的公开来源摘要数量及是否存在改址待核实状态。
3. `event: answer.delta`：流式推送已通过安全初检的文本片段，客户端断开连接时后端中止生成并记录中断。
4. `event: turn.completed`：下发完整的 `TurnAnswerResponse` 终态 JSON，前端以该结构中的 `result_type`、`confirmed_facts`、`unconfirmed_items`、`pending_notices`、`citations` 与 `help_entry_url` 渲染最终可核对卡片。
5. `event: turn.error`：仅在外部模型异常、求助渠道不可用、连续切版冲突、敏感拦截或客户端中断时推送 `TurnErrorEvent`，错误码枚举为 `UPSTREAM_MODEL_TIMEOUT`、`HELP_CHANNEL_UNAVAILABLE`、`VERSION_SWITCH_CONFLICT`、`MODERATION_INTERCEPTED` 与 `SESSION_CANCELLED`。

`result_type` 与第 13 周问答轮次状态图五个终态一一对应：`complete`（完整回答）、`partial_missing`（部分有据其余暂未确认）、`partial_pending_change`（部分有据且地点待核实）、`pending_only`（仅待核实提示与原链接）、`refused`（完全无据且无待核实状态时拒答并给求助入口）。

## 4. 外部服务网关契约（`DES-11`）

| 外部接口 | 协议与用途 | 故障与降级策略 |
| --- | --- | --- |
| 统一身份认证（OAuth2 / CAS） | 登录回调与用户标识映射 | 校方测试环境未获批时切换本地 Mock OAuth2（`D-1`） |
| 大模型与 Embedding API | 改写查询、证据生成、一次引用补正、切片向量化 | 严格超时与单次补正上限；生成失败不写伪造引用；向量化失败入重试队列 |
| 视觉模型 OCR API | 海报图抽取时间、地点、主讲人、主办单位与摘要 | 失败重试后标为抽取失败并保留原图供人工补录（`UC-24`） |
| 同济开放平台校历 API | 免登录查询日期类型 JSON | 本地按月缓存，接口超时回退最近缓存 |
| 地图与消息推送服务 | 坐标跳转链接与活动订阅提醒 | 地图不可用降级显示文本地址；推送失败重试最多 3 次并写日志，不阻塞活动更新（`D-3`、`AC-19c`） |

## 5. 契约校验命令

从仓库根目录运行以下命令校验 OpenAPI 3.1 JSON 语法、内部 `$ref` 完整性与 `operationId` 唯一性：

```bash
python3 - <<'PY'
import json
from pathlib import Path

spec = json.loads(Path("docs/04-设计规约/openapi-v0.1.json").read_text(encoding="utf-8"))
assert spec["openapi"] == "3.1.0"

def resolve(ptr):
    node = spec
    for part in ptr.lstrip("#/").split("/"):
        node = node[part.replace("~1", "/").replace("~0", "~")]
    return node

def walk_refs(obj):
    if isinstance(obj, dict):
        if "$ref" in obj and isinstance(obj["$ref"], str):
            resolve(obj["$ref"])
        for v in obj.values():
            walk_refs(v)
    elif isinstance(obj, list):
        for item in obj:
            walk_refs(item)

walk_refs(spec)
op_ids = []
for path, methods in spec["paths"].items():
    for method, op in methods.items():
        if method in ("get", "post", "put", "patch", "delete"):
            assert op.get("operationId") and op.get("summary") and op.get("tags") and op.get("responses")
            op_ids.append(op["operationId"])
assert len(op_ids) == len(set(op_ids)), "Duplicate operationId found"
enum_vals = spec["components"]["schemas"]["TurnAnswerResponse"]["properties"]["result_type"]["enum"]
assert enum_vals == ["complete", "partial_missing", "partial_pending_change", "pending_only", "refused"]
print(f"OpenAPI 3.1 OK: {len(spec['paths'])} paths, {len(op_ids)} operations, 0 broken refs.")
PY
git diff --check
```

## 6. 评审记录

| 日期 | 评审人 | 结论 | 意见 |
| --- | --- | --- | --- |
|  |  |  |  |

## 7. 变更记录

| 版本 | 日期 | 内容 | 依据 |
| --- | --- | --- | --- |
| v0.1 草稿 | 2026-12-16 | 初建 OpenAPI 3.1.0 机器可读契约与接口说明文档，覆盖 `DES-01` 至 `DES-08` 全部业务路由、`DES-12` 预留路由、SSE 事件流与 401/403/404 错误边界 | SRS v1.0、需求分析规约 v1.0、第 6 课课件 |
| v0.1.1 草稿 | 2026-12-25 | 补充 `GET /api/v1/health` 探针、`EntryVersionDetail` 的 `source_published_at`、`chunk_previews` 与 `diff_summary` 字段，以及问答接口 `409`、`503` 与 `TurnErrorEvent` 契约 | PR #74 §7.1 评审结论、Issue #79 |

## 8. AI 使用声明

- 工具与用途：由 Antigravity（Gemini 4）依据 `SRS v1.0` 全部 24 条功能用例与《需求分析规约 v1.0》起草 `openapi-v0.1.json` 与本契约说明文档，并执行 Python OpenAPI `$ref` 和操作唯一性脚本校验。未修改 SRS 基线。
- 人工审定人：待团队评审签字。
- 边界说明：本契约为概要设计草稿，接口字段与流式事件协议须经团队评审签字后定稿，不代表后端代码已实现。
