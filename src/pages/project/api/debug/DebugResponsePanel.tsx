import type { ApiResponse } from "@/api/types";
import { Btn, Tag } from "@/components/ui";

function prettyBody(text: string): string {
  const raw = (text || "").trim();
  if (!raw) return raw;
  try { return JSON.stringify(JSON.parse(raw), null, 2); } catch { return text; }
}

/** 调试面板右侧响应区：与最新请求并排展示，发送前展示空态。 */
export function DebugResponsePanel({ res, prettyJson, onTogglePretty }: {
  res: ApiResponse | null;
  prettyJson: boolean;
  onTogglePretty: () => void;
}) {
  return (
    <section className="flex min-h-[220px] min-w-0 flex-col overflow-hidden rounded-xl border border-line bg-white shadow-card">
      <div className="flex flex-wrap items-center gap-2 border-b border-ink-100 bg-ink-50/40 px-4 py-2.5">
        <span className="text-[12px] font-semibold text-ink-800">响应</span>
        {res ? (
          <>
            <span className="flex-1" />
            {res.protocol && (
              <Tag t={res.protocol === "websocket" ? "WebSocket" : res.protocol === "grpc" ? "gRPC"
                : res.protocol === "thrift" ? "Thrift" : res.protocol === "dubbo" ? "Dubbo" : "HTTP"} c="blue" dot={false} />
            )}
            <Tag t={`${res.status} ${res.statusText}`}
              c={res.status === 200 || res.status === 101
                || ((res.protocol === "grpc" || res.protocol === "thrift" || res.protocol === "dubbo") && res.status === 0)
                ? "green" : "red"} />
            <span className="text-[10px] text-ink-500">{res.timeMs}ms</span>
            <span className="text-[10px] text-ink-500">{res.sizeKb}KB</span>
            <span className={`text-[10px] ${res.assertionsPassed === res.assertionsTotal ? "text-emerald-600" : "text-rose-600"}`}>
              断言 {res.assertionsPassed}/{res.assertionsTotal}
            </span>
            <Btn v="ghost" size="sm" onClick={onTogglePretty}>{prettyJson ? "原始" : "格式化"}</Btn>
          </>
        ) : (
          <span className="flex-1" />
        )}
      </div>
      {!res ? (
        <div className="flex flex-1 flex-col items-center justify-center gap-1 px-4 py-10 text-center">
          <div className="text-[12px] font-medium text-ink-500">尚未发送请求</div>
          <div className="text-[11px] text-ink-400">选择左侧接口或填写 URL 后点击发送，响应结果会显示在这里</div>
        </div>
      ) : (
        <div className="min-h-0 flex-1 space-y-2 p-4">
          {res.detail && <div className="rounded-lg bg-rose-50 px-3 py-2 text-[11px] text-rose-700">{res.detail}</div>}
          {res.messages && res.messages.length > 0 && <div className="text-[10px] text-ink-400">收到 {res.messages.length} 条消息</div>}
          {res.body ? (
            <pre className="max-h-[480px] overflow-auto rounded-lg bg-slate-900 p-3 font-mono text-[11px] leading-5 text-emerald-300">
              {prettyJson ? prettyBody(res.body) : res.body}
            </pre>
          ) : <div className="py-8 text-center text-[11px] text-ink-400">响应体为空</div>}
        </div>
      )}
    </section>
  );
}
