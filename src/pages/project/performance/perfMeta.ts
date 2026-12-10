import type { Tone } from "@/components/ui";
import type { PerfExecutionStatus, PerfSlaResult } from "@/api/types";

export const EXEC_TONE: Record<PerfExecutionStatus, Tone> = {
  排队中: "gray",
  运行中: "blue",
  已完成: "green",
  失败: "red",
  已停止: "amber",
};

export function verdictTone(verdict: PerfSlaResult["verdict"]): Tone {
  if (verdict === "达标") return "green";
  if (verdict === "有风险") return "amber";
  if (verdict === "不达标") return "red";
  return "gray";
}

export const METHOD_OPTS = ["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"]
  .map((m) => ({ value: m, label: m }));

export function pct(value: number): string {
  return `${value.toFixed(2)}%`;
}
