import { useMemo, useState } from "react";
import { apiTestApi, defectsApi } from "@/api";
import type { ApiCapability, ApiReport, ApiRunResult } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { downloadText } from "@/lib/download";
import { Btn, Card, Empty, Input, Modal, Progress, Select, Stat, Table, Tag } from "@/components/ui";
import { ExecutionDetailDrawer } from "./api/ExecutionDetailDrawer";
import { DetailDrawer } from "@/components/business";
import {
  comparisonBadges, EMPTY_REPORT_FILTERS, filterReports, filterSummary, groupBdd, reportDurationMs,
  reportFailed, reportKpis, reportPassRate, reportTrigger, sortReportsDesc, TRIGGER_LABELS,
  TRIGGER_OPTIONS, trendPoints,
} from "./apiReportView";
import type { ReportFilters, TrendPoint } from "./apiReportView";

type TagColor = "green" | "red" | "amber" | "gray" | "blue";

const VERDICT_COLOR: Record<string, TagColor> = {
  通过: "green", 已执行: "blue", 不符: "red", 无法执行: "red", 失败: "red", 跳过: "gray", 不支持: "gray",
};

const RESULT_COLOR: Record<string, TagColor> = {
  成功: "green", 通过: "green", 失败: "red", 不符: "red", 无法执行: "red", 跳过: "gray",
};

const CLUSTER_COLOR: Record<string, TagColor> = {
  鉴权: "amber", 路由: "amber", 请求参数: "blue", 服务端: "red", 网络: "red", 断言: "gray",
};

const EVIDENCE_TABS = [
  { key: "request", label: "请求" },
  { key: "response", label: "响应" },
  { key: "assertions", label: "断言表" },
  { key: "log", label: "执行日志" },
  { key: "trace", label: "追溯" },
] as const;

type EvidenceTab = (typeof EVIDENCE_TABS)[number]["key"];

function formatMs(ms?: number | null): string {
  if (ms === null || ms === undefined || !Number.isFinite(ms)) return "-";
  if (ms >= 10_000) return `${(ms / 1000).toFixed(0)}s`;
  if (ms >= 1_000) return `${(ms / 1000).toFixed(1)}s`;
  return `${Math.round(ms)}ms`;
}

function axisMs(ms: number): string {
  return ms >= 1_000 ? `${Math.round(ms / 1000)}s` : `${Math.round(ms)}ms`;
}

function shortAt(at: string): string {
  return at ? at.slice(0, 16).replace("T", " ") : "";
}

function stringify(value: unknown): string {
  if (value === null || value === undefined) return "";
  if (typeof value === "string") return value;
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return String(value);
  }
}

/** 双折线：左轴通过率 %，右轴 P95/总耗时 ms（无第三方依赖） */
function TrendChart({ points }: { points: TrendPoint[] }) {
  const W = 760;
  const H = 170;
  const LEFT = 38;
  const RIGHT = 48;
  const TOP = 14;
  const BOTTOM = 26;
  const innerW = W - LEFT - RIGHT;
  const innerH = H - TOP - BOTTOM;
  const latencies = points.map((p) => p.latencyMs).filter((v): v is number => typeof v === "number" && Number.isFinite(v));
  const maxMs = latencies.length > 0 ? Math.max(...latencies, 1) : 1;
  const x = (i: number) => LEFT + (points.length <= 1 ? 0 : (i * innerW) / (points.length - 1));
  const yPass = (v: number) => TOP + (1 - Math.max(0, Math.min(100, v)) / 100) * innerH;
  const yMs = (v: number) => TOP + (1 - Math.max(0, Math.min(maxMs, v)) / maxMs) * innerH;

  const linePath = (pick: (p: TrendPoint) => number | null, y: (v: number) => number) => {
    let d = "";
    let started = false;
    points.forEach((p, i) => {
      const value = pick(p);
      if (value === null || !Number.isFinite(value)) {
        started = false;
        return;
      }
      d += `${started ? "L" : "M"} ${x(i).toFixed(1)} ${y(value).toFixed(1)} `;
      started = true;
    });
    return d.trim();
  };

  const passPath = linePath((p) => p.passRate, yPass);
  const latencyPath = linePath((p) => p.latencyMs, yMs);

  return (
    <>
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label="报告通过率与耗时趋势">
        {[0, 25, 50, 75, 100].map((v) => {
          const y = yPass(v);
          return (
            <g key={v}>
              <line x1={LEFT} x2={W - RIGHT} y1={y} y2={y} stroke="#eef2f7" strokeWidth={1} />
              <text x={2} y={y + 3} fontSize={8} fill="#94a3b8">{v}</text>
            </g>
          );
        })}
        <text x={W - RIGHT + 6} y={TOP + 3} fontSize={8} fill="#b45309">{axisMs(maxMs)}</text>
        <text x={W - RIGHT + 6} y={TOP + innerH / 2 + 3} fontSize={8} fill="#b45309">{axisMs(maxMs / 2)}</text>
        <text x={W - RIGHT + 6} y={TOP + innerH + 3} fontSize={8} fill="#b45309">0</text>

        {latencyPath && <path d={latencyPath} fill="none" stroke="#f59e0b" strokeWidth={1.4} />}
        {passPath && <path d={passPath} fill="none" stroke="#4f46e5" strokeWidth={1.8} />}

        {points.map((p, i) => (
          <circle key={`${p.id}-pass`} cx={x(i)} cy={yPass(p.passRate)} r={2.3} fill="#4f46e5">
            <title>{`${p.name}\n${shortAt(p.at)} · 通过率 ${Math.round(p.passRate)}%`}</title>
          </circle>
        ))}
        {points.map((p, i) => (p.latencyMs === null ? null : (
          <circle key={`${p.id}-ms`} cx={x(i)} cy={yMs(p.latencyMs)} r={2.1} fill="#f59e0b">
            <title>{`${p.name}\n${shortAt(p.at)} · 耗时 ${formatMs(p.latencyMs)}`}</title>
          </circle>
        )))}
      </svg>
      <div className="mt-1 flex flex-wrap items-center justify-between gap-2 text-[10px] text-ink-400">
        <span className="flex items-center gap-3">
          <span className="flex items-center gap-1"><span className="h-1.5 w-3 rounded bg-brand-500" /> 通过率 %</span>
          <span className="flex items-center gap-1"><span className="h-1.5 w-3 rounded bg-amber-500" /> P95 / 耗时 ms</span>
        </span>
        <span>{shortAt(points[0]?.at ?? "")} → {shortAt(points[points.length - 1]?.at ?? "")}</span>
      </div>
    </>
  );
}

const TYPES = ["全部类型", "单用例", "场景", "套件"];
const STATUSES = ["全部状态", "通过", "失败", "错误", "已停止", "执行中", "待执行"];
const TRIGGERS = ["全部触发", "手动", "计划任务", "API 调用", "Jenkins", "CI/CD"];
const STATUS_TONE: Record<string, "green" | "red" | "amber" | "gray" | "blue"> = {
  通过: "green", 失败: "red", 错误: "red", 已停止: "gray", 执行中: "blue", 待执行: "amber",
};

export function ApiReports() {
  const [executionType, setExecutionType] = useState("全部类型");
  const [status, setStatus] = useState("全部状态");
  const [trigger, setTrigger] = useState("全部触发");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");

  const { toast, projectId } = useApp();
  const { data, reload } = useAsync(() => apiTestApi.reports({
    executionType: executionType === "全部类型" ? undefined : executionType,
    status: status === "全部状态" ? undefined : status,
    trigger: trigger === "全部触发" ? undefined : trigger,
    from: from || undefined, to: to || undefined,
  }), [executionType, status, trigger, from, to, projectId], [] as ApiReport[]);
  const [tree, setTree] = useState(false);
  const [checked, setChecked] = useState<Set<string>>(new Set());
  const { data: capabilities } = useAsync<ApiCapability | null>(
    () => apiTestApi.capabilities().catch(() => null), [], null);
  const [filters, setFilters] = useState<ReportFilters>(EMPTY_REPORT_FILTERS);
  const [detail, setDetail] = useState<ApiReport | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [analyzing, setAnalyzing] = useState(false);
  const [evidence, setEvidence] = useState<ApiRunResult | null>(null);
  const [evidenceTab, setEvidenceTab] = useState<EvidenceTab>("request");

  const sorted = useMemo(() => sortReportsDesc(data), [data]);
  const kpis = useMemo(() => reportKpis(data), [data]);
  const trend = useMemo(() => trendPoints(data, 20), [data]);
  const filtered = useMemo(() => filterReports(sorted, filters), [sorted, filters]);
  const resultOptions = useMemo(() => ["", ...new Set(data.map((r) => r.result).filter(Boolean))], [data]);

  const openReport = async (row: ApiReport, showTree = true) => {
    setTree(showTree);
    setDetail(row);
    setEvidence(null);
    setDetailLoading(true);
    try {
      const full = await apiTestApi.report(row.id);
      setDetail((current) => current?.id === row.id ? { ...row, ...full, trigger: row.trigger } : current);
    } catch (err) {
      toast(err instanceof Error ? err.message : "报告详情加载失败");
    } finally {
      setDetailLoading(false);
    }
  };

  const closeDetail = () => {
    setDetail(null);
    setEvidence(null);
  };

  const openEvidence = (result: ApiRunResult) => {
    setEvidence(result);
    setEvidenceTab("request");
  };

  const exportJson = (report: ApiReport, withResults = false) => {
    downloadText(`${report.name}.json`, JSON.stringify(report, null, 2), "application/json");
    toast(withResults ? "报告（含证据）已导出" : "报告已导出");
  };

  const exportJunit = async (report: ApiReport) => {
    try {
      await apiTestApi.downloadJunit(report.id, `${report.name}.xml`);
      toast("JUnit 已导出");
    } catch (err) {
      toast(err instanceof Error ? err.message : "JUnit 导出失败");
    }
  };

  const [allureHtml, setAllureHtml] = useState("");
  const openAllure = async (report: ApiReport) => {
    try {
      const html = await (await apiTestApi.allureHtml(report.id)).text();
      if (!html.toLowerCase().includes("<html")) throw new Error("Allure 报告内容无效");
      setAllureHtml(html);
    } catch (err) {
      toast(err instanceof Error ? err.message : "Allure 打开失败");
    }
  };

  /** 生成 Allure 产物：CLI 缺失时如实提示，不假装成功 */
  const buildAllure = async (report: ApiReport) => {
    try {
      const res = await apiTestApi.buildAllure(report.id);
      if (res.ok) {
        toast(`Allure 报告已生成（${res.written} 条用例，${((res.sizeBytes ?? 0) / 1024 / 1024).toFixed(2)} MB）`);
        reload();
        setDetail((current) => current?.id === report.id ? { ...current, allure: res } : current);
        await openAllure(report);
      } else if (res.cliMissing) {
        toast(res.message ?? "未找到 allure 命令行，结果目录已生成");
      } else {
        toast(`Allure 生成失败：${res.message ?? "未知原因"}`);
      }
    } catch (err) {
      toast(err instanceof Error ? err.message : "Allure 生成失败");
    }
  };

  /** 针对单条失败补充提单（地基二：生成草稿，人工确认后转正；自动草稿在套件执行时已生成） */
  const fileDraft = async (report: ApiReport, caseName: string, error: string) => {
    try {
      await defectsApi.createDraft({ title: `${caseName} 执行失败`, detail: error, caseId: "" });
      toast("已生成缺陷草稿，请到「缺陷管理 → 待确认草稿」确认");
    } catch (err) {
      toast(err instanceof Error ? err.message : "提单失败");
    }
  };

  /** 人工改判业务归因（三分法）：以人工结论覆盖默认映射，技术类别不变 */
  const retriage = async (report: ApiReport, index: number, triage: string) => {
    try {
      const updated = await apiTestApi.retriage(report.id, index, triage);
      setDetail((current) => (current && current.id === report.id
        ? { ...current, failures: updated.failures, details: updated.details ?? current.details }
        : current));
      toast(`已改判为「${triage}」`);
    } catch (err) {
      toast(err instanceof Error ? err.message : "改判失败");
    }
  };

  /** 生成/重新生成 AI 归因；结果回写到当前抽屉（模型不可用时规则聚类照常展示） */
  const runAnalysis = async (reportId: string, refresh = false) => {
    setAnalyzing(true);
    try {
      const analysis = await apiTestApi.aiAnalysis(reportId, refresh);
      setDetail((current) => (current && current.id === reportId ? { ...current, aiAnalysis: analysis } : current));
      if (analysis.status === "unavailable") toast(`归因分析暂不可用：${analysis.reason}`);
    } catch (err) {
      toast(err instanceof Error ? err.message : "归因分析失败");
    } finally {
      setAnalyzing(false);
    }
  };

  const toggle = (id: string) => {
    const next = new Set(checked);
    if (next.has(id)) next.delete(id); else next.add(id);
    setChecked(next);
  };

  const batchRemove = async () => {
    if (checked.size === 0 || !window.confirm(`确定删除选中的 ${checked.size} 条执行记录？`)) return;
    try {
      const result = await apiTestApi.batchDeleteReports(Array.from(checked));
      toast(`已删除 ${result.deleted} 条执行记录`);
      setChecked(new Set());
      reload();
    } catch (e) {
      toast(e instanceof Error ? e.message : "批量删除失败");
    }
  };

  const detailRate = detail ? reportPassRate(detail) : null;
  const detailBdd = detail ? groupBdd(detail) : [];
  const allureFooter = detail ? (
    detail.allure?.ok ? (
      <>
        <Btn v="ghost" onClick={() => void openAllure(detail)}>打开 Allure</Btn>
        <Btn v="ghost" onClick={() => void apiTestApi.downloadAllure(detail.id).catch((err) => toast(err.message))}>下载 Allure</Btn>
      </>
    ) : <Btn v="ghost" onClick={() => void buildAllure(detail)}>生成 Allure</Btn>
  ) : null;

  return (
    <div className="space-y-4">
      {/* 框架能力自检：环境/凭据/落库校验/执行器/断言/报告/JUnit */}
      {capabilities && (
        <Card
          title="框架能力自检"
          extra={(
            <div className="flex items-center gap-2">
              {capabilities.note && <span className="max-w-[420px] truncate text-[10px] text-ink-400" title={capabilities.note}>{capabilities.note}</span>}
              <Tag t={capabilities.ready ? "就绪" : "未就绪"} c={capabilities.ready ? "green" : "red"} />
            </div>
          )}
        >
          <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-4">
            {capabilities.items.map((item) => (
              <div key={item.key}
                className={`rounded-lg border px-3 py-2.5 ${item.ok ? "border-emerald-100 bg-emerald-50/40" : "border-rose-100 bg-rose-50/40"}`}>
                <div className="flex items-center gap-2">
                  <span className={`h-1.5 w-1.5 rounded-full ${item.ok ? "bg-emerald-500" : "bg-rose-500"}`} />
                  <span className="text-[12px] font-medium text-ink-800">{item.label}</span>
                  <span className="flex-1" />
                  <span className={`text-[10px] font-medium ${item.ok ? "text-emerald-700" : "text-rose-700"}`}>
                    {item.ok ? "通过" : "缺失"}
                  </span>
                </div>
                <div className="mt-1 line-clamp-2 text-[10px] leading-4 text-ink-500" title={item.detail}>{item.detail}</div>
              </div>
            ))}
          </div>
        </Card>
      )}

      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        <Stat label="报告数" value={kpis.total}
          tip="口径：当前项目执行报告总数。每执行一次批量/套件/单用例生成一份。" />
        <Stat label="最近通过率" value={kpis.latestPassRate !== null ? `${Math.round(kpis.latestPassRate)}%` : "-"}
          tip="口径：最近一份报告的 通过条数 ÷ 执行总条数。仅反映最近一次执行。" />
        <Stat label="失败数（最近）" value={kpis.latestFailed ?? "-"}
          tip="口径：最近一份报告的失败条数（含不符/无法执行）；缺失时按 总数-通过 兜底。" />
        <Stat label="P95 耗时（最近）" value={formatMs(kpis.latestP95Ms)}
          tip="口径：最近一份报告中用例耗时的 P95；旧报告无延迟统计时显示 -。" />
        <Stat label="抖动用例（最近）" value={kpis.flakyCount}
          tip="口径：最近一份报告标记的抖动（同一用例结论不稳定）用例数。" />
        <Stat label="新增失败（最近）" value={kpis.newFailureCount}
          tip="口径：最近一份报告对比上一次执行新增的失败用例数。" />
      </div>

      <Card title="执行趋势" extra={<span className="text-[10px] text-ink-400">最近 {trend.length} 份 · 通过率 / P95 耗时</span>}>
        {trend.length < 2
          ? <Empty text="趋势需要至少 2 份报告：运行批量/套件/接口用例后会生成执行报告" />
          : <TrendChart points={trend} />}
      </Card>

      <Card title="执行报告" extra={<span className="text-[10px] text-ink-400">{filtered.length} / {sorted.length} 份</span>}>
        <div className="mb-4 flex flex-wrap items-center gap-2">
          <Select opts={TYPES} value={executionType} onChange={(e) => setExecutionType(e.target.value)} />
          <Select opts={STATUSES} value={status} onChange={(e) => setStatus(e.target.value)} />
          <Select opts={TRIGGERS} value={trigger} onChange={(e) => setTrigger(e.target.value)} />
          <Input type="date" className="h-9 w-36 text-[11px]" value={from} onChange={(e) => setFrom(e.target.value)} aria-label="开始日期" />
          <span className="text-[10px] text-ink-400">至</span>
          <Input type="date" className="h-9 w-36 text-[11px]" value={to} onChange={(e) => setTo(e.target.value)} aria-label="结束日期" />
          {checked.size > 0 && <Btn v="danger" size="sm" onClick={() => void batchRemove()}>批量删除（{checked.size}）</Btn>}
          <Select className="h-8 text-[12px]" value={filters.result}
            opts={resultOptions.map((r) => ({ value: r, label: r || "全部结果" }))}
            onChange={(e) => setFilters({ ...filters, result: e.target.value })} aria-label="按结果筛选" />
          <Select className="h-8 text-[12px]" value={filters.trigger}
            opts={[{ value: "", label: "全部触发方式" }, ...TRIGGER_OPTIONS.map((t) => ({ value: t, label: TRIGGER_LABELS[t] }))]}
            onChange={(e) => setFilters({ ...filters, trigger: e.target.value })} aria-label="按触发方式筛选" />
          <Input className="h-8 w-64 text-[12px]" placeholder="关键字：报告 / 操作人 / 环境 / 失败用例"
            value={filters.keyword} onChange={(e) => setFilters({ ...filters, keyword: e.target.value })} />
          <Btn v="ghost" size="sm" onClick={() => { setFilters(EMPTY_REPORT_FILTERS); setExecutionType(TYPES[0]); setStatus(STATUSES[0]); setTrigger(TRIGGERS[0]); setFrom(""); setTo(""); setChecked(new Set()); }}>清除</Btn>
        </div>

        <Table
          cols={["", "报告", "类型", "状态", "触发", "通过率", "失败", "跳过", "耗时", "执行时间", "结果"]}
          rows={filtered.map((r) => {
            const rate = reportPassRate(r);
            const badges = comparisonBadges(r);
            return [
              <input key="pick" type="checkbox" aria-label={`选择 ${r.name}`} checked={checked.has(r.id)}
                onClick={(e) => e.stopPropagation()} onChange={() => toggle(r.id)} />,
              <div key="name" className="min-w-0">
                <div className="max-w-[320px] truncate font-medium text-ink-800" title={r.name}>{r.name}</div>
                {(badges.length > 0 || (r.flaky?.length ?? 0) > 0) && (
                  <div className="mt-1 flex flex-wrap gap-1">
                    {badges.map((b) => <Tag key={b.key} t={b.label} c={b.key === "new" ? "red" : "green"} dot={false} />)}
                    {(r.flaky?.length ?? 0) > 0 && <Tag t={`抖动 ${r.flaky!.length}`} c="amber" dot={false} />}
                  </div>
                )}
              </div>,
              <Tag key="type" t={r.executionType ?? "套件"} c="gray" dot={false} />,
              <Tag key="status" t={r.status ?? r.result} c={STATUS_TONE[r.status ?? ""] ?? "gray"} dot={false} />,
              <Tag key="trigger" t={TRIGGER_LABELS[reportTrigger(r)]} c="gray" dot={false} />,
              <span key="rate" className="tabular-nums text-ink-700">
                {rate !== null ? `${Math.round(rate)}%` : "-"}
                <span className="ml-1 text-[10px] text-ink-400">{r.passed}/{r.total}</span>
              </span>,
              <span key="failed" className="tabular-nums text-ink-700">{reportFailed(r)}</span>,
              <span key="skipped" className="tabular-nums text-ink-500">{r.skipped ?? 0}</span>,
              <span key="duration" className="tabular-nums text-ink-600">{r.duration || formatMs(reportDurationMs(r))}</span>,
              <span key="time" className="text-[11px] text-ink-500">{r.createdAt ?? r.time}</span>,
              <Tag key="result" t={r.result} c={RESULT_COLOR[r.result] ?? "gray"} dot={false} />,
            ];
          })}
          empty="暂无执行报告"
          emptyGuide={{
            title: "还没有执行报告",
            description: "在「接口用例」勾选用例运行，或在「套件与定时任务」执行套件后，会在这里生成可追溯的报告。",
          }}
          onRowClick={(i) => void openReport(filtered[i])}
          actions={(i) => {
            const report = filtered[i];
            return (
              <>
                <Btn v="ghost" size="sm" onClick={() => void openReport(report)}>查看</Btn>
                <Btn v="ghost" size="sm" onClick={() => void openReport(report, false)}>BDD 视图</Btn>
                {report.allure?.ok ? (
                  <Btn v="ghost" size="sm" onClick={() => void openAllure(report)}>Allure</Btn>
                ) : <Btn v="ghost" size="sm" onClick={() => void buildAllure(report)}>生成 Allure</Btn>}
                <Btn v="ghost" size="sm" onClick={() => exportJson(report)}>导出JSON</Btn>
                <Btn v="ghost" size="sm" onClick={() => void exportJunit(report)}>导出JUnit</Btn>
              </>
            );
          }}
        />
      </Card>

      <ExecutionDetailDrawer
        report={detail} open={!!detail && tree} onClose={closeDetail}
        analyzing={analyzing} onAnalyze={(id, refresh) => void runAnalysis(id, refresh)}
        onRetriage={(report, index, triage) => void retriage(report, index, triage)}
        onFileDraft={(report, caseName, error) => void fileDraft(report, caseName, error)}
        extraFooter={allureFooter}
      />

      <DetailDrawer
        open={!!detail && !tree}
        title={detail ? `执行报告 · ${detail.name}` : ""}
        onClose={closeDetail}
        width="w-[780px]"
        fields={detail ? [
          { label: "触发方式", value: TRIGGER_LABELS[reportTrigger(detail)] },
          { label: "操作人", value: detail.operator || "-" },
          { label: "环境", value: [detail.environment?.name, detail.environment?.baseUrl].filter(Boolean).join(" · ") || "-" },
          { label: "筛选条件", value: filterSummary(detail.filter) || "-" },
          { label: "通过 / 总数", value: `${detail.passed} / ${detail.total}` },
          { label: "失败 / 跳过", value: `${reportFailed(detail)} / ${detail.skipped ?? 0}` },
          { label: "断言通过", value: detail.assertions ? `${detail.assertions.passed}/${detail.assertions.total}` : "-" },
          { label: "P95 耗时", value: formatMs(detail.latency?.p95Ms) },
          { label: "耗时", value: detail.duration || formatMs(detail.durationMs) },
          { label: "执行时间", value: detail.createdAt ?? detail.time },
          { label: "结果", value: <Tag t={detail.result} c={RESULT_COLOR[detail.result] ?? "gray"} dot={false} /> },
        ] : []}
        footer={detail ? (
          <>
            {allureFooter}
            <Btn v="ghost" onClick={() => exportJson(detail, true)}>导出报告</Btn>
            <Btn v="ghost" onClick={() => void exportJunit(detail)}>导出 JUnit</Btn>
          </>
        ) : undefined}
      >
        {detail && (
          <div className="space-y-5">
            <div>
              <div className="mb-1 flex items-center justify-between text-xs text-ink-500">
                <span>通过率</span>
                <span>{detailRate !== null ? `${Math.round(detailRate)}%` : "-"}</span>
              </div>
              <Progress value={detailRate !== null ? Math.round(detailRate) : 0} />
              <div className="mt-1 text-[11px] text-ink-500">
                {detail.passed} 通过 · {reportFailed(detail)} 失败 · {detail.skipped ?? 0} 跳过
                {detail.assertions ? ` · 断言 ${detail.assertions.passed}/${detail.assertions.total}` : ""}
              </div>
              {detailLoading && <div className="mt-1 text-[10px] text-ink-400">正在加载完整执行证据…</div>}
            </div>

            {detail.comparison && (
              <div>
                <div className="mb-2 text-xs font-medium">与上次执行对比</div>
                <div className="flex flex-wrap gap-1.5">
                  {(detail.comparison.newFailures?.length ?? 0) > 0
                    ? <Tag t={`新增失败 ${detail.comparison.newFailures.length}`} c="red" dot={false} />
                    : <Tag t="无新增失败" c="green" dot={false} />}
                  {(detail.comparison.fixed?.length ?? 0) > 0
                    ? <Tag t={`已修复 ${detail.comparison.fixed.length}`} c="green" dot={false} />
                    : <Tag t="无已修复" c="gray" dot={false} />}
                </div>
                {detail.comparison.newFailures?.length > 0 && (
                  <div className="mt-1 text-[11px] text-rose-600">
                    新增：{detail.comparison.newFailures.map((f) => f.title).join("、")}
                  </div>
                )}
                {detail.comparison.fixed?.length > 0 && (
                  <div className="mt-0.5 text-[11px] text-emerald-600">
                    修复：{detail.comparison.fixed.map((f) => f.title).join("、")}
                  </div>
                )}
              </div>
            )}

            {(detail.flaky?.length ?? 0) > 0 && (
              <div>
                <div className="mb-2 text-xs font-medium">抖动用例</div>
                <div className="space-y-1">
                  {detail.flaky!.map((f) => (
                    <div key={f.caseId} className="flex flex-wrap items-center gap-1.5 text-[11px]">
                      <span className="font-mono text-[10px] text-ink-400">{f.caseId}</span>
                      <span className="text-ink-700">{f.title}</span>
                      <span className="flex flex-wrap gap-1">
                        {f.verdicts.map((v, i) => <Tag key={`${v}-${i}`} t={v} c={VERDICT_COLOR[v] ?? "gray"} dot={false} />)}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}

            <div>
              <div className="mb-2 flex items-center justify-between">
                <div className="text-xs font-medium">用例明细（Feature → Story → Scenario）</div>
                <span className="text-[10px] text-ink-400">
                  {detail.results?.length
                    ? `含 ${detail.results.length} 条执行证据`
                    : detail.hasEvidence && detailLoading
                      ? "正在加载执行证据…"
                      : "无逐条执行证据"}
                </span>
              </div>
              {detailBdd.length === 0 ? (
                <Empty text={detailLoading ? "正在加载逐条明细…" : "该报告未包含逐条用例明细"} />
              ) : (
                <div className="space-y-3">
                  {detailBdd.map((feature) => (
                    <div key={feature.key} className="overflow-hidden rounded-lg border border-line">
                      <div className="border-b border-line bg-ink-50/70 px-3 py-1.5 text-[12px] font-semibold text-ink-800">
                        <span className="mr-1.5 text-[10px] font-normal text-ink-400">Feature</span>{feature.feature}
                      </div>
                      <div className="space-y-2 px-3 py-2">
                        {feature.stories.map((story) => (
                          <div key={story.key}>
                            <div className="mb-1 text-[11px] font-medium text-ink-600">
                              <span className="mr-1.5 text-[10px] font-normal text-ink-400">Story</span>{story.story}
                            </div>
                            <div className="space-y-1">
                              {story.scenarios.map((scenario) => (
                                <div key={scenario.key}
                                  className="flex flex-wrap items-center gap-2 rounded border border-ink-100 px-2 py-1.5">
                                  <Tag t={scenario.verdict} c={VERDICT_COLOR[scenario.verdict] ?? "gray"} dot={false} />
                                  <span className="font-mono text-[10px] text-ink-400">{scenario.caseId}</span>
                                  <span className="min-w-0 flex-1 truncate text-[11px] text-ink-700" title={scenario.scenario}>
                                    {scenario.scenario}
                                  </span>
                                  {scenario.durationMs !== undefined && (
                                    <span className="text-[10px] text-ink-400">{formatMs(scenario.durationMs)}</span>
                                  )}
                                  {typeof scenario.attempts === "number" && scenario.attempts > 1 && (
                                    <Tag t={`尝试 ${scenario.attempts} 次`} c="amber" dot={false} />
                                  )}
                                  {scenario.result && (
                                    <Btn v="ghost" size="sm" onClick={() => openEvidence(scenario.result!)}>查看证据</Btn>
                                  )}
                                </div>
                              ))}
                            </div>
                          </div>
                        ))}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {detail.clusters && Object.keys(detail.clusters).length > 0 && (
              <div>
                <div className="mb-2 text-xs font-medium">失败聚类（规则判定）</div>
                <div className="flex flex-wrap gap-1.5">
                  {Object.entries(detail.clusters).map(([category, count]) => (
                    <Tag key={category} t={`${category} ${count}`} c={CLUSTER_COLOR[category] ?? "gray"} dot={false} />
                  ))}
                </div>
              </div>
            )}

            {/* 业务归因三分法（批次 5）：默认由技术类别映射，可人工改判 */}
            {detail.failures.length > 0 && (() => {
              const counts = { 缺陷候选: 0, 测试数据问题: 0, 环境问题: 0 } as Record<string, number>;
              for (const f of detail.failures) {
                const t = f.triage || "缺陷候选";
                counts[t] = (counts[t] ?? 0) + 1;
              }
              return (
                <div>
                  <div className="mb-2 flex items-center justify-between">
                    <div className="text-xs font-medium">业务归因（三分法）</div>
                    <span className="text-[10px] text-ink-400">默认映射仅为线索，请人工确认</span>
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    <Tag t={`缺陷候选 ${counts["缺陷候选"]}`} c="red" dot={false} />
                    <Tag t={`测试数据问题 ${counts["测试数据问题"]}`} c="amber" dot={false} />
                    <Tag t={`环境问题 ${counts["环境问题"]}`} c="gray" dot={false} />
                  </div>
                </div>
              );
            })()}

            {/* AI 归因（W4 可选增强）：规则聚类之上的模型解释；不可用时规则结论照常展示 */}
            {detail.failures.length > 0 && (
              <div className="rounded-lg border border-ink-100 p-3">
                <div className="mb-2 flex items-center justify-between">
                  <div className="text-xs font-medium">归因分析（可选增强）</div>
                  {(!detail.aiAnalysis || detail.aiAnalysis.status !== "ok") && (
                    <Btn v="ghost" disabled={analyzing} onClick={() => void runAnalysis(detail.id)}>
                      {analyzing ? "分析中…" : detail.aiAnalysis ? "重新生成" : "生成归因分析"}
                    </Btn>
                  )}
                  {detail.aiAnalysis?.status === "ok" && (
                    <Btn v="ghost" disabled={analyzing} onClick={() => void runAnalysis(detail.id, true)}>
                      {analyzing ? "分析中…" : "重新生成"}
                    </Btn>
                  )}
                </div>
                {!detail.aiAnalysis && !analyzing && (
                  <div className="text-[11px] text-ink-400">基于上方规则聚类生成失败解释与修复建议；全通过时不调用模型。</div>
                )}
                {analyzing && <div className="text-[11px] text-ink-400">正在调用模型分析…</div>}
                {detail.aiAnalysis?.status === "unavailable" && (
                  <div className="text-[11px] text-amber-600">AI 归因暂不可用：{detail.aiAnalysis.reason}（上方规则聚类不受影响）</div>
                )}
                {detail.aiAnalysis?.status === "skipped" && (
                  <div className="text-[11px] text-ink-400">{detail.aiAnalysis.reason}</div>
                )}
                {detail.aiAnalysis?.status === "ok" && (
                  <div className="space-y-2">
                    <div className="text-xs text-ink-700">{detail.aiAnalysis.summary}</div>
                    {(detail.aiAnalysis.categories ?? []).map((c) => (
                      <div key={c.category} className="rounded border border-ink-100 p-2">
                        <Tag t={c.category} c={CLUSTER_COLOR[c.category] ?? "gray"} dot={false} />
                        <div className="mt-1.5 text-xs text-ink-700">{c.explanation}</div>
                        {c.suggestions.length > 0 && (
                          <ul className="mt-1 list-disc space-y-0.5 pl-4 text-[11px] text-ink-500">
                            {c.suggestions.map((s, i) => <li key={i}>{s}</li>)}
                          </ul>
                        )}
                      </div>
                    ))}
                    {(detail.aiAnalysis.conflicts ?? []).length > 0 && (
                      <div className="text-[11px] text-amber-600">
                        输出校验：{detail.aiAnalysis.conflicts!.join("；")}
                      </div>
                    )}
                    <div className="text-[10px] text-ink-400">生成于 {detail.aiAnalysis.generatedAt} · AI 解释仅供参考，判定以规则聚类为准</div>
                  </div>
                )}
              </div>
            )}

            <div>
              <div className="mb-2 text-xs font-medium">失败明细</div>
              {detail.failures.length === 0 && <div className="text-xs text-ink-500">本次执行无失败用例</div>}
              {detail.failures.map((f, idx) => (
                <div key={`${f.case}-${idx}`} className="mb-2 rounded border border-rose-100 bg-rose-50/50 p-2 text-xs">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-medium text-ink-800">{f.case}</span>
                    {f.category && <Tag t={f.category} c={CLUSTER_COLOR[f.category] ?? "gray"} dot={false} />}
                    <Tag t={f.triage || "缺陷候选"} c={f.triage === "环境问题" ? "gray" : f.triage === "测试数据问题" ? "amber" : "red"} dot={false} />
                    <span className="flex-1" />
                    <select
                      className="h-6 rounded border border-ink-200 bg-white px-1 text-[11px] text-ink-600"
                      value={f.triage || "缺陷候选"}
                      onChange={(e) => void retriage(detail, idx, e.target.value)}
                      aria-label="改判业务归因"
                    >
                      {["缺陷候选", "测试数据问题", "环境问题"].map((t) => <option key={t} value={t}>{t}</option>)}
                    </select>
                    {(f.triage || "缺陷候选") === "缺陷候选" && (
                      <Btn v="ghost" onClick={() => void fileDraft(detail, f.case, f.error)}>提缺陷草稿</Btn>
                    )}
                  </div>
                  <div className="mt-1 text-rose-600">{f.error}</div>
                  {f.triageBy && <div className="mt-0.5 text-[10px] text-ink-400">已由 {f.triageBy} 改判</div>}
                </div>
              ))}
              <div className="text-[10px] text-ink-400">执行失败已自动生成缺陷草稿（缺陷管理 → 待确认草稿）；此处可针对单条失败补充提单。</div>
            </div>
          </div>
        )}
      </DetailDrawer>

      {/* 嵌套证据抽屉：请求 / 响应 / 断言 / 执行日志 / 追溯 */}
      <DetailDrawer
        open={!!evidence}
        title={evidence ? `执行证据 · ${evidence.title}` : ""}
        onClose={() => setEvidence(null)}
        width="w-[640px]"
      >
        {evidence && (
          <div className="space-y-3">
            <div className="flex flex-wrap items-center gap-2 text-[11px] text-ink-500">
              <Tag t={evidence.verdict} c={VERDICT_COLOR[evidence.verdict] ?? "gray"} dot={false} />
              <span className="font-mono">{evidence.caseId}</span>
              {evidence.durationMs !== undefined && <span>{formatMs(evidence.durationMs)}</span>}
              {typeof evidence.attempts === "number" && evidence.attempts > 1 && <span>尝试 {evidence.attempts} 次</span>}
              {evidence.evidenceLevel && <Tag t={evidence.evidenceLevel} c="blue" dot={false} />}
            </div>
            <div className="flex flex-wrap gap-1 border-b border-ink-100 pb-2">
              {EVIDENCE_TABS.map((tab) => (
                <Btn key={tab.key} v={evidenceTab === tab.key ? "secondary" : "ghost"} size="sm"
                  onClick={() => setEvidenceTab(tab.key)}>
                  {tab.label}
                </Btn>
              ))}
            </div>

            {evidenceTab === "request" && (
              evidence.request ? (
                <div className="space-y-2 text-[11px]">
                  <div className="flex items-center gap-2">
                    <Tag t={evidence.request.method} c="blue" dot={false} />
                    <code className="break-all font-mono text-ink-700">{evidence.request.path}</code>
                  </div>
                  {evidence.request.query && (
                    <div><span className="text-ink-400">Query：</span><code className="break-all font-mono text-ink-700">{evidence.request.query}</code></div>
                  )}
                  {evidence.request.headers && Object.keys(evidence.request.headers).length > 0 && (
                    <div className="rounded border border-ink-100">
                      {Object.entries(evidence.request.headers).map(([key, value]) => (
                        <div key={key} className="flex gap-2 border-b border-ink-100 px-2 py-1 last:border-0">
                          <span className="w-40 shrink-0 text-ink-400">{key}</span>
                          <span className="break-all font-mono text-ink-700">{value}</span>
                        </div>
                      ))}
                    </div>
                  )}
                  {evidence.request.body !== undefined && evidence.request.body !== null && (
                    <pre className="max-h-80 overflow-auto rounded-lg bg-ink-950 p-3 text-[11px] leading-5 text-ink-100">
                      {stringify(evidence.request.body)}
                    </pre>
                  )}
                </div>
              ) : <Empty text="无请求快照" />
            )}

            {evidenceTab === "response" && (
              evidence.response ? (
                <div className="space-y-2 text-[11px]">
                  <div className="flex flex-wrap items-center gap-2">
                    <Tag t={`HTTP ${evidence.response.http}`} c={evidence.response.http < 400 ? "green" : "red"} dot={false} />
                    {evidence.response.code !== undefined && evidence.response.code !== null && (
                      <Tag t={`业务码 ${evidence.response.code}`} c={evidence.response.code === 0 ? "green" : "red"} dot={false} />
                    )}
                    {evidence.response.msg && <span className="text-ink-600">{evidence.response.msg}</span>}
                  </div>
                  {evidence.response.body ? (
                    <pre className="max-h-96 overflow-auto rounded-lg bg-ink-950 p-3 text-[11px] leading-5 text-ink-100">
                      {evidence.response.body}
                    </pre>
                  ) : <div className="text-ink-400">无响应体</div>}
                </div>
              ) : <Empty text="无响应快照" />
            )}

            {evidenceTab === "assertions" && (
              (evidence.assertions?.length ?? 0) > 0 ? (
                <div className="overflow-x-auto rounded-lg border border-line">
                  <table className="w-full border-collapse text-[11px]">
                    <thead>
                      <tr className="border-b border-ink-200 bg-ink-50/80 text-left text-ink-500">
                        {["结果", "类型", "表达式", "期望", "实际"].map((c) => (
                          <th key={c} className="whitespace-nowrap px-2 py-1.5 font-medium">{c}</th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {evidence.assertions!.map((a, i) => (
                        <tr key={i} className="border-b border-ink-100 last:border-0">
                          <td className="px-2 py-1.5"><Tag t={a.pass ? "通过" : "失败"} c={a.pass ? "green" : "red"} dot={false} /></td>
                          <td className="whitespace-nowrap px-2 py-1.5 text-ink-600">{a.type}</td>
                          <td className="px-2 py-1.5 font-mono text-ink-700">{a.expression}</td>
                          <td className="px-2 py-1.5 text-ink-600">{a.expected}</td>
                          <td className="px-2 py-1.5 text-ink-600">{a.actual}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : <Empty text="无断言明细" />
            )}

            {evidenceTab === "log" && (
              (evidence.execLog?.length ?? 0) > 0 ? (
                <pre className="max-h-[420px] overflow-auto whitespace-pre-wrap rounded-lg bg-ink-950 p-3 text-[10px] leading-5 text-ink-100">
                  {evidence.execLog!.join("\n")}
                </pre>
              ) : <Empty text="无执行日志" />
            )}

            {evidenceTab === "trace" && (
              <dl className="space-y-2 text-[11px]">
                {[
                  { label: "用例", value: `${evidence.caseId} · ${evidence.title}` },
                  { label: "Feature", value: evidence.feature || evidence.module || "-" },
                  { label: "Story", value: evidence.story || evidence.relatedApi || evidence.requirementId || "-" },
                  { label: "Scenario", value: evidence.scenario || evidence.title },
                  { label: "Trace ID", value: evidence.traceId || "-" },
                  { label: "关联接口", value: evidence.relatedApi || "-" },
                  { label: "需求", value: evidence.requirementId || "-" },
                  { label: "证据等级", value: evidence.evidenceLevel || "-" },
                ].map((row) => (
                  <div key={row.label} className="flex justify-between gap-4 border-b border-ink-100 pb-1.5 last:border-0">
                    <dt className="shrink-0 text-ink-500">{row.label}</dt>
                    <dd className="break-all text-right font-medium text-ink-800">{row.value}</dd>
                  </div>
                ))}
              </dl>
            )}
          </div>
        )}
      </DetailDrawer>
      <Modal open={!!allureHtml} title="Allure 测试报告" onClose={() => setAllureHtml("")} width="max-w-[96vw]">
        <iframe title="Allure 报告内容" sandbox="allow-scripts allow-downloads" referrerPolicy="no-referrer"
          className="h-[65vh] w-full" srcDoc={allureHtml} />
      </Modal>
    </div>
  );
}
