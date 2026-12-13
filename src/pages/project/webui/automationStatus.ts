import type { AutomationRun, AutomationUsage } from "@/api/automation";
import type { Tone } from "@/components/ui/primitives";

type StatusTag = { label: string; tone: Tone };
const ended = new Set(["completed", "failed", "cancelled", "rejected"]);
const labels: Record<string, string> = {
  queued: "排队中", running: "执行中", waiting_approval: "等待人工审批",
  completed: "流程完成（非测试结论）", failed: "运行失败", cancelled: "已取消", rejected: "已驳回",
};

export const isAutomationTerminal = (status: string) => ended.has(status);

export function automationVerdict(finalStatus: unknown): StatusTag {
  switch (finalStatus) {
    case "PASS": return { label: "PASS · 通过", tone: "green" };
    case "FAIL": return { label: "FAIL · 失败", tone: "red" };
    case "BLOCKED": return { label: "BLOCKED · 阻断", tone: "amber" };
    case "INCONCLUSIVE": return { label: "INCONCLUSIVE · 无法判定", tone: "amber" };
    default: return { label: finalStatus == null || finalStatus === "" ? "结论缺失 · 不可视为通过" : "结论未知 · 不可视为通过", tone: "amber" };
  }
}

export function automationStatus(run: Pick<AutomationRun, "status" | "output">) {
  return {
    lifecycle: {
      label: labels[run.status] ?? `未知运行状态：${run.status}`,
      tone: (["failed", "rejected"].includes(run.status) ? "red" : ended.has(run.status) ? "gray" : "blue") as Tone,
    },
    verdict: automationVerdict(run.output?.finalStatus),
  };
}

export function tokenCount(value: unknown): string {
  return typeof value === "number" && Number.isSafeInteger(value) && value >= 0 ? String(value) : "未知";
}

export function automationUsage(usage?: AutomationUsage | null): string {
  const input = tokenCount(usage?.inputTokens), output = tokenCount(usage?.outputTokens);
  const total = input === "未知" || output === "未知" ? "未知" : tokenCount(Number(input) + Number(output));
  return `Token 输入 ${input} / 输出 ${output} / 合计 ${total} · 模型调用 ${tokenCount(usage?.calls)}`;
}
