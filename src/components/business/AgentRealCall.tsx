import { useEffect, useMemo, useRef, useState } from "react";
import { agentEvalApi } from "@/api";
import type { AgentChatResult } from "@/api/types";
import { Btn, Card, Tag, Textarea } from "@/components/ui";
import { AgentTraceTimeline } from "./AgentTraceTimeline";

export function AgentRealCall({ pid, targetId, canRun }: { pid: string; targetId: string; canRun: boolean }) {
  const api = useMemo(() => agentEvalApi(pid), [pid]);
  const [message, setMessage] = useState("帮我推荐一款手机，并说明退货政策");
  const [running, setRunning] = useState(false), [result, setResult] = useState<AgentChatResult | null>(null), [error, setError] = useState("");
  const session = useRef<string | undefined>(undefined), attempt = useRef<{ message: string; id: string } | null>(null);
  const alive = useRef(true), busy = useRef(false);
  useEffect(() => { alive.current = true; return () => { alive.current = false; session.current = undefined; }; }, []);
  const reset = () => { session.current = undefined; attempt.current = null; setResult(null); setError(""); };
  async function submit() {
    if (!canRun || !targetId || !message.trim() || busy.current) return;
    busy.current = true; setRunning(true); setError("");
    const text = message.trim();
    if (attempt.current?.message !== text) attempt.current = { message: text, id: crypto.randomUUID() };
    try {
      const value = await api.chat({ targetId, sessionId: session.current, message: text, request_id: attempt.current.id, agent_type: "auto" });
      if (!alive.current) return;
      session.current = value.sessionId; attempt.current = null; setResult(value);
    } catch (e) { if (alive.current) setError(e instanceof Error ? e.message : "调用失败"); }
    finally { busy.current = false; if (alive.current) setRunning(false); }
  }
  return <Card title="电商 Agent 真实对话" extra={<Btn v="ghost" size="sm" disabled={running} onClick={reset}>开始新会话</Btn>}>
    <div className="space-y-3">
      <p className="text-xs text-ink-500">使用项目内目标的当前版本；会话与凭据由平台绑定项目和操作者。更换目标或版本后重新建立会话。</p>
      <Textarea aria-label="电商助手消息" value={message} onChange={e => setMessage(e.target.value)} rows={3} className="w-full" disabled={running} />
      <div className="flex items-center gap-3"><Btn disabled={!canRun || !targetId || !message.trim() || running} loading={running} onClick={() => void submit()}>{session.current ? "发送下一轮" : "发起真实调用"}</Btn>
        <span className="text-xs text-ink-500">{!canRun ? "当前角色仅可查看" : session.current ? "沿用当前平台会话" : "新会话"}</span></div>
      {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
      {result && <div className="space-y-3 border-t border-line pt-4">
        <div className="flex flex-wrap items-center gap-2"><Tag t={result.response.status} c={result.response.status === "ok" ? "blue" : "amber"} /><Tag t={result.response.agent_type} /><span className="text-xs text-ink-500">{result.latencyMs} ms · 执行状态不等于测评结论</span></div>
        <p className="whitespace-pre-wrap rounded border border-line p-3 text-sm leading-6">{result.response.answer}</p>
        {result.response.action && <p className="text-xs text-amber-700">待处理动作：{result.response.action.summary}。请在电商端核对完整参数并确认；本页不会代替用户确认交易。</p>}
        <AgentTraceTimeline trace={result.trace} />
      </div>}
    </div>
  </Card>;
}
