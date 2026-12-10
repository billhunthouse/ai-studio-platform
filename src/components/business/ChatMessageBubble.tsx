import { Link } from "react-router-dom";
import type { ChatMessage } from "@/api/types";
import { profileApi } from "@/api";
import { useApp } from "@/store/app";
import { downloadText } from "@/lib/download";
import { ChatArtifactLinks, ConfirmCardView, MdView, StageProgress, deriveStages } from "@/components/business";
import { Icon } from "@/components/ui";
import { cx } from "@/lib/cx";

const CODE_EXT: Record<string, string> = { python: "py", py: "py", typescript: "ts", ts: "ts", javascript: "js", js: "js", yaml: "yaml", yml: "yml", java: "java", sql: "sql", json: "json", shell: "sh", bash: "sh" };

/** 对话消息气泡：区分用户/助手/等待态，助手消息含引用、工具调用、Token、产物出口与确认卡 */
export function ChatMessageBubble({
  m,
  projectId,
  conversationId,
  waitSec,
  onConfirmSubmit,
  onConfirmSkip,
  onConfirmPark,
}: {
  m: ChatMessage;
  projectId: string;
  conversationId?: string;
  waitSec: number;
  onConfirmSubmit: (messageId: string, summary: string) => void;
  onConfirmSkip: (messageId: string) => void;
  onConfirmPark: (messageId: string) => void;
}) {
  const { toast } = useApp();

  // 产物下载 + 登记（产物中心可见）：表格 → CSV，代码块 → 按语言扩展名
  const exportTable = (head: string[], rows: string[][], seq: number) => {
    const esc = (v: string) => `"${v.replace(/"/g, '""')}"`;
    downloadText(`表格-${Date.now()}.csv`, "﻿" + [head, ...rows].map((r) => r.map(esc).join(",")).join("\n"), "text/csv;charset=utf-8");
    if (conversationId) void profileApi.registerAsset({ name: `表格导出（${head.slice(0, 2).join("/")}）`, type: "表格", project: projectId, sourceConversationId: conversationId, sourceMessageId: m.id, sourceBlock: `table:${seq}` }).then(() => toast("已下载并登记到产物中心")).catch(() => undefined);
  };
  const exportCode = (code: string, lang: string, seq: number) => {
    const ext = CODE_EXT[lang] ?? "txt";
    downloadText(`代码-${Date.now()}.${ext}`, code);
    if (conversationId) void profileApi.registerAsset({ name: `代码片段（${lang || "text"}）`, type: "脚本", project: projectId, sourceConversationId: conversationId, sourceMessageId: m.id, sourceBlock: `code:${seq}` }).then(() => toast("已下载并登记到产物中心")).catch(() => undefined);
  };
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
      {m.role === "assistant" ? <MdView text={m.content || "…"} onExportTable={exportTable} onExportCode={exportCode} /> : (m.content || "…")}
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
      {m.role === "assistant" && (() => {
        const derived = deriveStages(m.toolCalls, !!m.confirm);
        return derived ? <StageProgress stages={derived.stages} current={derived.current} /> : null;
      })()}
      {m.role === "assistant" && <ChatArtifactLinks toolCalls={m.toolCalls} projectId={projectId} />}
      {m.role === "assistant" && m.content.includes("已提交审批") && (
        <div className="mt-2 flex items-center gap-2 border-t border-line/70 pt-2 text-[10px] text-ink-500">
          写操作已转人工审批：
          <Link to={`/project/${projectId}/tasks/approvals`} className="inline-flex items-center gap-1 rounded-full border border-brand-200 bg-brand-50 px-2 py-0.5 text-[11px] font-medium text-brand-600 hover:bg-brand-100">
            去待审批处理
            <Icon name="chevron-right" size={11} />
          </Link>
        </div>
      )}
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
