export const title = "问答轮次状态图";
const phases = { Retrieve: "检索并逐项查证", Validate: "校验草稿与引用", Repair: "补正引用一次", Resolve: "按最终证据分类" };
const results = {
  Complete: "完整回答并附引用",
  Partial: "部分回答，其余暂未确认",
  PartialPending: "部分回答，地点待核实",
  PendingOnly: "仅待核实提示与原链接",
  Refused: "拒答并提供求助入口",
};
export const state = v => v.phase === "Done" ? results[v.result] : phases[v.phase];
export function step(action, from, to) {
  if (action === "RetrieveAndVerify") return to.phase === "Resolve" ? "无有效事实证据" : "存在有效事实证据";
  if (action === "ValidateDraft") return to.phase === "Repair" ? "引用有缺口" : "可用证据均已核实";
  if (action === "ReturnResult") return ({
    Complete: "所问事项均已核实",
    Partial: "部分有据，无待核实状态",
    PartialPending: "部分有据，地点待核实",
    PendingOnly: "无已核实事实，有待核实状态",
    Refused: "无已核实事实，无待核实状态",
  })[to.result];
  return ({ RepairOnce: "保留已核实事实，补正后重验", Done: "结果已返回" })[action];
}
