import { useEffect, useMemo, useState } from "react";
import { apiTestApi, coverageApi, testcasesApi, traceApi } from "@/api";
import type { ApiEndpoint, ApiExecution, CaseRunReport, CoverageEndpointWorkspace, TestCase } from "@/api/types";
import { confirmDelete } from "@/lib/confirm";
import { useApp } from "@/store/app";
import { Btn, Drawer, Select, Tag } from "@/components/ui";
import { ApiEndpointCases } from "./ApiEndpointCases";
import { ApiCaseEditorModal } from "./ApiCaseEditorModal";
import { ApiCaseRunModal } from "./ApiCaseRunModal";
import { ExecutionHistoryModal } from "./ExecutionHistoryModal";
import { ExecutionDetailDrawer } from "./ExecutionDetailDrawer";
import { CoverageInspectPanel } from "./coverage/CoverageInspectPanel";
import { ApiVersionPanel } from "./versions/ApiVersionPanel";
import { endpointKey, normalizedEndpointKey } from "./endpoint";

type WorkspaceTab = "overview" | "cases" | "coverage" | "versions";

interface ObligationItem {
  type?: string;
  label: string;
  status: string;
  reason: string;
}
interface ObligationRow {
  apiId: string;
  method: string;
  path: string;
  covered: number;
  gap: number;
  obligations: ObligationItem[];
}

/** 统一接口工作台：概览 / 用例 / 覆盖率三页签，避免接口管理与覆盖率来回跳转。 */
export function ApiWorkspaceDrawer({ open, apiId = "", method, path, initialTab = "overview", initialRunId = "", onClose, onChanged }: {
  open: boolean;
  apiId?: string;
  method: string;
  path: string;
  initialTab?: WorkspaceTab;
  initialRunId?: string;
  onClose: () => void;
  onChanged?: () => void;
}) {
  const { toast } = useApp();
  const [tab, setTab] = useState<WorkspaceTab>(initialTab);
  const [summary, setSummary] = useState<CoverageEndpointWorkspace | null>(null);
  const [runId, setRunId] = useState(initialRunId);
  const [cases, setCases] = useState<TestCase[]>([]);
  const [apiDefs, setApiDefs] = useState<ApiEndpoint[]>([]);
  const [obligations, setObligations] = useState<ObligationRow | null>(null);
  const [highlightIds, setHighlightIds] = useState<Set<string>>(new Set());
  const [error, setError] = useState("");
  const [editorOpen, setEditorOpen] = useState(false);
  const [editorMode, setEditorMode] = useState<"create" | "edit">("create");
  const [editorCase, setEditorCase] = useState<TestCase | null>(null);
  const [runningId, setRunningId] = useState("");
  const [runReport, setRunReport] = useState<CaseRunReport | null>(null);
  const [runCaseId, setRunCaseId] = useState("");
  const [runOpen, setRunOpen] = useState(false);
  const [historyCaseId, setHistoryCaseId] = useState("");
  const [historyReport, setHistoryReport] = useState<ApiExecution | null>(null);
  const [generating, setGenerating] = useState(false);

  const endpoint = useMemo(() => `${String(method || "").toUpperCase()} ${path || ""}`.trim(), [method, path]);
  const canonical = endpointKey(endpoint);
  const endpointCases = useMemo(() => cases.filter((item) => {
    if ((item.caseType ?? (item.relatedApi ? "api" : "functional")) !== "api") return false;
    const key = endpointKey(item.relatedApi ?? "");
    return key === canonical || normalizedEndpointKey(key) === normalizedEndpointKey(canonical);
  }), [cases, canonical]);

  const selectedApi = useMemo(() => apiDefs.find((item) => item.id === apiId || endpointKey(`${item.method} ${item.path}`) === canonical), [apiDefs, apiId, canonical]);

  const loadSummary = async (nextRunId = "") => {
    try {
      const data = await coverageApi.endpointSummary({ apiId, method, path, runId: nextRunId });
      setSummary(data);
      setRunId(data.selectedRun?.id ?? "");
      setError("");
    } catch (e) {
      setError(e instanceof Error ? e.message : "加载接口覆盖率失败");
    }
  };
  const reloadCases = () => {
    testcasesApi.list().then(setCases).catch(() => undefined);
  };
  const reloadObligation = () => {
    traceApi.obligations().then((data) => {
      const items = (data as { items?: ObligationRow[] })?.items ?? [];
      setObligations(items.find((item) => item.method === String(method).toUpperCase() && item.path === path) ?? null);
    }).catch(() => setObligations(null));
  };

  useEffect(() => {
    if (!open) return;
    setTab(initialTab);
    setRunId(initialRunId);
    setSummary(null);
    setError("");
    setHighlightIds(new Set());
    void loadSummary(initialRunId);
    reloadCases();
    reloadObligation();
    apiTestApi.definitions().then(setApiDefs).catch(() => setApiDefs([]));
  }, [open, apiId, method, path, initialTab, initialRunId]); // eslint-disable-line react-hooks/exhaustive-deps

  const removeCase = async (item: TestCase) => {
    if (!confirmDelete(item.title)) return;
    try {
      await testcasesApi.remove(item.id);
      toast("用例已删除");
      reloadCases();
      reloadObligation();
      onChanged?.();
    } catch (e) {
      toast(e instanceof Error ? e.message : "删除失败");
    }
  };
  const runCase = async (item: TestCase) => {
    setRunningId(item.id);
    setRunCaseId(item.id);
    try {
      const report = await testcasesApi.run(item.id, { force: item.relatedApi?.startsWith("DELETE") });
      setRunReport(report);
      setRunOpen(true);
      reloadCases();
    } catch (e) {
      toast(e instanceof Error ? e.message : "执行失败");
    } finally {
      setRunningId("");
    }
  };
  const generateCases = async () => {
    setGenerating(true);
    try {
      const result = await apiTestApi.generateCases({
        apiId: selectedApi?.traceId ?? summary?.api.traceId ?? "", method, path, run: false,
      });
      toast(result.message);
      reloadCases();
      reloadObligation();
      onChanged?.();
    } catch (e) {
      toast(e instanceof Error ? e.message : "生成失败");
    } finally {
      setGenerating(false);
    }
  };
  const handleSupplemented = (created: Array<{ id?: string; title?: string }>) => {
    const ids = new Set(created.map((item) => item.id).filter((value): value is string => Boolean(value)));
    setHighlightIds(ids);
    setTab("cases");
    reloadCases();
    reloadObligation();
    onChanged?.();
  };

  const coverageStatus = summary?.selectedRun
    ? `${summary.selectedRun.isBaseline ? "全量基线" : summary.selectedRun.scope === "full" ? "全量运行" : "部分运行"} · ${summary.selectedRun.status}`
    : "暂无覆盖率运行";
  const runLabel = (item: CoverageEndpointWorkspace["runs"][number]) =>
    `${item.isBaseline ? "全量基线" : item.scope === "full" ? "全量" : "部分"} · ${item.status} · ${item.startedAt}`;

  return (
    <>
      <Drawer open={open} title={`接口工作台 · ${endpoint}`} onClose={onClose} width="w-[1120px]"
        footer={<Btn v="ghost" onClick={onClose}>关闭</Btn>}>
        {error && <div className="mb-3 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-[11px] text-rose-700">{error}</div>}
        {summary && (
          <div className="space-y-3">
            <div className="rounded-lg border border-line bg-ink-50/50 p-3">
              <div className="flex flex-wrap items-center gap-2">
                <Tag t={String(method).toUpperCase()} c={String(method).toUpperCase() === "GET" ? "blue" : "green"} dot={false} />
                <code className="font-mono text-[13px] font-semibold text-ink-900">{path}</code>
                <span className="text-[12px] text-ink-600">{summary.api.summary}</span>
                {summary.api.stale && <Tag t="可能已删除" c="amber" dot={false} />}
                <span className="flex-1" />
                <span className="text-[10px] text-ink-400">服务 {summary.api.service || "—"} · 目录 {summary.api.catalogPath || "未归类"}</span>
              </div>
              <div className="mt-2 flex flex-wrap items-center gap-2 text-[11px]">
                <Tag t={summary.endpoint.status} c={summary.endpoint.status === "已覆盖" ? "green" : summary.endpoint.status === "部分覆盖" ? "amber" : summary.endpoint.status === "未覆盖" ? "red" : "gray"} dot={false} />
                {summary.endpoint.chainTotal > 0 && (
                  <span>链路 {summary.endpoint.chainCovered}/{summary.endpoint.chainTotal}
                    {summary.endpoint.chainPartial ? ` · 部分 ${summary.endpoint.chainPartial}` : ""}</span>
                )}
                <span className="text-ink-500">用例 {endpointCases.length} 条</span>
                {obligations && <span className="text-ink-500">必测项 {obligations.covered}/{obligations.obligations.length}</span>}
                <span className="flex-1" />
                {summary.runs.length > 0 ? (
                  <label className="flex items-center gap-1.5 text-[10px] text-ink-500">
                    覆盖率运行
                    <Select className="h-8 w-72 text-[11px]" value={runId}
                      opts={summary.runs.map((item) => ({ label: runLabel(item), value: item.id }))}
                      onChange={(e) => { setRunId(e.target.value); void loadSummary(e.target.value); }} />
                  </label>
                ) : <Tag t={coverageStatus} c="gray" dot={false} />}
              </div>
            </div>

            <div className="flex items-center gap-1 border-b border-ink-100 pb-1">
              {([
                ["overview", "概览"],
                ["cases", `用例 ${endpointCases.length}`],
                ["coverage", "代码覆盖率"],
                ["versions", "版本"],
              ] as Array<[WorkspaceTab, string]>).map(([key, label]) => (
                <button key={key} onClick={() => setTab(key)}
                  className={`rounded-md px-3 py-1.5 text-[12px] font-medium ${tab === key ? "bg-brand-50 text-brand-700" : "text-ink-500 hover:bg-ink-50"}`}>
                  {label}
                </button>
              ))}
            </div>

            {tab === "overview" && (
              <div className="space-y-3">
                <div className="grid gap-3 md:grid-cols-3">
                  <div className="rounded-lg border border-line p-3">
                    <div className="text-[11px] font-medium text-ink-500">当前覆盖率运行</div>
                    <div className="mt-1 text-[13px] font-semibold text-ink-800">{coverageStatus}</div>
                    <div className="mt-1 text-[10px] text-ink-400">
                      {summary.selectedRun?.id || "—"} · 探针 {summary.selectedRun?.probeVersion || "—"}
                    </div>
                  </div>
                  <div className="rounded-lg border border-line p-3">
                    <div className="text-[11px] font-medium text-ink-500">工程整体（本次运行）</div>
                    <div className="mt-1 text-[13px] font-semibold text-ink-800">
                      行 {Math.round(((summary.selectedRun?.overall?.lines?.ratio ?? 0) * 1000)) / 10}% · 方法 {Math.round(((summary.selectedRun?.overall?.methods?.ratio ?? 0) * 1000)) / 10}%
                    </div>
                    <div className="mt-1 text-[10px] text-ink-400">
                      {summary.selectedRun?.isBaseline ? "最近全量基线" : "当前选择的是部分运行/非基线"}
                    </div>
                  </div>
                  <div className="rounded-lg border border-line p-3">
                    <div className="text-[11px] font-medium text-ink-500">接口覆盖</div>
                    <div className="mt-1 text-[13px] font-semibold text-ink-800">
                      {summary.endpoint.status} · 链路 {summary.endpoint.chainCovered}/{summary.endpoint.chainTotal}
                    </div>
                    <div className="mt-1 text-[10px] text-ink-400">{summary.endpoint.missingReason || summary.endpoint.entryMethod || "尚无实现入口"}</div>
                  </div>
                </div>
                <div className="rounded-lg border border-line p-3">
                  <div className="mb-2 flex items-center justify-between">
                    <div className="text-[12px] font-medium text-ink-800">必测项覆盖</div>
                    <Btn v="ghost" size="sm" onClick={() => setTab("coverage")}>查看覆盖率详情</Btn>
                  </div>
                  {!obligations && <div className="text-[11px] text-ink-400">暂无必测项数据</div>}
                  <div className="grid gap-1.5 md:grid-cols-2">
                    {(obligations?.obligations ?? []).map((item) => (
                      <div key={`${item.type}-${item.label}`} className="flex items-start gap-2 rounded-md border border-line px-2 py-1.5 text-[11px]">
                        <Tag t={item.status === "covered" ? "已覆盖" : item.status === "gap" ? "缺口" : item.status}
                          c={item.status === "covered" ? "green" : item.status === "gap" ? "amber" : "gray"} dot={false} />
                        <div className="min-w-0">
                          <div className="font-medium text-ink-700">{item.label}</div>
                          <div className="mt-0.5 line-clamp-2 text-[10px] text-ink-400">{item.reason}</div>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            )}

            {tab === "cases" && (
              <div className="space-y-2">
                {highlightIds.size > 0 && (
                  <div className="rounded-lg border border-brand-200 bg-brand-50/60 px-3 py-2 text-[11px] text-brand-700">
                    已生成 {highlightIds.size} 条覆盖率补充用例草稿，下方已高亮显示。
                  </div>
                )}
                <ApiEndpointCases
                  endpoint={endpoint} cases={endpointCases} api={selectedApi}
                  checked={new Set()} onToggleCheck={() => undefined} selectable={false}
                  highlightIds={highlightIds}
                  onEdit={(item) => { setEditorCase(item); setEditorMode("edit"); setEditorOpen(true); }}
                  onCreate={() => { setEditorCase(null); setEditorMode("create"); setEditorOpen(true); }}
                  onDelete={(item) => void removeCase(item)}
                  onRefresh={reloadCases}
                  onGenerate={() => void generateCases()}
                  onDetail={() => setTab("overview")}
                  onCoverage={() => setTab("coverage")}
                  onRun={(item) => void runCase(item)}
                  onHistory={(item) => setHistoryCaseId(item.id)}
                  runningId={runningId} generating={generating}
                />
              </div>
            )}

            {tab === "versions" && <ApiVersionPanel apiId={summary.api.id} />}

            {tab === "coverage" && (
              summary.selectedRun ? (
                <CoverageInspectPanel key={`${summary.selectedRun.id}-${summary.api.id}`}
                  runId={summary.selectedRun.id} apiId={summary.endpoint.apiId || summary.api.id}
                  onGeneratedCases={handleSupplemented} />
              ) : (
                <div className="rounded-lg border border-dashed border-ink-300 p-8 text-center text-[12px] text-ink-500">
                  还没有覆盖率运行记录。请先在「代码覆盖率」页发起一次全量或部分覆盖率运行。
                </div>
              )
            )}
          </div>
        )}
        {!summary && !error && <div className="py-8 text-center text-[12px] text-ink-400">正在加载接口工作台…</div>}
      </Drawer>

      <ApiCaseEditorModal
        open={editorOpen} mode={editorMode} initial={editorCase} relatedApi={endpoint}
        onClose={() => setEditorOpen(false)}
        onSaved={() => { reloadCases(); reloadObligation(); onChanged?.(); }}
      />
      <ApiCaseRunModal report={runReport} open={runOpen} onClose={() => setRunOpen(false)}
        caseId={runCaseId} refreshKey={runReport?.lastRun?.at ?? ""} onSelectReport={setHistoryReport} />
      <ExecutionDetailDrawer report={historyReport} open={!!historyReport} readOnly
        onClose={() => setHistoryReport(null)} />
      <ExecutionHistoryModal open={!!historyCaseId} title="用例执行记录" caseId={historyCaseId}
        onClose={() => setHistoryCaseId("")} />
    </>
  );
}
