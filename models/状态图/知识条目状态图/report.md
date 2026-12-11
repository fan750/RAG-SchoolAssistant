# KnowledgeEntry

2026-12-10 定稿复核：TLC 1.7.4 / Java 25，检查结果与 2026-12-02 一致。TLC reached 16 states and 43 steps. The chart draws 5 states and 7 arrows. The chart does not draw 28 steps that stay in one chart state.

## Rules that hold

TypeOK, OnlyApprovedIndexed, OnlyCurrentIndexed, NoPendingVersionIndexed, FirstReviewIsInvisible, PendingChangeHasNoLocation, PublicFactsHavePublishedEvidence, PublishedVersionIsUniqueAndLatest, RemovedContentIsNotDefaultEvidence, ExpiredOrWithdrawnHasNotice, AllVersionsAndSnapshotsRetained, EveryApprovalHasReviewRecord, NoDeadlock

## 第 5 课点评核对

- **可达性**：`FirstReview` 由 `Init` 进入；`Published` 由审核发布进入；`ChangePending` 由已发布条目的同 URL 内容变更进入；`Expired` 由已发布或变更待核实条目到期进入；`Withdrawn` 由两者管理员下架进入。5 个投影状态均可达，没有不可达状态。
- **死锁**：`NoDeadlock` 通过。已过期和已下架状态由 `ArchiveWait` 自环保持记录，其余状态至少有一个启用动作。
- **管理员退回待审新版**：模型没有 `RejectPendingVersion` 动作。`ChangePending` 只能经审核发布、到期或管理员下架离开；旧地点不会自动恢复为可确认值。建模指南将该规则留作待定项，模型不补造。
- **AC-10b 显式历史查询**：`Expire` / `Withdraw` 清空默认检索候选并保留 `notice`，`ExpiredOrWithdrawnHasNotice` 与 `AllVersionsAndSnapshotsRetained` 通过。显式历史查询的提示文案属于读取侧，由 AC-10b、AC-13c 约束，不在状态迁移模型中。

## 检查边界

一个 URL、三个顺序版本。图投影中隐藏了 28 条状态保持步骤，未隐藏跨状态迁移。无死锁不代表最终一定发布或任务一定及时执行。详细边界及六种故障的敏感性检查见 `docs/03-需求分析/知识条目状态图-v1.0.md`。`tlc.out` 中的本机绝对路径已替换为 `<TEMP>` 和仓库相对路径。

## AI 使用声明

模型 v0.1 由 Codex 辅助起草，检查结果由 pstack statechart / TLC 生成；v1.0 由 Claude Code 依据第 5 课点评补充 `ExpiredOrWithdrawnHasNotice` 不变量与退回规则边界说明，并由 TLC 1.7.4 / Java 25 复核。人工审定：范羽（2026-12-10）；评审以对应 PR Review 为准，检查不等于实现验收。
