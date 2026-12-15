import type { UiRunProcess, UiRunProcessStep } from "@/api/types";
import type { Tone } from "@/components/ui/primitives";

export const uiRunActive = (run: UiRunProcess | null) => !!run && ["queued", "running"].includes(run.status);

export function uiRunLabel(run: UiRunProcess | null, starting = false) {
  if (starting) return "正在提交，等待启动确认";
  if (!run) return "尚未开始";
  if (run.status === "queued") return "等待执行槽位";
  if (run.status === "cancelled") return "执行已中断";
  if (run.status === "failed") return "执行异常";
  if (run.status === "completed") return "执行已结束";
  if (run.stage === "browser_start") return "正在启动浏览器";
  if (run.stage === "finalizing") return "正在保存截图与录屏";
  return run.currentStep ? `正在执行第 ${run.currentStep} 步` : "浏览器执行中";
}

export function uiStepLabel(status: UiRunProcessStep["status"]): { label: string; tone: Tone } {
  switch (status) {
    case "running": return { label: "执行中", tone: "blue" };
    case "passed": return { label: "通过", tone: "green" };
    case "failed": return { label: "失败", tone: "red" };
    case "blocked": return { label: "待补全", tone: "amber" };
    case "not_run": return { label: "未执行", tone: "gray" };
    default: return { label: "等待执行", tone: "gray" };
  }
}

export function uiRunProgress(run: UiRunProcess | null) {
  if (!run || run.total <= 0) return 0;
  return Math.min(100, Math.max(0, Math.round(run.completed / run.total * 100)));
}

export function uiRunVerdict(run: UiRunProcess | null): { label: string; tone: Tone } {
  if (!run || uiRunActive(run)) return { label: "尚无执行结论", tone: "gray" };
  if (run.status !== "completed") return { label: "未取得完整结果", tone: "amber" };
  const verdict = run.result?.verdict;
  if (verdict === "通过") return { label: "执行器判定：通过", tone: "green" };
  if (verdict === "失败") return { label: "执行器判定：失败", tone: "red" };
  return { label: verdict ? `执行器判定：${verdict}` : "执行结论缺失", tone: "amber" };
}

export function assertUiRunIdentity(run: UiRunProcess, pid: string, caseId: string, jobId?: string) {
  if (run.projectId !== pid || run.caseId !== caseId || (jobId && run.jobId !== jobId)) {
    throw new Error("执行状态与当前项目或用例不一致，已停止采用该结果");
  }
}
