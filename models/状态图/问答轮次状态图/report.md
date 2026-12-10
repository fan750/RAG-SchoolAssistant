# QATurn

2026-12-10 定稿复核：TLC 1.7.4 / Java 25，检查结果与 2026-12-02 一致。TLC reached 43 states and 62 steps. The chart draws 9 states and 10 arrows. The chart does not draw 16 steps that stay in one chart state.

## Rules that hold

TypeOK, FinalFactsHaveCitations, NoLocationDuringPending, OnlyOneCorrection, NoPrematureFacts, RefuseExactlyWhenNothingKnown, RefusalHasHelp, PendingPromptIsNotRefusal, KnownFactsArePreserved, RepairFailureWithoutPendingRefuses, OutcomeMatchesFacts, NoDeadlock

## 第 5 课点评核对

- **可达性**：检索并逐项查证由 `Init` 进入；校验草稿与引用由存在有效证据进入；补正引用一次由校验存在缺口进入；按最终证据分类由无有效证据、校验通过或补正完成进入；五个终态分别由完整核实、部分核实无待核实、部分核实有待核实、无核实事实有待核实、无核实事实无待核实进入。9 个投影状态均可达，没有不可达状态。
- **死锁**：`NoDeadlock` 通过。`Done` 自环保持已返回结果，其余阶段至少有一个启用动作。
- **UC-11 备选流 7a**：`RepairOnce` 只允许一次补正（`OnlyOneCorrection`），补正后仍无引用支持的事项被剔除。`RepairFailureWithoutPendingRefuses` 与 `RefuseExactlyWhenNothingKnown` 通过：补正后无事实存活且无已知待核实状态时拒绝回答并给求助入口；若存在已知待核实状态，结果为「仅待核实提示与原链接」而非拒答。

## 检查边界

模型覆盖一轮「几点、在哪」提问的有限证据组合，不证明检索召回、引用语义或外部服务最终响应。敏感性检查见 `sensitivity.json`；本次已用更新后的模型重跑四种故障注入，均被捕获。`tlc.out` 中的本机绝对路径已替换为 `<TEMP>` 和仓库相对路径。

## AI 使用声明

模型 v0.1 由 Codex 辅助起草，检查结果由 pstack statechart / TLC 生成；v1.0 由 Claude Code 依据第 5 课点评补充 `RepairFailureWithoutPendingRefuses` 不变量与 7a 边界说明，并由 TLC 1.7.4 / Java 25 复核。人工审定：范羽（2026-12-10）；评审以对应 PR Review 为准，检查不等于实现验收。
