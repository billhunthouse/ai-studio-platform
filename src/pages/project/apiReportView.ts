import type { ApiReport, ApiReportTrigger, ApiRunResult } from "@/api/types";

/* ---------------- BDD 分组 ---------------- */

export interface BddScenario {
  key: string;
  caseId: string;
  scenario: string;
  verdict: string;
  durationMs?: number;
  attempts?: number;
  /** 仅新版报告 results 行可提供完整证据 */
  result?: ApiRunResult;
}

export interface BddStory {
  key: string;
  story: string;
  scenarios: BddScenario[];
}

export interface BddFeature {
  key: string;
  feature: string;
  stories: BddStory[];
}

const NO_FEATURE = "未分组";
const NO_STORY = "未关联故事";

/** 新版优先 results，旧报告回退 details；两级回退 Feature/Story 标签，保证旧报告也能渲染 */
export function groupBdd(report: Pick<ApiReport, "results" | "details">): BddFeature[] {
  const features = new Map<string, BddFeature>();
  const results = report.results?.length ? report.results : null;

  const push = (row: {
    caseId: string; title: string; verdict: string;
    feature?: string; story?: string; scenario?: string;
    durationMs?: number; attempts?: number; result?: ApiRunResult;
  }, index: number) => {
    const featureName = row.feature?.trim() || NO_FEATURE;
    const storyName = row.story?.trim() || NO_STORY;
    const featureKey = featureName;
    const storyKey = `${featureKey}\u0000${storyName}`;

    let feature = features.get(featureKey);
    if (!feature) {
      feature = { key: featureKey, feature: featureName, stories: [] };
      features.set(featureKey, feature);
    }
    let story = feature.stories.find((s) => s.key === storyKey);
    if (!story) {
      story = { key: storyKey, story: storyName, scenarios: [] };
      feature.stories.push(story);
    }
    story.scenarios.push({
      key: `${row.caseId}#${index}`,
      caseId: row.caseId,
      scenario: row.scenario?.trim() || row.title?.trim() || row.caseId,
      verdict: row.verdict,
      durationMs: row.durationMs,
      attempts: row.attempts,
      result: row.result,
    });
  };

  if (results) {
    results.forEach((r, i) => push({
      caseId: r.caseId,
      title: r.title,
      verdict: r.verdict,
      feature: r.feature || r.module,
      story: r.story || r.relatedApi || r.requirementId,
      scenario: r.scenario,
      durationMs: r.durationMs,
      attempts: r.attempts,
      result: r,
    }, i));
  } else {
    (report.details ?? []).forEach((d, i) => push({
      caseId: d.caseId,
      title: d.title,
      verdict: d.verdict,
      feature: d.feature,
      story: d.story,
      scenario: d.scenario,
      durationMs: d.durationMs,
    }, i));
  }

  return [...features.values()];
}

/* ---------------- 触发方式与耗时 ---------------- */

export type ReportTriggerKey = ApiReportTrigger | "unknown";

export const TRIGGER_LABELS: Record<ReportTriggerKey, string> = {
  case: "用例",
  api: "接口",
  batch: "批量",
  suite: "套件",
  schedule: "定时",
  unknown: "未知",
};

export const TRIGGER_OPTIONS: ReportTriggerKey[] = ["case", "api", "batch", "suite", "schedule", "unknown"];

/** 旧报告无 trigger 字段时按 suiteId 推断，再回退未知 */
export function reportTrigger(report: ApiReport): ReportTriggerKey {
  const key = report.reportTrigger ?? report.trigger;
  return TRIGGER_OPTIONS.find((item) => item === key) ?? (report.suiteId ? "suite" : "unknown");
}

export function reportTimestamp(report: ApiReport): string {
  return report.createdAt ?? report.time ?? "";
}

export function sortReportsDesc(reports: ApiReport[]): ApiReport[] {
  return [...reports].sort((a, b) => reportTimestamp(b).localeCompare(reportTimestamp(a)));
}

export function reportFailed(report: ApiReport): number {
  if (typeof report.failed === "number") return report.failed;
  return Math.max(0, (report.total ?? 0) - (report.passed ?? 0) - (report.skipped ?? 0));
}

export function reportPassRate(report: ApiReport): number | null {
  return report.total > 0 ? (report.passed / report.total) * 100 : null;
}

/** "58s" / "4m12s" / "1h2m" / "320ms" → 毫秒；无法解析返回 null */
export function parseDurationMs(text?: string): number | null {
  if (!text) return null;
  const value = text.trim();
  if (!value) return null;
  const ms = /^(\d+(?:\.\d+)?)ms$/.exec(value);
  if (ms) return Math.round(Number(ms[1]));
  const full = /^(?:(\d+(?:\.\d+)?)h)?(?:(\d+(?:\.\d+)?)m)?(?:(\d+(?:\.\d+)?)s)?$/.exec(value);
  if (!full || (!full[1] && !full[2] && !full[3])) return null;
  return Math.round(
    Number(full[1] ?? 0) * 3_600_000 + Number(full[2] ?? 0) * 60_000 + Number(full[3] ?? 0) * 1_000,
  );
}

export function reportDurationMs(report: ApiReport): number | null {
  return typeof report.durationMs === "number" && Number.isFinite(report.durationMs)
    ? report.durationMs
    : parseDurationMs(report.duration);
}

/* ---------------- KPI ---------------- */

export interface ReportKpis {
  total: number;
  latest: ApiReport | null;
  latestPassRate: number | null;
  latestFailed: number | null;
  latestP95Ms: number | null;
  flakyCount: number;
  newFailureCount: number;
}

export function reportKpis(reports: ApiReport[]): ReportKpis {
  const latest = sortReportsDesc(reports)[0] ?? null;
  return {
    total: reports.length,
    latest,
    latestPassRate: latest ? reportPassRate(latest) : null,
    latestFailed: latest ? reportFailed(latest) : null,
    latestP95Ms: latest?.latency?.p95Ms ?? null,
    flakyCount: latest?.flaky?.length ?? 0,
    newFailureCount: latest?.comparison?.newFailures?.length ?? 0,
  };
}

/* ---------------- 趋势 ---------------- */

export interface TrendPoint {
  id: string;
  name: string;
  at: string;
  passRate: number;
  latencyMs: number | null;
  durationMs: number | null;
}

/** 最近 N 份报告（时间升序，便于从左到右画线）；P95 缺失时用总耗时兜底 */
export function trendPoints(reports: ApiReport[], limit = 20): TrendPoint[] {
  const sorted = [...reports].sort((a, b) => reportTimestamp(a).localeCompare(reportTimestamp(b)));
  return sorted.slice(-limit).map((report) => {
    const durationMs = reportDurationMs(report);
    return {
      id: report.id,
      name: report.name,
      at: reportTimestamp(report),
      passRate: reportPassRate(report) ?? 0,
      latencyMs: report.latency?.p95Ms ?? durationMs,
      durationMs,
    };
  });
}

/* ---------------- 列表筛选 ---------------- */

export interface ReportFilters {
  result: string;
  trigger: string;
  keyword: string;
}

export const EMPTY_REPORT_FILTERS: ReportFilters = { result: "", trigger: "", keyword: "" };

const FILTER_LABELS: Record<string, string> = {
  module: "模块",
  priority: "优先级",
  type: "类型",
  lastVerdict: "最近结果",
  keyword: "关键字",
  relatedApi: "接口",
  requirementId: "需求",
  caseId: "用例",
  caseIds: "用例",
  retries: "重试",
  stopOnFail: "失败即停",
};

function formatFilterValue(value: unknown): string {
  if (Array.isArray(value)) {
    if (value.length === 0) return "";
    return `${value.length} 条`;
  }
  if (value === null || value === undefined) return "";
  if (typeof value === "boolean") return value ? "是" : "否";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}

/** 报告上落的执行筛选条件 → 可读摘要（空值省略） */
export function filterSummary(filter?: Record<string, unknown>): string {
  if (!filter) return "";
  return Object.entries(filter)
    .map(([key, value]) => {
      const text = formatFilterValue(value);
      return text ? `${FILTER_LABELS[key] ?? key} ${text}` : "";
    })
    .filter(Boolean)
    .join(" · ");
}

export function matchReport(report: ApiReport, filters: ReportFilters): boolean {
  if (filters.result && report.result !== filters.result) return false;
  if (filters.trigger && reportTrigger(report) !== filters.trigger) return false;
  if (filters.keyword) {
    const q = filters.keyword.trim().toLowerCase();
    if (q) {
      const haystack = [
        report.name,
        report.operator,
        report.environment?.name,
        report.environment?.baseUrl,
        filterSummary(report.filter),
        ...(report.failures ?? []).flatMap((f) => [f.case, f.error]),
        ...(report.details ?? []).flatMap((d) => [d.caseId, d.title]),
        ...(report.results ?? []).flatMap((r) => [r.caseId, r.title]),
      ].filter(Boolean).join(" ").toLowerCase();
      if (!haystack.includes(q)) return false;
    }
  }
  return true;
}

export function filterReports(reports: ApiReport[], filters: ReportFilters): ApiReport[] {
  return reports.filter((report) => matchReport(report, filters));
}

/* ---------------- 对比徽标 ---------------- */

export interface ComparisonBadge {
  key: "new" | "fixed";
  label: string;
  count: number;
}

/** 新增失败 / 已修复徽标（数量为 0 的不展示） */
export function comparisonBadges(report: ApiReport): ComparisonBadge[] {
  const badges: ComparisonBadge[] = [];
  const newCount = report.comparison?.newFailures?.length ?? 0;
  const fixedCount = report.comparison?.fixed?.length ?? 0;
  if (newCount > 0) badges.push({ key: "new", label: `新增失败 ${newCount}`, count: newCount });
  if (fixedCount > 0) badges.push({ key: "fixed", label: `已修复 ${fixedCount}`, count: fixedCount });
  return badges;
}
