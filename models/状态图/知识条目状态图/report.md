# KnowledgeEntry

TLC reached 16 states and 43 steps. The chart draws 5 states and 7 arrows.
The chart does not draw 28 steps that stay in one chart state.

## Rules that hold
TypeOK, OnlyApprovedIndexed, OnlyCurrentIndexed, NoPendingVersionIndexed, FirstReviewIsInvisible, PendingChangeHasNoLocation, PublicFactsHavePublishedEvidence, PublishedVersionIsUniqueAndLatest, RemovedContentIsNotDefaultEvidence, AllVersionsAndSnapshotsRetained, EveryApprovalHasReviewRecord, NoDeadlock

## 检查边界

一个 URL、三个顺序版本。图投影中隐藏了 28 条状态保持步骤，未隐藏跨状态迁移。无死锁不代表最终一定发布或任务一定及时执行。详细边界及六种故障的敏感性检查见 `docs/03-需求分析/知识条目状态图-v0.1-草稿.md`。

## AI 使用声明

模型由 Codex 辅助起草，本报告检查结果由 pstack statechart / TLC 生成，附加边界说明由 Codex 整理。人工审定人待定，尚未审定；负责人庄子懿，评审以对应 PR Review 为准。
