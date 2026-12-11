import { useState } from "react";
import type { ApiReportDetail, ScenarioDebugResult, ScenarioRepairAction } from "@/api/types";
import { Btn, Modal, Tag } from "@/components/ui";
import { JsonViewerModal } from "./JsonViewerModal";

type Tone = "green" | "red" | "amber" | "gray" | "blue";
const VERDICT_TONE: Record<string, Tone> = {
  通过: "green", 已执行: "blue", 不符: "red", 无法执行: "red", 失败: "red", 跳过: "gray",
};

function showValue(value: unknown): string {
  if (value === null || value === undefined) return "—";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}

/** JSON 文本/对象统一缩进展示；无法解析时原样返回。 */
function pretty(value: unknown): string {
  if (value === null || value === undefined) return "—";
  if (typeof value === "string") {
    try {
      return JSON.stringify(JSON.parse(value), null, 2);
    } catch {
      return value;
    }
  }
  return JSON.stringify(value, null, 2);
}

/** 场景单步调试结果：逐步展示请求、响应、断言与变量提取。 */
export function ScenarioDebugModal({ open, result, onClose, onRerun, rerunning,
  onRepair, repairing, repairActions = [] }: {
  open: boolean;
  result: ScenarioDebugResult | null;
  onClose: () => void;
  onRerun?: (through: boolean) => void;
  rerunning?: boolean;
  onRepair?: () => void;
  repairing?: boolean;
  repairActions?: ScenarioRepairAction[];
}) {
  const [viewerBody, setViewerBody] = useState("");
  if (!result) return null;
  const targetOffset = result.targetIndex - result.startIndex;
  const targetVerdict = result.steps[targetOffset]?.verdict ?? "";
  const targetFailed = !["通过", "已执行"].includes(targetVerdict);
  return (
    <>
      <Modal open={open} title={`步骤调试 · ${result.through ? `运行到步骤 ${result.targetIndex}` : `仅运行步骤 ${result.targetIndex}`}`}
        onClose={onClose} width="max-w-3xl" footer={<>
          {onRepair && targetFailed && (
            <Btn loading={repairing} onClick={onRepair}>一键修复并重跑</Btn>
          )}
          {onRerun && (
            <Btn v="secondary" loading={rerunning} onClick={() => onRerun(!result.through)}>
              {result.through ? "仅运行本步" : "运行到本步（带前置变量）"}
            </Btn>
          )}
          <Btn v="ghost" onClick={onClose}>关闭</Btn>
        </>}>
        <div className="max-h-[70vh] space-y-2 overflow-y-auto pr-1">
          <div className="text-[11px] text-ink-500">
            {result.through ? "已先执行前置步骤以带出变量；" : "仅执行目标步骤，引用未提取的变量会直接提示；"}
            本次调试不写入执行记录。
          </div>
          {repairActions.length > 0 && (
            <div className="rounded-lg border border-brand-200 bg-brand-50/40 px-3 py-2 text-[11px] text-ink-600">
              <div className="mb-0.5 font-medium text-ink-700">最近一次修复</div>
              {repairActions.map((action, index) => <div key={index}>· {action.description}</div>)}
            </div>
          )}
          {Object.keys(result.variables).length > 0 && (
            <div className="rounded-lg bg-ink-50 px-3 py-2 text-[11px]">
              <span className="text-ink-400">当前变量：</span>
              {Object.entries(result.variables).map(([name, value]) => (
                <span key={name} className="mr-2 inline-block font-mono text-ink-700">
                  {name}={showValue(value)}
                </span>
              ))}
            </div>
          )}
          {result.steps.map((step: ApiReportDetail, index) => (
            <div key={step.stepId ?? index}
              className={index === targetOffset
                ? "rounded-lg border border-brand-200 bg-brand-50/30 px-3 py-2"
                : "rounded-lg border border-line px-3 py-2"}>
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-[10px] text-ink-400">步骤 {result.startIndex + index}</span>
                <Tag t={step.verdict} c={VERDICT_TONE[step.verdict] ?? "gray"} dot={false} />
                <span className="text-[12px] font-medium text-ink-800">{step.name}</span>
                <code className="min-w-0 flex-1 truncate font-mono text-[10px] text-ink-500">{step.endpoint}</code>
                {step.http != null && <span className="text-[10px] text-ink-400">HTTP {step.http}</span>}
                <span className="text-[10px] text-ink-400">{step.elapsedMs ?? 0}ms</span>
                {index === targetOffset && <Tag t="本次调试目标" c="blue" dot={false} />}
              </div>
              {step.detail && <div className="mt-1 text-[11px] text-rose-600">{step.detail}</div>}
              {step.request && (
                <div className="mt-1.5 rounded bg-ink-50 px-2 py-1 text-[10px]">
                  <div>
                    <span className="text-ink-400">请求 </span>
                    <span className="font-mono text-ink-700">
                      {step.request.method} {step.request.path}{step.request.query ?? ""}
                    </span>
                  </div>
                  <pre className="mt-1 max-h-28 overflow-auto font-mono text-[10px] text-ink-600">
                    {pretty(step.request.body)}
                  </pre>
                </div>
              )}
              {step.response && (
                <div className="mt-1 rounded bg-ink-50 px-2 py-1 text-[10px]">
                  <div className="flex items-center justify-between gap-2">
                    <span>
                      <span className="text-ink-400">响应 </span>
                      <span className="font-mono text-ink-700">HTTP {step.response.http} · code={String(step.response.code ?? "-")}</span>
                    </span>
                    {step.response.body && (
                      <Btn v="ghost" size="sm" onClick={() => setViewerBody(step.response?.body ?? "")}>格式化查看</Btn>
                    )}
                  </div>
                  {step.response.body && (
                    <pre className="mt-1 max-h-32 overflow-auto font-mono text-[10px] text-ink-600">{pretty(step.response.body)}</pre>
                  )}
                </div>
              )}
              {(step.extractions ?? []).length > 0 && (
                <div className="mt-1 space-y-0.5 rounded bg-ink-50 px-2 py-1 text-[10px]">
                  <div className="text-ink-400">变量提取</div>
                  {(step.extractions ?? []).map((item) => (
                    <div key={item.name} className="flex flex-wrap items-center gap-1.5">
                      <Tag t={item.ok ? "已提取" : "未提取"} c={item.ok ? "green" : "red"} dot={false} />
                      <span className="font-mono text-ink-700">{item.name}</span>
                      <span className="font-mono text-ink-400">{item.expression}</span>
                      <span className="font-mono text-ink-700">= {showValue(item.value)}</span>
                    </div>
                  ))}
                </div>
              )}
              {(step.assertions ?? []).length > 0 && (
                <div className="mt-1 space-y-0.5 text-[10px]">
                  {step.assertions!.map((assertion, assertionIndex) => (
                    <div key={assertionIndex} className="flex flex-wrap items-center gap-1.5 font-mono">
                      <span className={assertion.pass ? "text-emerald-600" : "text-rose-600"}>{assertion.pass ? "✓" : "✗"}</span>
                      <span className="text-ink-400">{assertion.type}</span>
                      <span className="text-ink-600">{assertion.expression}</span>
                      <span className="text-ink-400">期望 {assertion.expected}</span>
                      {!assertion.pass && <span className="text-rose-600">实际 {assertion.actual}</span>}
                    </div>
                  ))}
                </div>
              )}
              {(step.execLog ?? []).length > 0 && (
                <details className="mt-1 rounded bg-ink-50 px-2 py-1">
                  <summary className="cursor-pointer text-[10px] font-medium text-ink-500">执行日志（{step.execLog!.length}）</summary>
                  <pre className="mt-1 max-h-32 overflow-auto text-[9px] leading-4 text-ink-600">{step.execLog!.join("\n")}</pre>
                </details>
              )}
            </div>
          ))}
        </div>
      </Modal>
      <JsonViewerModal open={!!viewerBody} onClose={() => setViewerBody("")}
        title="接口返回结果（格式化）" body={viewerBody} />
    </>
  );
}
