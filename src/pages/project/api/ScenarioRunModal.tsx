import type { ApiExecution } from "@/api/types";
import { Btn, Modal, Tag } from "@/components/ui";
import { ExecutionHistory } from "./ExecutionHistory";

const TONE: Record<string, "green" | "red" | "amber" | "gray"> = {
  通过: "green", 已执行: "green", 不符: "red", 失败: "red", 无法执行: "red", 错误: "red", 跳过: "gray",
};

/** 场景执行结果：按步骤展示请求/响应/断言。 */
export function ScenarioRunModal({ report, open, onClose, scenarioId, onSelectReport }: {
  report: ApiExecution | null;
  open: boolean;
  onClose: () => void;
  scenarioId?: string;
  onSelectReport?: (report: ApiExecution) => void;
}) {
  if (!report) return null;
  return (
    <Modal open={open} title={`场景执行 · ${report.name}`} onClose={onClose} width="max-w-4xl"
      footer={<Btn v="ghost" onClick={onClose}>关闭</Btn>}>
      <div className="space-y-3">
        <div className="flex flex-wrap items-center gap-2 text-[11px]">
          <Tag t={report.status ?? report.result} c={TONE[report.status ?? ""] ?? "gray"} />
          <span className="text-ink-600">通过 {report.passed}/{report.total}</span>
          {report.skipped ? <span className="text-ink-500">跳过 {report.skipped}</span> : null}
          <span className="text-ink-500">{report.duration}</span>
          <span className="text-ink-400">{report.startedAt ?? report.createdAt}</span>
        </div>
        <div className="space-y-2">
          {(report.details ?? []).map((detail) => (
            <div key={detail.stepId || detail.caseId} className="rounded-xl border border-line px-3 py-2">
              <div className="flex flex-wrap items-center gap-2">
                <Tag t={detail.verdict} c={TONE[detail.verdict] ?? "gray"} dot={false} />
                <span className="text-[11px] font-medium text-ink-800">{detail.title || detail.name}</span>
                <code className="font-mono text-[10px] text-ink-500">{detail.endpoint || (detail.request ? `${detail.request.method} ${detail.request.path}` : "")}</code>
                {detail.http != null && <span className="text-[10px] text-ink-400">HTTP {detail.http}</span>}
                {detail.elapsedMs ? <span className="text-[10px] text-ink-400">{detail.elapsedMs}ms</span> : null}
              </div>
              {detail.detail && <div className="mt-1 text-[10px] text-rose-600">{detail.detail}</div>}
              {(detail.assertions ?? []).length > 0 && (
                <div className="mt-1 space-y-0.5">
                  {(detail.assertions ?? []).map((assertion, index) => (
                    <div key={index} className="flex items-center gap-1.5 font-mono text-[10px]">
                      <span className={assertion.pass ? "text-emerald-600" : "text-rose-600"}>{assertion.pass ? "✓" : "✗"}</span>
                      <span className="text-ink-400">{assertion.type}</span>
                      <span className="text-ink-600">{assertion.expression}</span>
                      <span className="text-ink-400">期望 {assertion.expected}</span>
                      {!assertion.pass && <span className="text-rose-600">实际 {assertion.actual}</span>}
                    </div>
                  ))}
                </div>
              )}
              {detail.response?.body && (
                <details className="mt-1">
                  <summary className="cursor-pointer text-[10px] text-ink-400">响应体</summary>
                  <pre className="mt-1 max-h-32 overflow-auto rounded bg-slate-900 p-2 text-[10px] text-emerald-300">{detail.response.body}</pre>
                </details>
              )}
            </div>
          ))}
        </div>
        <ExecutionHistory scenarioId={scenarioId} refreshKey={report.startedAt ?? report.createdAt ?? ""}
          onSelect={(item) => onSelectReport?.(item)} />
      </div>
    </Modal>
  );
}
