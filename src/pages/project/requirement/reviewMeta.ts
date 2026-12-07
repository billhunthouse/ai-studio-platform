/** 质量评估模块共享的常量与映射，避免 ReviewCard / 子组件 / 弹窗三处重复定义。 */

export const SEVERITY_ORDER = ["blocker", "major", "minor", "suggestion"] as const;

export const SEVERITY_META: Record<string, { label: string; color: "red" | "amber" | "blue" | "gray"; order: number }> = {
  blocker: { label: "阻断", color: "red", order: 0 },
  major: { label: "中危", color: "amber", order: 1 },
  minor: { label: "低危", color: "blue", order: 2 },
  suggestion: { label: "建议", color: "gray", order: 3 },
};

export const SEVERITY_CHIP: Record<string, string> = {
  blocker: "bg-rose-50 text-rose-600",
  major: "bg-amber-50 text-amber-600",
  minor: "bg-brand-50 text-brand-600",
  suggestion: "bg-ink-100 text-ink-500",
};

export function gradeColor(score: number): "green" | "amber" | "red" {
  if (score >= 75) return "green";
  if (score >= 60) return "amber";
  return "red";
}

export function gradeTextClass(score: number): string {
  const c = gradeColor(score);
  return c === "green" ? "text-emerald-600" : c === "amber" ? "text-amber-600" : "text-red-600";
}

/** 后端 verdict 取值："通过" / "有条件通过" / "不通过"（同 ReviewOverviewModal 的 VERDICT_ORDER）。
 *  仅"通过"视为正面；其余及未知值兜底为需补全——宁多给入口也不漏给。 */
export const isPassVerdict = (verdict: string) => verdict === "通过";
