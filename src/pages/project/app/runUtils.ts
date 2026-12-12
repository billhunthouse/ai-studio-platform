import type { AppCase, AppRun } from "@/api/app-types";

export const RESULT_OPTIONS = ["全部结果", "成功", "失败"];
export const KIND_OPTIONS = ["全部类型", "单条", "批次"];

export type ResultTone = "green" | "red" | "amber";

export const resultTone = (v: string): ResultTone => (v === "成功" ? "green" : v === "失败" ? "red" : "amber");

/** 历史执行记录的 duration 可能缺失或为 null，统计时忽略这些记录而不是让页面崩溃。
 *  真机 Maestro 的耗时是小数（如 "10.7s"），正则必须吃小数点，
 *  否则 "10.7s" 会被解析成 7 秒，把平均耗时算错。 */
export const parseSeconds = (v: unknown): number | null => {
  if (typeof v !== "string") return null;
  const m = v.match(/(?:(\d+)m)?(\d+(?:\.\d+)?)s/);
  if (!m) return null;
  const seconds = Number(m[1] ?? 0) * 60 + Number(m[2]);
  return Number.isFinite(seconds) ? Math.round(seconds) : null;
};

export const displayDuration = (v: unknown) => (typeof v === "string" && v.trim() ? v : "—");

export const formatSeconds = (s: number) => (s >= 60 ? `${Math.floor(s / 60)}m${s % 60}s` : `${s}s`);

/**
 * 执行记录与用例的关联：优先用 caseId（startRun 写入）；
 * 早期试运行 / 兼容重跑没有 caseId 时，按流程名回退匹配用例标题
 * （后端以 case.title 作为 flow），让「点用例看历史」不至于全空。
 */
export function runsOfCase(runs: AppRun[], item: AppCase | null): AppRun[] {
  if (!item) return runs;
  return runs.filter((r) => r.caseId === item.id || (!r.caseId && r.flow === item.title));
}

/** 统计范围只跟随「选中用例」，不受搜索框/结果筛选的临时过滤影响。 */
export function runStats(runs: AppRun[]) {
  const passed = runs.filter((r) => r.result === "成功").length;
  const failed = runs.filter((r) => r.result === "失败").length;
  const seconds = runs.map((r) => parseSeconds(r.duration)).filter((s): s is number => s !== null);
  const total = seconds.reduce((s, v) => s + v, 0);
  return {
    total: runs.length,
    passed,
    failed,
    passRate: runs.length ? `${Math.round((passed / runs.length) * 100)}%` : "—",
    avg: seconds.length ? formatSeconds(Math.round(total / seconds.length)) : "—",
    timedCount: seconds.length,
    single: runs.filter((r) => (r.kind ?? "单条") === "单条").length,
    batch: runs.filter((r) => r.kind === "批次").length,
  };
}
