import { useState } from "react";
import { flowApi } from "@/api";
import type { FlowRun } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { Btn, Card, Empty, Modal, Tag } from "@/components/ui";

const STATUS_LABEL: Record<string, string> = { running: "运行中", paused_human: "待人工介入", passed: "已通过", failed: "失败", degraded: "已降级" };
const STATUS_TONE: Record<string, "blue" | "amber" | "green" | "red" | "gray"> = { running: "blue", paused_human: "amber", passed: "green", failed: "red", degraded: "gray" };
const L_TONE: Record<string, "gray" | "amber" | "green"> = { L1: "gray", L2: "amber", L3: "green" };
const SEVERITY_LABEL: Record<string, string> = { blocker: "阻断", major: "中危", minor: "低危", suggest: "建议" };

export function FlowRuns() {
  const { data, reload } = useAsync(() => flowApi.runs(), [], [] as FlowRun[]);
  const [detail, setDetail] = useState<FlowRun | null>(null);
  const { toast } = useApp();

  const openDetail = async (id: string) => setDetail(await flowApi.runDetail(id));

  const intervene = async (action: string, label: string) => {
    if (!detail) return;
    const reason = window.prompt(`「${label}」的处理原因`);
    if (reason === null) return;
    try {
      const run = await flowApi.intervene(detail.id, { reason, action });
      setDetail(await flowApi.runDetail(run.id));
      toast(`已${label}，当前状态：${STATUS_LABEL[run.status]}`);
      reload();
    } catch (err) { toast(err instanceof Error ? err.message : "操作失败"); }
  };

  return (
    <div>
      {data.length === 0 ? <Card><Empty text="暂无流程运行记录，到「流程模板」发起一次运行" /></Card> : (
        <Card title="流程运行记录">
          <table className="w-full text-xs">
            <thead><tr className="bg-ink-50 text-ink-500 text-left">
              <th className="px-3 py-2">流程</th><th className="px-3 py-2">等级</th><th className="px-3 py-2">状态</th>
              <th className="px-3 py-2">规范命中</th><th className="px-3 py-2">人工干预</th><th className="px-3 py-2">发起人</th><th className="px-3 py-2">开始时间</th>
            </tr></thead>
            <tbody>
              {data.map((r) => (
                <tr key={r.id} className="border-t border-ink-100 hover:bg-ink-50 cursor-pointer" onClick={() => void openDetail(r.id)}>
                  <td className="px-3 py-2">{r.templateName}</td>
                  <td className="px-3 py-2"><Tag t={r.lLevel} c={L_TONE[r.lLevel]} /></td>
                  <td className="px-3 py-2"><Tag t={STATUS_LABEL[r.status]} c={STATUS_TONE[r.status]} /></td>
                  <td className="px-3 py-2">{r.ruleHits.reduce((s, rh) => s + rh.hits.length, 0)} 条</td>
                  <td className="px-3 py-2">{r.interventions.length} 次</td>
                  <td className="px-3 py-2">{r.startedBy}</td>
                  <td className="px-3 py-2 text-ink-500">{r.startedAt.slice(0, 16).replace("T", " ")}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}

      <Modal open={!!detail} title={detail ? `${detail.templateName} · ${STATUS_LABEL[detail.status]}` : ""} onClose={() => setDetail(null)} width="max-w-3xl"
        footer={detail?.status === "paused_human" ? (
          <>
            <Btn v="danger" onClick={() => void intervene("abort", "终止")}>终止</Btn>
            <Btn v="secondary" onClick={() => void intervene("downgrade_l2", "降级为 L2")}>降为 L2 继续</Btn>
            <Btn v="secondary" onClick={() => void intervene("downgrade_l1", "降级为 L1")}>降为 L1</Btn>
            <Btn onClick={() => void intervene(detail.lLevel === "L3" ? "resume_l3" : "resume", "人工确认后继续")}>确认并继续</Btn>
          </>
        ) : undefined}>
        {detail && (
          <div className="text-xs space-y-4">
            {detail.conclusion && <div className="rounded-lg bg-emerald-50 text-emerald-700 p-3">{detail.conclusion}</div>}

            <div>
              <div className="font-medium text-ink-700 mb-2">节点执行</div>
              {detail.nodeResults.map((n, i) => (
                <div key={i} className="flex items-center gap-2 py-1.5 border-t border-ink-100">
                  <Tag t={{ passed: "通过", violated: "违规", failed: "失败", waiting: "待复核", auto_passed: "自动通过" }[n.status] ?? n.status}
                    c={n.status === "passed" || n.status === "auto_passed" ? "green" : n.status === "waiting" ? "amber" : "red"} />
                  <span>{n.name}</span>
                  <span className="text-ink-500">{n.message}</span>
                  {n.traceId && <span className="ml-auto font-mono text-ink-400">{n.traceId}</span>}
                </div>
              ))}
            </div>

            {detail.ruleHits.some((r) => r.hits.length > 0) && (
              <div>
                <div className="font-medium text-ink-700 mb-2">规范规则命中明细</div>
                {detail.ruleHits.flatMap((rh) => rh.hits.map((h, i) => (
                  <div key={`${rh.nodeId}-${i}`} className="flex items-center gap-2 py-1 border-t border-ink-100">
                    <Tag t={SEVERITY_LABEL[h.severity] ?? h.severity} c={h.severity === "blocker" ? "red" : h.severity === "major" ? "amber" : "gray"} />
                    <span>{h.ruleName}</span>
                    <span className="text-ink-500">{h.message}</span>
                  </div>
                )))}
              </div>
            )}

            {detail.trace && detail.trace.length > 0 && (
              <div>
                <div className="font-medium text-ink-700 mb-2">链路追溯（引用资源快照）</div>
                {detail.trace.map((t, i) => (
                  <div key={i} className="flex items-center gap-2 py-1 border-t border-ink-100 text-ink-600">
                    <Tag t={t.kind === "mcp" ? "MCP" : "Skill"} c="blue" dot={false} />
                    <span>{t.name}@{t.version}</span>
                    <span className="text-ink-500">上架状态：{t.onlineStatus ?? "—"} · 扫描：{t.scanVerdict ?? "—"}</span>
                  </div>
                ))}
                {(detail.mcpInvokes ?? []).map((inv) => (
                  <div key={inv.id} className="flex items-center gap-2 py-1 border-t border-ink-100 text-ink-500">
                    <span className="font-mono">{inv.traceId}</span>
                    <span>MCP 调用 {inv.capability} · {inv.latencyMs}ms · {inv.status}</span>
                  </div>
                ))}
              </div>
            )}

            {detail.interventions.length > 0 && (
              <div>
                <div className="font-medium text-ink-700 mb-2">人工干预时间线</div>
                {detail.interventions.map((iv, i) => (
                  <div key={i} className="py-1 border-t border-ink-100 text-ink-600">
                    {iv.operator || "系统"} · {iv.action || "待处理"} · {iv.reason} <span className="text-ink-400">{iv.createdAt.slice(0, 16).replace("T", " ")}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </Modal>
    </div>
  );
}
