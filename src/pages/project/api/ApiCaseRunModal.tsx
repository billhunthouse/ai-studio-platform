import type { ApiExecution, CaseRunReport } from "@/api/types";
import { Btn, Modal, Tag } from "@/components/ui";
import { ExecutionHistory } from "./ExecutionHistory";

/** 单用例运行结果：结论、HTTP/耗时、断言逐项与响应体 + 该用例最近执行记录。 */
export function ApiCaseRunModal({ report, open, onClose, caseId, refreshKey = "", onSelectReport }: {
  report: CaseRunReport | null;
  open: boolean;
  onClose: () => void;
  caseId?: string;
  refreshKey?: string;
  onSelectReport?: (report: ApiExecution) => void;
}) {
  if (!report) return null;
  const assertions = report.assertionResults ?? [];
  const passed = assertions.filter((item) => item.pass).length;
  const response = report.response;
  const checkpoints = report.review?.checkpoints ?? [];
  return (
    <Modal open={open} title="用例执行结果" onClose={onClose} width="max-w-3xl"
      footer={<Btn v="ghost" onClick={onClose}>关闭</Btn>}>
      <div className="space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          <Tag t={report.verdict ?? "—"} c={report.verdict === "通过" ? "green" : "red"} />
          {report.actual?.http != null && <span className="text-[11px] text-ink-600">HTTP {report.actual.http}</span>}
          {report.elapsedMs != null && <span className="text-[11px] text-ink-500">{report.elapsedMs}ms</span>}
          <span className="text-[11px] text-ink-500">断言 {passed}/{assertions.length} 通过</span>
        </div>
        {report.detail && <div className="rounded-lg bg-rose-50 px-3 py-2 text-[11px] text-rose-700">{report.detail}</div>}
        {assertions.length > 0 && (
          <div>
            <div className="mb-1 text-[11px] font-medium text-ink-700">断言结果</div>
            <div className="space-y-0.5">
              {assertions.map((assertion, index) => (
                <div key={index} className="flex items-center gap-1.5 font-mono text-[10px]">
                  <span className={assertion.pass ? "text-emerald-600" : "text-rose-600"}>{assertion.pass ? "✓" : "✗"}</span>
                  <span className="text-ink-400">{assertion.type}</span>
                  <span className="text-ink-600">{assertion.expression}</span>
                  <span className="text-ink-400">期望 {assertion.expected}</span>
                  {!assertion.pass && <span className="text-rose-600">实际 {assertion.actual}</span>}
                </div>
              ))}
            </div>
          </div>
        )}
        {(report.middlewareResults ?? []).length > 0 && (
          <div>
            <div className="mb-1 text-[11px] font-medium text-ink-700">中间件校验明细</div>
            <div className="space-y-1">
              {(report.middlewareResults ?? []).map((item, index) => (
                <div key={index} className="rounded-lg border border-ink-100 px-2 py-1.5 text-[10px]">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <Tag t={item.status} c={item.status === "通过" ? "green" : item.status === "未执行" ? "amber" : "red"} dot={false} />
                    <span className="text-ink-500">{item.type === "redis" ? "Redis" : "MQ"}</span>
                    <span className="font-mono text-ink-700">{item.target}</span>
                    <span className="text-ink-400">{item.command}</span>
                  </div>
                  <div className="mt-0.5 text-ink-500">期望 {item.expected || "—"} · 实际 {item.actual || "—"}</div>
                  {item.note && <div className="text-amber-600">{item.note}</div>}
                </div>
              ))}
            </div>
          </div>
        )}
        {checkpoints.length > 0 && (
          <div>
            <div className="mb-1 text-[11px] font-medium text-ink-700">分层校验（协议 / DB / 中间件）</div>
            <div className="space-y-0.5">
              {checkpoints.map((checkpoint, index) => (
                <div key={index} className="flex items-center gap-2 text-[10px]">
                  <Tag t={checkpoint.status} c={checkpoint.status === "通过" ? "green" : checkpoint.status === "未执行" ? "amber" : "red"} dot={false} />
                  <span className="shrink-0 text-ink-500">{checkpoint.layer}</span>
                  <span className="text-ink-600">{checkpoint.note}</span>
                </div>
              ))}
            </div>
          </div>
        )}
        {response?.body && (
          <div>
            <div className="mb-1 text-[11px] font-medium text-ink-700">响应体</div>
            <pre className="max-h-64 overflow-auto rounded-lg bg-slate-900 p-3 text-[11px] text-emerald-300">{response.body}</pre>
          </div>
        )}
        {(report.execLog ?? []).length > 0 && (
          <div>
            <div className="mb-1 text-[11px] font-medium text-ink-700">执行日志</div>
            <pre className="max-h-40 overflow-auto rounded-lg bg-ink-50 p-2 text-[10px] text-ink-600">{(report.execLog ?? []).join("\n")}</pre>
          </div>
        )}
        <ExecutionHistory caseId={caseId} refreshKey={refreshKey}
          onSelect={(item) => onSelectReport?.(item)} />
      </div>
    </Modal>
  );
}
