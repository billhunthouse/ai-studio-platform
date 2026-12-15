import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { automationReportsApi } from "@/api";
import type { AutomationReportDetail, AutomationReportItem, AutomationSource } from "@/api/automation-reports";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { Btn, Card, Input, Progress, Select, Stat, Table, Tag } from "@/components/ui";
import { DetailDrawer } from "@/components/business";

const TRIGGER_LABEL: Record<string, string> = {
  case: "单用例", api: "单接口", batch: "批量", suite: "套件", regression: "回归批次",
  ui: "WebUI 单条", "ui-batch": "WebUI 批量",
};

const RESULT_TONE = (result: string): "green" | "blue" | "red" | "amber" =>
  result === "通过" || result === "成功" ? "green" : result === "执行中" ? "blue"
    : result === "无判定" ? "amber" : "red";

/** 统一自动化报告：API/回归执行 + WebUI 执行，展示用例、结论与断言证据。 */
export function AutomationReports() {
  const { projectId } = useApp();
  const [params, setParams] = useSearchParams();
  const [source, setSource] = useState(params.get("source") || "");
  const [result, setResult] = useState("");
  const [trigger, setTrigger] = useState("");
  const [keyword, setKeyword] = useState("");
  const [detail, setDetail] = useState<AutomationReportDetail | null>(null);
  const [detailError, setDetailError] = useState("");

  const { data, loading, reload } = useAsync(
    () => automationReportsApi.list({ source, result, trigger, keyword, limit: 200 }),
    [source, result, trigger, keyword],
    { items: [], stats: { total: 0, passed: 0, failed: 0, api: 0, ui: 0 } },
  );

  const open = async (id: string, from: AutomationSource) => {
    setDetailError("");
    try {
      setDetail(await automationReportsApi.detail(id, from));
      setParams((current) => {
        const next = new URLSearchParams(current);
        next.set("report", id);
        next.set("source", from);
        return next;
      }, { replace: true });
    } catch (e) {
      setDetailError(e instanceof Error ? e.message : "报告详情加载失败");
    }
  };

  // 支持从回归页/API 页带 report 参数直接打开详情
  useEffect(() => {
    const report = params.get("report");
    const from = params.get("source") as AutomationSource | null;
    if (report && from && (!detail || (detail.report as { id?: string }).id !== report)) {
      void open(report, from);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [params.get("report"), params.get("source")]);

  const rows = useMemo(() => data.items.map((item) => [
    <div key="name" className="min-w-0">
      <div className="truncate text-[12px] font-medium text-ink-800" title={item.name}>{item.name}</div>
      <div className="font-mono text-[10px] text-ink-400">{item.id}</div>
    </div>,
    <Tag key="source" t={item.sourceLabel} c={item.source === "api" ? "blue" : "gray"} dot={false} />,
    <Tag key="trigger" t={TRIGGER_LABEL[item.trigger] ?? item.trigger} c="gray" dot={false} />,
    <span key="pass" className="tabular-nums text-[11px] text-ink-700">{item.total ? Math.round(item.passed / item.total * 100) : 0}%</span>,
    <span key="count" className="tabular-nums text-[11px] text-ink-600">{item.passed}/{item.total}</span>,
    <span key="failed" className={item.failed > 0 ? "tabular-nums text-[11px] text-rose-600" : "tabular-nums text-[11px] text-ink-500"}>{item.failed}</span>,
    <span key="assert" className="tabular-nums text-[11px] text-ink-600">{item.assertions ? `${item.assertionsPassed}/${item.assertions}` : "—"}</span>,
    <span key="duration" className="tabular-nums text-[11px] text-ink-500">{item.duration || "—"}</span>,
    <span key="time" className="text-[11px] text-ink-500">{item.createdAt || "—"}</span>,
    <Tag key="result" t={item.result} c={RESULT_TONE(item.result)} dot={false} />,
  ]), [data.items]);

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="报告总数" value={data.stats.total} tip="API/回归报告 + WebUI 单条/批量执行记录。" />
        <Stat label="API / 回归" value={data.stats.api} />
        <Stat label="WebUI" value={data.stats.ui} />
        <Stat label="失败报告" value={data.stats.failed} />
      </div>

      <Card
        title="自动化执行报告"
        extra={<div className="flex flex-wrap items-center gap-1">
          <Select aria-label="按来源筛选" value={source} onChange={(e) => setSource(e.target.value)}
            opts={[{ label: "全部来源", value: "" }, { label: "API/回归", value: "api" }, { label: "WebUI", value: "ui" }]} />
          <Select aria-label="按结果筛选" value={result} onChange={(e) => setResult(e.target.value)}
            opts={[{ label: "全部结果", value: "" }, { label: "通过", value: "通过" }, { label: "失败", value: "失败" }]} />
          <Select aria-label="按触发方式筛选" value={trigger} onChange={(e) => setTrigger(e.target.value)}
            opts={[{ label: "全部触发", value: "" }, ...Object.entries(TRIGGER_LABEL).map(([value, label]) => ({ value, label }))]} />
          <Input aria-label="关键字" className="h-7 w-40 text-[11px]" placeholder="报告 / 用例 / 编号"
            value={keyword} onChange={(e) => setKeyword(e.target.value)} />
          <Btn v="ghost" size="sm" loading={loading} onClick={reload}>刷新</Btn>
        </div>}
      >
        <Table
          cols={["报告", "来源", "触发", "通过率", "通过/总数", "失败", "断言", "耗时", "时间", "结果"]}
          rows={rows}
          actions={(i) => <Btn v="ghost" onClick={() => void open(data.items[i].id, data.items[i].source)}>查看</Btn>}
          empty="暂无自动化执行报告"
        />
        {detailError && <p role="alert" className="mt-2 text-xs text-rose-600">{detailError}</p>}
      </Card>

      <DetailDrawer
        open={!!detail}
        title={detail ? `自动化报告 · ${(detail.report as { name?: string }).name ?? (detail.report as { title?: string }).title ?? (detail.report as { id?: string }).id}` : ""}
        onClose={() => setDetail(null)}
        width="max-w-5xl"
      >
        {detail && <ReportBody detail={detail} projectId={projectId} />}
      </DetailDrawer>
    </div>
  );
}

function ReportBody({ detail, projectId }: { detail: AutomationReportDetail; projectId: string }) {
  const report = detail.report as Record<string, unknown>;
  if (detail.source === "api") {
    const results = (report.results ?? report.details ?? []) as Array<Record<string, unknown>>;
    const passed = Number(report.passed ?? 0), total = Number(report.total ?? 0);
    return <div className="space-y-4">
      <Meta report={report} />
      <div>
        <div className="mb-1 text-xs text-ink-500">通过率</div>
        <Progress value={total ? Math.round(passed / total * 100) : 0} />
        <div className="mt-1 text-[11px] text-ink-500">
          {passed} 通过 · {Number(report.failed ?? 0)} 失败 · {Number(report.skipped ?? 0)} 跳过
        </div>
      </div>
      <div>
        <div className="mb-2 text-xs font-medium">执行用例与断言（{results.length}）</div>
        <div className="space-y-2">
          {results.map((row, index) => (
            <CaseEvidence key={`${row.caseId}-${index}`} row={row} projectId={projectId} />
          ))}
        </div>
        {results.length === 0 && <div className="text-xs text-ink-500">该报告没有逐条证据。</div>}
      </div>
    </div>;
  }

  const results = (report.results ?? []) as Array<Record<string, unknown>>;
  return <div className="space-y-4">
    <Meta report={report} />
    <div className="text-[11px] text-ink-500">
      WebUI 执行 {results.length || 1} 条 · 浏览器 {String(report.browser ?? "-")}
    </div>
    <div className="space-y-2">
      {(results.length ? results : [report]).map((row, index) => (
        <UiEvidence key={`${row.caseId ?? index}-${index}`} row={row} projectId={projectId} />
      ))}
    </div>
  </div>;
}

function Meta({ report }: { report: Record<string, unknown> }) {
  const env = (report.environment ?? {}) as Record<string, unknown>;
  return <div className="grid grid-cols-2 gap-2 text-[11px] text-ink-600 sm:grid-cols-4">
    <div>触发：{String(report.trigger ?? "-")}</div>
    <div>执行人：{String(report.operator ?? "-")}</div>
    <div>环境：{String(env.baseUrl ?? "-")}</div>
    <div>耗时：{String(report.duration ?? "-")}</div>
  </div>;
}

function CaseEvidence({ row, projectId }: { row: Record<string, unknown>; projectId: string }) {
  const assertions = (row.assertions ?? []) as Array<Record<string, unknown>>;
  const expectation = (row.expectation ?? {}) as Record<string, unknown>;
  const verdict = String(row.verdict ?? "");
  const caseId = String(row.caseId ?? "");
  return <div className="rounded-lg border border-line px-3 py-2">
    <div className="flex flex-wrap items-center gap-2 text-[12px]">
      <Tag t={verdict} c={verdict === "通过" || verdict === "已执行" ? "green" : "red"} dot={false} />
      {caseId ? <Link className="font-mono text-[10px] text-brand-600 hover:underline"
        to={`/project/${projectId}/testcases/${encodeURIComponent(caseId)}`}>{caseId}</Link> : null}
      <span className="text-ink-800">{String(row.title ?? row.scenario ?? "")}</span>
      {row.requirementId ? <Link className="text-[10px] text-ink-500 hover:text-brand-600"
        to={`/project/${projectId}/requirements/${encodeURIComponent(String(row.requirementId))}`}>{String(row.requirementId)}</Link> : null}
      <span className="text-[10px] text-ink-400">{String(row.durationMs ?? "")}ms</span>
    </div>
    {String(row.detail ?? "") && <div className="mt-1 text-[11px] text-rose-600">{String(row.detail)}</div>}
    {assertions.length === 0 && Object.keys(expectation).length === 0 && String(row.expectedText ?? "") && (
      <div className="mt-2 rounded bg-ink-50 px-2 py-1 text-[10px] text-ink-500">
        用例期望：{String(row.expectedText)}
      </div>
    )}
    {assertions.length === 0 && Object.keys(expectation).length > 0 && (
      <div className="mt-2 rounded bg-ink-50 px-2 py-1 text-[10px] text-ink-500">
        未配置显式断言，按期望判定：{Object.entries(expectation).map(([k, v]) => `${k}=${String(v)}`).join(" · ")}
      </div>
    )}
    {assertions.length > 0 && <div className="mt-2 overflow-hidden rounded border border-ink-100">
      <table className="w-full text-[10px]">
        <thead className="bg-ink-50 text-ink-500"><tr><th className="px-2 py-1 text-left">断言</th>
          <th className="px-2 py-1 text-left">期望</th><th className="px-2 py-1 text-left">实际</th>
          <th className="px-2 py-1 text-left">结果</th></tr></thead>
        <tbody>{assertions.map((a, i) => <tr key={i} className="border-t border-ink-100">
          <td className="px-2 py-1 font-mono">{String(a.type ?? "")} {String(a.expression ?? "")}</td>
          <td className="px-2 py-1">{String(a.expected ?? "")}</td>
          <td className="px-2 py-1">{String(a.actual ?? "")}</td>
          <td className="px-2 py-1"><Tag t={a.pass ? "通过" : "失败"} c={a.pass ? "green" : "red"} dot={false} /></td>
        </tr>)}</tbody>
      </table>
    </div>}
  </div>;
}

function UiEvidence({ row, projectId }: { row: Record<string, unknown>; projectId: string }) {
  const steps = (row.steps ?? []) as Array<Record<string, unknown>>;
  const caseId = String(row.caseId ?? "");
  return <div className="rounded-lg border border-line px-3 py-2">
    <div className="flex flex-wrap items-center gap-2 text-[12px]">
      <Tag t={String(row.verdict ?? row.result ?? "")} c="blue" dot={false} />
      {caseId ? <Link className="font-mono text-[10px] text-brand-600 hover:underline"
        to={`/project/${projectId}/testcases/${encodeURIComponent(caseId)}`}>{caseId}</Link> : null}
      <span className="text-ink-600">{String(row.title ?? row.script ?? "")}</span>
      <span className="text-[10px] text-ink-400">{steps.length} 步</span>
    </div>
    {steps.length > 0 && <div className="mt-2 space-y-1">
      {steps.map((step, i) => <div key={i} className="flex items-center gap-2 text-[11px]">
        <Tag t={String(step.status ?? "")} c={step.status === "passed" ? "green" : "red"} dot={false} />
        <span className="text-ink-600">{String(step.index ?? i + 1)}. {String(step.raw ?? step.keyword ?? "")}</span>
        <span className="text-ink-400">{String(step.detail ?? "")}</span>
      </div>)}
    </div>}
    {row.failures ? <div className="mt-1 text-[11px] text-rose-600">{JSON.stringify(row.failures).slice(0, 300)}</div> : null}
  </div>;
}
