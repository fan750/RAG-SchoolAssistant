export const title = "知识条目状态图";

const labels = {
  FirstReview: "首次待审",
  Published: "已发布",
  ChangePending: "变更待核实",
  Expired: "已过期",
  Withdrawn: "已下架",
};

export const state = ({ phase }) => labels[phase];
export function step(action, from) {
  const names = {
    PublishReviewedVersion: from.phase === "FirstReview"
      ? "审核通过并发布 / 进入检索"
      : "审核发布新版 / 切换当前版本",
    DiscoverChangedContent: "同 URL 内容变更 / 保存待审新版",
    Expire: "到期且日任务运行 / 排除默认检索",
    Withdraw: "管理员下架 / 立即排除检索",
    ObserveSameContent: "内容未变或重复待审内容 / 沿用版本",
    CollectionFailed: "采集失败 / 任务记录异常，条目保持",
    ExtractionFailedOrManualFill: "抽取失败或人工补录 / 版本待审核",
    PublicationFailed: "发布未完成 / 保持待审",
    ArchiveWait: "保留记录 / 等待后续处置",
  };
  return names[action];
}
