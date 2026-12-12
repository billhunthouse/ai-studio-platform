import { useMemo, useState } from "react";
import { apiTestApi, defectsApi } from "@/api";
import type { ApiReport, ApiReportDetail } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { downloadText } from "@/lib/download";
import { Btn, Card, Progress, Stat, Table, Tag } from "@/components/ui";
import { DetailDrawer } from "@/components/business";

type TagColor = "green" | "red" | "amber" | "gray" | "blue";

const VERDICT_COLOR: Record<string, TagColor> = {
  通过: "green", 已执行: "blue", 不符: "red", 无法执行: "red", 失败: "red", 跳过: "gray", 不支持: "gray",
};

const CLUSTER_COLOR: Record<string, TagColor> = {
  鉴权: "amber", 路由: "amber", 请求参数: "blue", 服务端: "red", 网络: "red", 断言: "gray",
};

/** 把 "58s" / "4m12s" 解析成秒；无法解析返回 null */
function parseSeconds(duration: string): number | null {
  const m = /^(?:(\d+)m)?(?:(\d+)s)?$/.exec(duration.trim());
  if (!m || (!m[1] && !m[2])) return null;
  return Number(m[1] ?? 0) * 60 + Number(m[2] ?? 0);
}

function formatSeconds(total: number): string {
  return total >= 60 ? `${Math.floor(total / 60)}m${Math.round(total % 60)}s` : `${Math.round(total)}s`;
}

export function ApiReports() {
  const { data } = useAsync(() => apiTestApi.reports(), [], [] as ApiReport[]);
  const [detail, setDetail] = useState<ApiReport | null>(null);
  const [analyzing, setAnalyzing] = useState(false);
  const { toast } = useApp();

  /** 生成 Allure 产物：CLI 缺失时如实提示，不假装成功 */
  const buildAllure = async (report: ApiReport) => {
    try {
      const res = await apiTestApi.buildAllure(report.id);
      if (res.ok) {
        toast(`Allure 报告已生成（${res.written} 条用例，${((res.sizeBytes ?? 0) / 1024 / 1024).toFixed(2)} MB）`);
        window.open(apiTestApi.allureUrl(report.id), "_blank", "noopener");
      } else if (res.cliMissing) {
        toast(res.message ?? "未找到 allure 命令行，结果目录已生成");
      } else {
        toast(`Allure 生成失败：${res.message ?? "未知原因"}`);
      }
    } catch (err) {
      toast(err instanceof Error ? err.message : "Allure 生成失败");
    }
  };

  const openAllure = (report: ApiReport) => {
    window.open(apiTestApi.allureUrl(report.id), "_blank", "noopener");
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
      setDetail((current) => (current && current.id === report.id ? { ...current, failures: updated.failures, details: updated.details ?? current.details } : current));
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

  /** 有 createdAt 的真实报告排前（新→旧），无时间戳的历史数据排后 */
  const sorted = useMemo(
    () => [...data].sort((a, b) => (b.createdAt ?? "").localeCompare(a.createdAt ?? "")),
    [data],
  );
  const latest = sorted.find((r) => r.total > 0);
  const avgSeconds = useMemo(() => {
    const values = data.map((r) => parseSeconds(r.duration)).filter((v): v is number => v !== null);
    return values.length ? values.reduce((a, b) => a + b, 0) / values.length : null;
  }, [data]);

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-4 gap-4">
        <Stat label="报告总数" value={data.length} tip="口径：当前项目执行报告记录总数，每执行一次套件/批量用例生成一份。" />
        <Stat label="最近通过率" value={latest ? `${Math.round((latest.passed / latest.total) * 100)}%` : "-"} tip="口径：最近一次执行报告的 通过条数 ÷ 执行总条数。说明：仅反映最近一次执行，趋势见报告列表。" />
        <Stat label="失败用例" value={data.reduce((n, r) => n + (r.total - r.passed), 0)} tip="口径：全部报告中失败条数的累计（Σ（总数-通过））。说明：同一条用例在多次执行中失败会重复计数。" />
        <Stat label="平均耗时" value={avgSeconds !== null ? formatSeconds(avgSeconds) : "-"} tip="口径：全部报告执行耗时的算术平均值。说明：含失败与中断的报告。" />
      </div>

      <Card>
        <Table
          cols={["报告", "通过/总数", "耗时", "执行时间", "结果"]}
          rows={sorted.map((r) => [r.name, `${r.passed}/${r.total}`, r.duration, r.createdAt ?? r.time, r.result])}
          actions={(i) => (
            <>
              <Btn v="ghost" onClick={() => setDetail(sorted[i])}>查看</Btn>
              {sorted[i].allure?.ok ? (
                <Btn v="ghost" onClick={() => openAllure(sorted[i])}>Allure</Btn>
              ) : (
                <Btn v="ghost" onClick={() => void buildAllure(sorted[i])}>生成 Allure</Btn>
              )}
              <Btn v="ghost" onClick={() => { downloadText(`${sorted[i].name}.json`, JSON.stringify(sorted[i], null, 2), "application/json"); toast("报告已导出"); }}>导出</Btn>
            </>
          )}
        />
      </Card>

      <DetailDrawer
        open={!!detail}
        title={detail ? `执行报告 · ${detail.name}` : ""}
        onClose={() => setDetail(null)}
        fields={detail ? [
          { label: "通过 / 总数", value: `${detail.passed} / ${detail.total}` },
          { label: "耗时", value: detail.duration },
          { label: "执行时间", value: detail.time },
          { label: "结果", value: <Tag t={detail.result} /> },
        ] : []}
        footer={
          <>
            {detail?.allure?.ok && (
              <>
                <Btn v="ghost" onClick={() => openAllure(detail)}>打开 Allure</Btn>
                <Btn v="ghost" onClick={() => window.open(apiTestApi.allureDownloadUrl(detail.id), "_blank", "noopener")}>下载 Allure</Btn>
              </>
            )}
            {detail && !detail.allure?.ok && (
              <Btn v="ghost" onClick={() => void buildAllure(detail)}>生成 Allure</Btn>
            )}
            <Btn v="ghost" onClick={() => { if (detail) { downloadText(`${detail.name}.json`, JSON.stringify(detail, null, 2), "application/json"); toast("报告已导出"); } }}>导出报告</Btn>
          </>
        }
      >
        {detail && (
          <div className="space-y-4">
            <div>
              <div className="text-xs text-ink-500 mb-1">通过率</div>
              <Progress value={detail.total > 0 ? Math.round((detail.passed / detail.total) * 100) : 0} />
              <div className="text-[11px] text-ink-500 mt-1">
                {detail.passed} 通过 · {detail.total - detail.passed} 失败{detail.skipped ? ` · ${detail.skipped} 跳过` : ""}
              </div>
            </div>

            {detail.clusters && Object.keys(detail.clusters).length > 0 && (
              <div>
                <div className="text-xs font-medium mb-2">失败聚类（规则判定）</div>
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
                <div className="flex items-center justify-between mb-2">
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
                      <div key={c.category} className="border border-ink-100 rounded p-2">
                        <Tag t={c.category} c={CLUSTER_COLOR[c.category] ?? "gray"} dot={false} />
                        <div className="text-xs text-ink-700 mt-1.5">{c.explanation}</div>
                        {c.suggestions.length > 0 && (
                          <ul className="mt-1 list-disc pl-4 text-[11px] text-ink-500 space-y-0.5">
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
              <div className="text-xs font-medium mb-2">失败明细</div>
              {detail.failures.length === 0 && <div className="text-xs text-ink-500">本次执行无失败用例</div>}
              {detail.failures.map((f, idx) => (
                <div key={`${f.case}-${idx}`} className="border border-rose-100 bg-rose-50/50 rounded p-2 mb-2 text-xs">
                  <div className="flex items-center gap-2">
                    <span className="text-ink-800 font-medium">{f.case}</span>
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
                  <div className="text-rose-600 mt-1">{f.error}</div>
                  {f.triageBy && <div className="mt-0.5 text-[10px] text-ink-400">已由 {f.triageBy} 改判</div>}
                </div>
              ))}
              <div className="text-[10px] text-ink-400">执行失败已自动生成缺陷草稿（缺陷管理 → 待确认草稿）；此处可针对单条失败补充提单。</div>
            </div>

            {detail.details && detail.details.length > 0 && (
              <div>
                <div className="text-xs font-medium mb-2">逐条明细（{detail.details.length} 条）</div>
                <div className="space-y-1.5">
                  {detail.details.map((d: ApiReportDetail) => (
                    <div key={d.caseId} className="flex items-center gap-2 text-xs border border-ink-100 rounded px-2 py-1.5">
                      <Tag t={d.verdict} c={VERDICT_COLOR[d.verdict] ?? "gray"} dot={false} />
                      <span className="text-ink-400 shrink-0">{d.caseId}</span>
                      <span className="text-ink-700 truncate flex-1" title={d.title}>{d.title}</span>
                      {d.http !== null && d.http !== undefined && <span className="text-ink-400 shrink-0">HTTP {d.http}</span>}
                      {d.detail && <span className="text-ink-400 truncate max-w-40" title={d.detail}>{d.detail}</span>}
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
      </DetailDrawer>
    </div>
  );
}
