import { useState } from "react";
import type { ApiReport, ApiReportDetail } from "@/api/types";
import { downloadText } from "@/lib/download";
import { Btn, Progress, Table, Tag } from "@/components/ui";
import { DetailDrawer } from "@/components/business";
import { JsonViewerModal } from "./JsonViewerModal";
import { BackendLogModal } from "./BackendLogModal";

type TagColor = "green" | "red" | "amber" | "gray" | "blue";
const VERDICT_COLOR: Record<string, TagColor> = {
  通过: "green", 已执行: "blue", 不符: "red", 无法执行: "red", 失败: "red", 跳过: "gray", 不支持: "gray",
};
const CLUSTER_COLOR: Record<string, TagColor> = {
  鉴权: "amber", 路由: "amber", 请求参数: "blue", 服务端: "red", 网络: "red", 断言: "gray",
};

/** 执行记录详情：通过率、聚类、三分法、AI 归因与逐条请求/响应/断言。 */
export function ExecutionDetailDrawer({ report, open, onClose, analyzing = false, onAnalyze, onRetriage, onFileDraft, readOnly = false }: {
  report: ApiReport | null;
  open: boolean;
  onClose: () => void;
  analyzing?: boolean;
  onAnalyze?: (reportId: string, refresh?: boolean) => void;
  onRetriage?: (report: ApiReport, index: number, triage: string) => void;
  onFileDraft?: (report: ApiReport, caseName: string, error: string) => void;
  /** 只读：隐藏归因、改判与提单动作（用于执行记录内嵌查看）。 */
  readOnly?: boolean;
}) {
  const [expanded, setExpanded] = useState<Set<string>>(new Set());
  const [viewerBody, setViewerBody] = useState("");
  const [logOpen, setLogOpen] = useState(false);
  if (!report) return <DetailDrawer open={false} title="" onClose={onClose} />;
  const triageCounts = { 缺陷候选: 0, 测试数据问题: 0, 环境问题: 0 } as Record<string, number>;
  for (const failure of report.failures) triageCounts[failure.triage || "缺陷候选"] += 1;
  const toggle = (caseId: string) => {
    const next = new Set(expanded);
    if (next.has(caseId)) next.delete(caseId); else next.add(caseId);
    setExpanded(next);
  };

  return (
    <DetailDrawer
      open={open}
      title={`执行记录 · ${report.name}`}
      onClose={onClose}
      width="max-w-3xl"
      fields={[
        { label: "类型 / 触发", value: `${report.executionType ?? "套件"} · ${report.trigger ?? "手动"}` },
        { label: "状态", value: <Tag t={report.status ?? report.result} /> },
        { label: "通过 / 总数", value: `${report.passed} / ${report.total}` },
        { label: "耗时", value: report.duration },
        { label: "开始时间", value: report.startedAt ?? report.createdAt ?? report.time },
      ]}
      footer={<Btn v="ghost" onClick={() => {
        downloadText(`${report.name}.json`, JSON.stringify(report, null, 2), "application/json");
      }}>导出报告</Btn>}
    >
      <div className="space-y-4">
        <div>
          <div className="mb-1 text-xs text-ink-500">通过率</div>
          <Progress value={report.total > 0 ? Math.round((report.passed / report.total) * 100) : 0} />
          <div className="mt-1 text-[11px] text-ink-500">
            {report.passed} 通过 · {report.total - report.passed} 失败{report.skipped ? ` · ${report.skipped} 跳过` : ""}
          </div>
        </div>

        {report.clusters && Object.keys(report.clusters).length > 0 && (
          <div>
            <div className="mb-2 text-xs font-medium">失败聚类（规则判定）</div>
            <div className="flex flex-wrap gap-1.5">
              {Object.entries(report.clusters).map(([category, count]) => (
                <Tag key={category} t={`${category} ${count}`} c={CLUSTER_COLOR[category] ?? "gray"} dot={false} />
              ))}
            </div>
          </div>
        )}

        {report.failures.length > 0 && (
          <div>
            <div className="mb-2 flex items-center justify-between">
              <div className="text-xs font-medium">业务归因（三分法）</div>
              <span className="text-[10px] text-ink-400">默认映射仅为线索，请人工确认</span>
            </div>
            <div className="flex flex-wrap gap-1.5">
              <Tag t={`缺陷候选 ${triageCounts["缺陷候选"]}`} c="red" dot={false} />
              <Tag t={`测试数据问题 ${triageCounts["测试数据问题"]}`} c="amber" dot={false} />
              <Tag t={`环境问题 ${triageCounts["环境问题"]}`} c="gray" dot={false} />
            </div>
          </div>
        )}

        {!readOnly && report.failures.length > 0 && (
          <div className="rounded-lg border border-ink-100 p-3">
            <div className="mb-2 flex items-center justify-between">
              <div className="text-xs font-medium">归因分析（可选增强）</div>
              {(!report.aiAnalysis || report.aiAnalysis.status !== "ok") && (
                <Btn v="ghost" disabled={analyzing} onClick={() => onAnalyze?.(report.id)}>
                  {analyzing ? "分析中…" : "生成归因分析"}
                </Btn>
              )}
              {report.aiAnalysis?.status === "ok" && (
                <Btn v="ghost" disabled={analyzing} onClick={() => onAnalyze?.(report.id, true)}>
                  {analyzing ? "分析中…" : "重新生成"}
                </Btn>
              )}
            </div>
            {!report.aiAnalysis && !analyzing && (
              <div className="text-[11px] text-ink-400">基于上方规则聚类生成失败解释与修复建议；全通过时不调用模型。</div>
            )}
            {analyzing && <div className="text-[11px] text-ink-400">正在调用模型分析…</div>}
            {report.aiAnalysis?.status === "unavailable" && (
              <div className="text-[11px] text-amber-600">AI 归因暂不可用：{report.aiAnalysis.reason}（规则聚类不受影响）</div>
            )}
            {report.aiAnalysis?.status === "skipped" && (
              <div className="text-[11px] text-ink-400">{report.aiAnalysis.reason}</div>
            )}
            {report.aiAnalysis?.status === "ok" && (
              <div className="space-y-2">
                <div className="text-xs text-ink-700">{report.aiAnalysis.summary}</div>
                {(report.aiAnalysis.categories ?? []).map((category) => (
                  <div key={category.category} className="rounded border border-ink-100 p-2">
                    <Tag t={category.category} c={CLUSTER_COLOR[category.category] ?? "gray"} dot={false} />
                    <div className="mt-1.5 text-xs text-ink-700">{category.explanation}</div>
                    {category.suggestions.length > 0 && (
                      <ul className="mt-1 list-disc space-y-0.5 pl-4 text-[11px] text-ink-500">
                        {category.suggestions.map((suggestion, index) => <li key={index}>{suggestion}</li>)}
                      </ul>
                    )}
                  </div>
                ))}
                <div className="text-[10px] text-ink-400">生成于 {report.aiAnalysis.generatedAt} · AI 解释仅供参考，判定以规则聚类为准</div>
              </div>
            )}
          </div>
        )}

        <div>
          <div className="mb-2 text-xs font-medium">失败明细</div>
          {report.failures.length === 0 && <div className="text-xs text-ink-500">本次执行无失败用例</div>}
          {report.failures.map((failure, index) => (
            <div key={`${failure.case}-${index}`} className="mb-2 rounded border border-rose-100 bg-rose-50/50 p-2 text-xs">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-medium text-ink-800">{failure.case}</span>
                {failure.category && <Tag t={failure.category} c={CLUSTER_COLOR[failure.category] ?? "gray"} dot={false} />}
                <Tag t={failure.triage || "缺陷候选"} c={failure.triage === "环境问题" ? "gray" : failure.triage === "测试数据问题" ? "amber" : "red"} dot={false} />
                <span className="flex-1" />
                {!readOnly && (
                  <select className="h-6 rounded border border-ink-200 bg-white px-1 text-[11px] text-ink-600"
                    value={failure.triage || "缺陷候选"} onChange={(e) => onRetriage?.(report, index, e.target.value)}
                    aria-label="改判业务归因">
                    {["缺陷候选", "测试数据问题", "环境问题"].map((triage) => <option key={triage} value={triage}>{triage}</option>)}
                  </select>
                )}
                {!readOnly && (failure.triage || "缺陷候选") === "缺陷候选" && (
                  <Btn v="ghost" onClick={() => onFileDraft?.(report, failure.case, failure.error)}>提缺陷草稿</Btn>
                )}
              </div>
              <div className="mt-1 text-rose-600">{failure.error}</div>
              {failure.triageBy && <div className="mt-0.5 text-[10px] text-ink-400">已由 {failure.triageBy} 改判</div>}
            </div>
          ))}
        </div>

        {report.details && report.details.length > 0 && (
          <div>
            <div className="mb-2 text-xs font-medium">逐条明细（{report.details.length} 条）</div>
            <div className="space-y-1.5">
              {report.details.map((detail: ApiReportDetail) => (
                <div key={detail.caseId} className="rounded border border-ink-100 px-2 py-1.5 text-xs">
                  <button className="flex w-full items-center gap-2 text-left" onClick={() => toggle(detail.caseId)}>
                    <Tag t={detail.verdict} c={VERDICT_COLOR[detail.verdict] ?? "gray"} dot={false} />
                    <span className="shrink-0 text-ink-400">{detail.caseId}</span>
                    <span className="min-w-0 flex-1 truncate text-ink-700" title={detail.title}>{detail.title}</span>
                    {detail.http != null && <span className="shrink-0 text-ink-400">HTTP {detail.http}</span>}
                    {detail.attempts && detail.attempts > 1 && <span className="text-[10px] text-amber-600">{detail.attempts} 次</span>}
                  </button>
                  {expanded.has(detail.caseId) && (
                    <div className="mt-1.5 space-y-1 border-t border-ink-100 pt-1.5 text-[10px]">
                      {detail.detail && <div className="text-rose-600">{detail.detail}</div>}
                      {detail.request && (
                        <div className="rounded bg-ink-50 px-2 py-1">
                          <span className="text-ink-400">请求 </span>
                          <span className="font-mono text-ink-700">{detail.request.method} {detail.request.path}{detail.request.query ?? ""}</span>
                          {detail.request.body !== undefined && (
                            <pre className="mt-1 max-h-24 overflow-auto font-mono text-[10px] text-ink-600">{JSON.stringify(detail.request.body, null, 2)}</pre>
                          )}
                        </div>
                      )}
                      {detail.response && (
                        <div className="rounded bg-ink-50 px-2 py-1">
                          <div className="flex items-center justify-between">
                            <span>
                              <span className="text-ink-400">响应 </span>
                              <span className="font-mono text-ink-700">HTTP {detail.response.http} · code={String(detail.response.code ?? "-")}</span>
                            </span>
                            {detail.response.body && (
                              <Btn v="ghost" size="sm" onClick={() => setViewerBody(detail.response?.body ?? "")}>格式化查看</Btn>
                            )}
                          </div>
                          {detail.response.body && <pre className="mt-1 max-h-24 overflow-auto font-mono text-[10px] text-ink-600">{detail.response.body}</pre>}
                        </div>
                      )}
                      {(detail.middlewareResults ?? []).length > 0 && (
                        <div className="space-y-0.5 rounded bg-ink-50 px-2 py-1">
                          {(detail.middlewareResults ?? []).map((item, index) => (
                            <div key={index} className="flex flex-wrap items-center gap-1.5">
                              <Tag t={item.status} c={item.status === "通过" ? "green" : item.status === "未执行" ? "amber" : "red"} dot={false} />
                              <span className="text-ink-500">{item.type === "redis" ? "Redis" : "MQ"}</span>
                              <span className="font-mono text-ink-700">{item.target}</span>
                              <span className="text-ink-400">{item.command}</span>
                              <span className="text-ink-500">期望 {item.expected || "—"} / 实际 {item.actual || "—"}</span>
                              {item.note && <span className="text-amber-600">{item.note}</span>}
                            </div>
                          ))}
                        </div>
                      )}
                      {(detail.review?.checkpoints ?? []).length > 0 && (
                        <div className="space-y-0.5 rounded bg-ink-50 px-2 py-1">
                          {(detail.review?.checkpoints ?? []).map((checkpoint, index) => (
                            <div key={index} className="flex items-center gap-1.5">
                              <Tag t={checkpoint.status} c={checkpoint.status === "通过" ? "green" : checkpoint.status === "未执行" ? "amber" : "red"} dot={false} />
                              <span className="text-ink-500">{checkpoint.layer}</span>
                              <span className="text-ink-600">{checkpoint.note}</span>
                            </div>
                          ))}
                        </div>
                      )}
                      {(detail.extractions ?? []).length > 0 && (
                        <div className="space-y-0.5 rounded bg-ink-50 px-2 py-1">
                          <div className="text-ink-400">变量提取</div>
                          {(detail.extractions ?? []).map((item) => (
                            <div key={item.name} className="flex flex-wrap items-center gap-1.5 font-mono">
                              <Tag t={item.ok ? "已提取" : "未提取"} c={item.ok ? "green" : "red"} dot={false} />
                              <span className="text-ink-700">{item.name}</span>
                              <span className="text-ink-400">{item.expression}</span>
                              <span className="text-ink-700">= {item.value === null || item.value === undefined
                                ? "—" : typeof item.value === "object" ? JSON.stringify(item.value) : String(item.value)}</span>
                            </div>
                          ))}
                        </div>
                      )}
                      {(detail.assertions ?? []).length > 0 && (
                        <div className="space-y-0.5">
                          {detail.assertions!.map((assertion, index) => (
                            <div key={index} className="flex items-center gap-1.5 font-mono">
                              <span className={assertion.pass ? "text-emerald-600" : "text-rose-600"}>{assertion.pass ? "✓" : "✗"}</span>
                              <span className="text-ink-400">{assertion.type}</span>
                              <span className="text-ink-600">{assertion.expression}</span>
                              <span className="text-ink-400">期望 {assertion.expected}</span>
                              {!assertion.pass && <span className="text-rose-600">实际 {assertion.actual}</span>}
                            </div>
                          ))}
                        </div>
                      )}
                      {detail.dbResult && (
                        <div className="space-y-1 rounded bg-ink-50 px-2 py-1">
                          <div className="flex items-center gap-2">
                            <Tag t={detail.dbResult.assertion?.pass ? "落库通过" : "落库失败"} c={detail.dbResult.assertion?.pass ? "green" : "red"} dot={false} />
                            <span className="text-ink-500">返回 {detail.dbResult.rowCount} 行</span>
                            {detail.dbResult.error && <span className="text-rose-600">{detail.dbResult.error}</span>}
                          </div>
                          <div className="font-mono text-[9px] text-ink-500">{detail.dbResult.sql}</div>
                          {detail.dbResult.columns.length > 0 && detail.dbResult.rows.length > 0 && (
                            <Table cols={detail.dbResult.columns}
                              rows={detail.dbResult.rows.slice(0, 5).map((row) => row.map((cell, i) => <span key={i}>{cell ?? "NULL"}</span>))} />
                          )}
                        </div>
                      )}
                      {(detail.execLog ?? []).length > 0 && (
                        <details className="rounded bg-ink-50 px-2 py-1">
                          <summary className="cursor-pointer text-[10px] font-medium text-ink-500">执行日志（{detail.execLog!.length}）</summary>
                          <pre className="mt-1 max-h-32 overflow-auto text-[9px] leading-4 text-ink-600">{detail.execLog!.join("\n")}</pre>
                        </details>
                      )}
                    </div>
                  )}
                </div>
              ))}
            </div>
          </div>
        )}
        <div className="flex items-center justify-between">
          <span className="text-[10px] text-ink-400">执行失败已自动生成缺陷草稿（缺陷管理 → 待确认草稿）；此处可针对单条失败补充提单。</span>
          <Btn v="ghost" size="sm" onClick={() => setLogOpen(true)}>查看后台日志</Btn>
        </div>
      </div>
      <JsonViewerModal open={!!viewerBody} onClose={() => setViewerBody("")}
        title="接口返回结果（格式化）" body={viewerBody} />
      <BackendLogModal open={logOpen} onClose={() => setLogOpen(false)} />
    </DetailDrawer>
  );
}
