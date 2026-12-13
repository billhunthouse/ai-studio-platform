import type { AgentEvalTrace } from "@/api/types";
import { Empty, Tag } from "@/components/ui";

const LABELS: Record<string, string> = {
  start: "开始运行", finish: "结束运行", classify: "意图识别", classification: "意图识别", plan: "任务计划",
  step_start: "子任务开始", step_finish: "子任务结束", llm: "模型调用", tool: "工具调用", tool_start: "工具开始", tool_end: "工具结束",
  retrieval: "知识召回", rerank: "知识重排", citation: "引用核验", fallback: "降级记录", error: "运行异常",
};

export function AgentTraceTimeline({ trace }: { trace?: AgentEvalTrace | null }) {
  if (!trace?.events.length) return <Empty text="没有可核验的执行事件" className="h-32" />;
  return <div className="space-y-2">
    <p className="break-all font-mono text-[10px] text-ink-500">Trace {trace.trace_id}</p>
    {trace.events.map((event, index) => {
      const meta = { ...event.metadata, ...event };
      const status = String(meta.status ?? event.status ?? "");
      const failed = status === "error" || status === "failed" || meta.success === false;
      return <div key={`${event.sequence ?? index}-${event.event}`} className="rounded border border-line bg-ink-50/40 p-3">
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <span className="text-ink-400">{index + 1}</span><b>{LABELS[event.event] || event.event}</b>
          {status && <Tag t={status} c={failed ? "red" : "gray"} />}
          {meta.model ? <span className="text-ink-500">{String(meta.model)}</span> : null}
          {meta.name ? <span>{String(meta.name)}</span> : null}
          {typeof meta.duration_ms === "number" && <span className="ml-auto text-ink-500">{meta.duration_ms} ms</span>}
        </div>
        {event.event === "llm" && <p className="mt-1 text-[11px] text-ink-500">输入 Token：{typeof meta.prompt_tokens === "number" ? meta.prompt_tokens : "未提供"} · 输出 Token：{typeof meta.completion_tokens === "number" ? meta.completion_tokens : "未提供"}</p>}
        <details className="mt-2"><summary className="cursor-pointer text-[11px] text-brand-600">查看脱敏执行证据</summary>
          <pre className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap break-all rounded bg-ink-900 p-3 text-[11px] text-white">{JSON.stringify(event, null, 2)}</pre>
        </details>
      </div>;
    })}
  </div>;
}
