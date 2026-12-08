import type { ChatMessage } from "@/api/types";
import { ChatArtifactLinks, ConfirmCardView, MdView } from "@/components/business";
import { cx } from "@/lib/cx";

/** 对话消息气泡：区分用户/助手/等待态，助手消息含引用、工具调用、Token、产物出口与确认卡 */
export function ChatMessageBubble({
  m,
  projectId,
  waitSec,
  onConfirmSubmit,
  onConfirmSkip,
  onConfirmPark,
}: {
  m: ChatMessage;
  projectId: string;
  waitSec: number;
  onConfirmSubmit: (messageId: string, summary: string) => void;
  onConfirmSkip: (messageId: string) => void;
  onConfirmPark: (messageId: string) => void;
}) {
  // 等待态气泡（尚未拿到响应）
  if (m.id.startsWith("pending-")) {
    return (
      <div className="max-w-[75%] px-3 py-2 rounded-lg text-xs bg-ink-100 text-ink-500">
        <span className="inline-flex items-center gap-1.5">
          <span className="animate-pulse">正在思考</span>
          <span className="text-[10px] text-ink-400">已等待 {waitSec}s{waitSec >= 10 ? "，正在调用工具或生成长回复" : ""}</span>
        </span>
      </div>
    );
  }
  return (
    <div className={cx("max-w-[75%] px-3 py-2 rounded-lg text-xs leading-relaxed", m.role === "user" ? "ml-auto bg-brand-500 text-white whitespace-pre-wrap" : "bg-ink-100 text-ink-800")}>
      {m.role === "assistant" ? <MdView text={m.content || "…"} /> : (m.content || "…")}
      {m.role === "assistant" && m.citations && m.citations.length > 0 && (
        <div className="mt-2 pt-2 border-t border-line/70 space-y-1">
          <div className="text-[10px] text-ink-500">引用来源</div>
          {m.citations.map((c) => (
            <div key={`${c.doc}-${c.chunk}`} className="flex justify-between gap-2 text-[11px] text-ink-500">
              <span className="truncate">{c.doc} · {c.chunk}</span>
              <span className="text-brand-600 shrink-0">{c.score.toFixed(2)}</span>
            </div>
          ))}
        </div>
      )}
      {m.role === "assistant" && m.toolCalls && m.toolCalls.length > 0 && (
        <div className="mt-2 pt-2 border-t border-line/70 text-[11px] text-ink-500">
          <div className="text-[10px] text-ink-500">工具调用</div>
          {m.toolCalls.map((t, i) => <div key={`${t.name}-${i}`} className="font-mono">{t.name}({t.args}) → {t.result}</div>)}
        </div>
      )}
      {m.role === "assistant" && m.usage && (
        <div className="mt-1 text-[10px] text-ink-500">Token：{m.usage.prompt} 输入 / {m.usage.completion} 输出</div>
      )}
      {m.role === "assistant" && <ChatArtifactLinks toolCalls={m.toolCalls} projectId={projectId} />}
      {m.role === "assistant" && m.confirm && (
        <div id={`confirm-card-${m.confirm.id}`}>
          <ConfirmCardView
            card={m.confirm}
            onSubmit={(summary) => onConfirmSubmit(m.id, summary)}
            onSkip={() => onConfirmSkip(m.id)}
            onPark={() => onConfirmPark(m.id)}
          />
        </div>
      )}
    </div>
  );
}
