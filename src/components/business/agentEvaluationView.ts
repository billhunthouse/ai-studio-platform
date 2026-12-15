import type { AgentEvalRun } from "@/api/types";

export const AGENT_TERMINAL = new Set(["completed", "failed", "cancelled", "rejected"]);
export const EVAL_LABELS: Record<string, string> = {
  pass: "通过", fail: "失败", inconclusive: "证据不足 / 待评审", blocked: "未满足执行条件", not_applicable: "不适用", not_evaluated: "前置失败 · 未评价", 
  queued: "排队中", running: "执行中", completed: "执行完成", failed: "执行失败", cancelled: "已取消", rejected: "已拒绝",
};
export function evaluationVerdict(run: AgentEvalRun) {
  if (run.status !== "completed") return run.status;
  return run.output.verdict ?? "inconclusive";
}
export function evaluationTone(status: string): "green" | "red" | "amber" | "gray" {
  return status === "pass" ? "green" : ["fail", "failed"].includes(status) ? "red" : ["inconclusive", "blocked"].includes(status) ? "amber" : "gray";
}
export function metricValue(value: number | null | undefined) {
  return typeof value === "number" && Number.isFinite(value) ? String(Math.round(value * 1000) / 1000) : "未测得";
}
