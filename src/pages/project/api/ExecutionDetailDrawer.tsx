import { useState, type ReactNode } from "react";
import type { ApiReport } from "@/api/types";
import { downloadText } from "@/lib/download";
import { Btn, Progress, Tag } from "@/components/ui";
import { DetailDrawer } from "@/components/business";
import { BackendLogModal } from "./BackendLogModal";
import { ExecutionReportTree } from "./ExecutionReportTree";

/** 归因展示精简：只取第一句并限长，兼容旧报告里已落库的长文本。 */
function concise(text: string | undefined, limit: number): string {
  const first = (text || "").split(/[。；;]/)[0].trim();
  return first.length > limit ? `${first.slice(0, limit)}…` : first;
}

type TagColor = "green" | "red" | "amber" | "gray" | "blue";
const CLUSTER_COLOR: Record<string, TagColor> = {
  鉴权: "amber", 路由: "amber", 请求参数: "blue", 服务端: "red", 网络: "red", 断言: "gray",
};
const CLUSTER_HINT: Record<string, string> = {
  网络: "请求未发出或连接失败，检查环境地址与网络连通性",
  鉴权: "401/403 或未授权业务码，检查令牌、角色与登录态",
  路由: "404，接口不存在或路径发生漂移",
  服务端: "5xx，目标服务内部异常，查看服务端日志与 traceId",
  请求参数: "4xx，参数校验或请求格式不合法",
  断言: "请求成功但业务码、字段或数据一致性判定不符",
};

/** 执行记录详情：通过率、聚类、三分法、AI 归因与逐条请求/响应/断言。 */
export function ExecutionDetailDrawer({ report, open, onClose, analyzing = false, onAnalyze, onRetriage, onFileDraft, readOnly = false, extraFooter }: {
  report: ApiReport | null;
  open: boolean;
  onClose: () => void;
  analyzing?: boolean;
  onAnalyze?: (reportId: string, refresh?: boolean) => void;
  onRetriage?: (report: ApiReport, index: number, triage: string) => void;
  onFileDraft?: (report: ApiReport, caseName: string, error: string) => void;
  /** 只读：隐藏归因、改判与提单动作（用于执行记录内嵌查看）。 */
  readOnly?: boolean;
  /** 额外底部动作（如 Allure 报告入口）。 */
  extraFooter?: ReactNode;
}) {
  const [logOpen, setLogOpen] = useState(false);
  if (!report) return <DetailDrawer open={false} title="" onClose={onClose} />;
  const triageCounts = { 缺陷候选: 0, 测试数据问题: 0, 环境问题: 0 } as Record<string, number>;
  for (const failure of report.failures) triageCounts[failure.triage || "缺陷候选"] += 1;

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
      footer={<>
        {extraFooter}
        <Btn v="ghost" onClick={() => {
          downloadText(`${report.name}.json`, JSON.stringify(report, null, 2), "application/json");
        }}>导出报告</Btn>
      </>}
    >
      <div className="space-y-4">
        <div>
          <div className="mb-1 text-xs text-ink-500">通过率</div>
          <Progress value={report.total > 0 ? Math.round((report.passed / report.total) * 100) : 0} />
          <div className="mt-1 text-[11px] text-ink-500">
            {report.passed} 通过 · {report.total - report.passed} 失败{report.skipped ? ` · ${report.skipped} 跳过` : ""}
          </div>
        </div>

        {report.coverage && (
          <div className="rounded-lg border border-line p-3">
            <div className="mb-2 flex items-center justify-between">
              <div className="text-xs font-medium">代码覆盖率</div>
              <Tag t={report.coverage.scope} c="blue" dot={false} />
            </div>
            <div className="grid grid-cols-2 gap-2 text-[11px] sm:grid-cols-4">
              <div><div className="text-ink-400">状态</div><div className="mt-0.5 font-medium">{report.coverage.status}</div></div>
              <div><div className="text-ink-400">行覆盖</div><div className="mt-0.5 font-medium">{report.coverage.linePercent}%</div></div>
              <div><div className="text-ink-400">方法覆盖</div><div className="mt-0.5 font-medium">{report.coverage.methodPercent}%</div></div>
              <div><div className="text-ink-400">接口链路</div><div className="mt-0.5 font-medium">{report.coverage.endpointsCovered}/{report.coverage.endpointsTotal}</div></div>
            </div>
            <div className="mt-2 text-[10px] text-ink-400">
              {report.coverage.targetName} · 采集 {report.coverage.collectedAt} · 探针 {report.coverage.probeVersion || "—"}
              {report.coverageRunId ? ` · 运行 ${report.coverageRunId}` : ""}
            </div>
            <div className="mt-1 text-[10px] text-ink-500">{report.coverage.note}</div>
          </div>
        )}

        {report.clusters && Object.keys(report.clusters).length > 0 && (
          <div>
            <div className="mb-2 flex items-center justify-between">
              <div className="text-xs font-medium">失败分类原因</div>
              <span className="text-[10px] text-ink-400">规则判定，点击执行明细中的分类可筛选</span>
            </div>
            <div className="grid gap-1.5 sm:grid-cols-2">
              {Object.entries(report.clusters).map(([category, count]) => (
                <div key={category} className={category === "服务端" ? "rounded-md border border-rose-100 bg-rose-50/50 px-2.5 py-1.5" : "rounded-md border border-line bg-ink-50/50 px-2.5 py-1.5"}>
                  <div className="flex items-center gap-2">
                    <Tag t={category} c={CLUSTER_COLOR[category] ?? "gray"} dot={false} />
                    <span className="text-[10px] text-ink-500">{count} 条</span>
                  </div>
                  <div className="mt-0.5 text-[10px] leading-4 text-ink-500">{CLUSTER_HINT[category] || "失败原因待确认"}</div>
                </div>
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
              <div className="text-xs font-medium">归因分析</div>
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
                <div className="rounded-md bg-ink-50 px-2.5 py-1.5 text-[12px] font-medium text-ink-800">
                  {concise(report.aiAnalysis.summary, 100)}
                </div>
                {(report.aiAnalysis.categories ?? []).map((category) => (
                  <div key={category.category} className="flex items-start gap-2">
                    <Tag t={category.category} c={CLUSTER_COLOR[category.category] ?? "gray"} dot={false} />
                    <div className="min-w-0 flex-1 space-y-1">
                      <div className="line-clamp-2 text-[11px] leading-5 text-ink-700">
                        {concise(category.explanation, 140)}
                      </div>
                      {category.suggestions.length > 0 && (
                        <div className="flex flex-wrap gap-1">
                          {category.suggestions.slice(0, 3).map((suggestion, index) => (
                            <span key={index} title={suggestion}
                              className="rounded bg-ink-50 px-1.5 py-0.5 text-[10px] text-ink-600">
                              {suggestion}
                            </span>
                          ))}
                        </div>
                      )}
                    </div>
                  </div>
                ))}
                <div className="text-[10px] text-ink-400">生成于 {report.aiAnalysis.generatedAt} · AI 解释仅供参考，判定以规则聚类为准</div>
              </div>
            )}
          </div>
        )}

        <div>
          <div className="mb-2 flex items-center justify-between">
            <div className="text-xs font-medium">执行明细</div>
            <span className="text-[10px] text-ink-400">接口 → 用例 → 校验点</span>
          </div>
          <ExecutionReportTree report={report} readOnly={readOnly}
            onRetriage={onRetriage} onFileDraft={onFileDraft} />
        </div>

        <div className="flex items-center justify-between">
          <span className="text-[10px] text-ink-400">执行失败已自动生成缺陷草稿（缺陷管理 → 待确认草稿）；此处可针对单条失败补充提单。</span>
          <Btn v="ghost" size="sm" onClick={() => setLogOpen(true)}>查看后台日志</Btn>
        </div>
      </div>
      <BackendLogModal open={logOpen} onClose={() => setLogOpen(false)} />
    </DetailDrawer>
  );
}
