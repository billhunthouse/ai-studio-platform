import { useMemo, useState } from "react";
import { agentsApi } from "@/api";
import type { AgentRegistry, AgentRun, OrchestrateResult } from "@/api/types";
import { useApp } from "@/store/app";
import { useAsync } from "@/hooks/useAsync";
import { Btn, Card, Empty, Input, Modal, Tag } from "@/components/ui";
import { cx } from "@/lib/cx";

const PRESET_TASKS = ["生成用例", "用例评审", "失败诊断", "发布检查"];

const CATEGORY_LABEL: Record<string, string> = {
  requirement: "需求分析",
  design: "产品设计",
  architecture: "架构设计",
  "test-analysis": "测试分析",
  "case-gen": "用例生成",
  automation: "自动化",
  diagnosis: "执行诊断",
  eval: "AI 评测",
  "security-performance": "安全与性能",
  governance: "质量治理",
};

const CATEGORY_TONE: Record<string, "blue" | "green" | "amber" | "red" | "gray"> = {
  requirement: "blue",
  design: "blue",
  architecture: "blue",
  "test-analysis": "amber",
  "case-gen": "green",
  automation: "green",
  diagnosis: "amber",
  eval: "red",
  "security-performance": "red",
  governance: "gray",
};

export function Agents() {
  const { data } = useAsync(() => agentsApi.list(), [], [] as AgentRegistry[]);
  const [detail, setDetail] = useState<AgentRegistry | null>(null);
  const [runs, setRuns] = useState<AgentRun[]>([]);
  const [runsOpen, setRunsOpen] = useState(false);
  const { toast } = useApp();

  const [task, setTask] = useState("");
  const [orchestrating, setOrchestrating] = useState(false);
  const [result, setResult] = useState<OrchestrateResult | null>(null);

  const categories = useMemo(() => Array.from(new Set(data.map((a) => a.category))), [data]);

  const runOrchestrate = async (t?: string) => {
    const text = (t ?? task).trim();
    if (!text) {
      toast("请输入任务描述");
      return;
    }
    setOrchestrating(true);
    setResult(null);
    try {
      const res = await agentsApi.orchestrate(text);
      setResult(res);
    } catch (e) {
      toast(e instanceof Error ? e.message : "编排失败");
    } finally {
      setOrchestrating(false);
    }
  };

  const openDetail = async (agent: AgentRegistry) => {
    setDetail(agent);
    const list = await agentsApi.runs(agent.id).catch(() => [] as AgentRun[]);
    setRuns(list);
  };

  return (
    <div>
      <Card className="mb-6">
        <div className="font-medium text-sm mb-1">主控 Agent 能力规划</div>
        <div className="text-xs text-ink-500 mb-3">输入任务生成能力计划。真实执行请进入项目质量工作台的“闭环运行”，完成脚本审批后由独立 Worker 执行。</div>
        <div className="flex gap-2">
          <Input className="flex-1" value={task} onChange={(e) => setTask(e.target.value)} placeholder="例如：帮我生成一批登录模块的测试用例" onKeyDown={(e) => { if (e.key === "Enter") void runOrchestrate(); }} />
          <Btn onClick={() => void runOrchestrate()} disabled={orchestrating}>{orchestrating ? "规划中…" : "生成计划"}</Btn>
        </div>
        <div className="flex flex-wrap gap-2 mt-2">
          {PRESET_TASKS.map((p) => (
            <button key={p} onClick={() => void runOrchestrate(p)} className="text-xs px-2.5 py-1 rounded border border-ink-200 text-ink-600 hover:border-brand-400 hover:text-brand-600" disabled={orchestrating}>{p}</button>
          ))}
        </div>

        {result && (
          <div className="mt-4 border-t border-ink-100 pt-3">
            <div className="flex items-center gap-2 text-xs">
              <Tag t={result.routeWay === "pipeline" ? "规则流水线" : "LLM 路由"} c={result.routeWay === "pipeline" ? "green" : "blue"} />
              <span className="text-ink-500">选中 {result.selectedSkills.length} 个 Skill · 调用记录 {result.agentRunId}</span>
            </div>
            {result.selectedSkills.length === 0 ? (
              <div className="text-xs text-ink-400 mt-2">未匹配到合适的 Skill，请换个任务描述。</div>
            ) : (
              <div className="mt-3 space-y-2">
                {result.plan.map((p, i) => (
                  <div key={p.skillId} className="flex items-center gap-3 text-xs">
                    <span className="w-5 h-5 rounded-full bg-brand-50 text-brand-600 flex items-center justify-center font-mono text-[11px]">{i + 1}</span>
                    <span className="font-medium text-ink-700">{p.skillName}</span>
                    <span className="font-mono text-[11px] text-ink-400">{p.skillId}</span>
                    <span className="ml-auto text-ink-500">{p.agentId ? `→ ${p.agentId}` : "→ 未绑定 Agent"}</span>
                  </div>
                ))}
              </div>
            )}
            {result.executionBriefs.length > 0 && (
              <div className="mt-3 text-[11px] text-ink-500 bg-ink-50 rounded p-2">
                已加载 {result.executionBriefs.length} 个 Skill 定义供规划参考；尚未执行这些 Skill。
              </div>
            )}
          </div>
        )}
      </Card>

      {categories.map((cat) => (
        <div key={cat} className="mb-6">
          <div className="flex items-center gap-2 mb-3">
            <span className="text-sm font-medium text-ink-800">{CATEGORY_LABEL[cat] ?? cat}</span>
            <Tag t={`${data.filter((a) => a.category === cat).length} 个`} c={CATEGORY_TONE[cat] ?? "gray"} />
          </div>
          <div className="grid grid-cols-2 gap-4">
            {data.filter((a) => a.category === cat).map((agent) => (
              <Card key={agent.id}>
                <div className="flex items-center justify-between">
                  <div className="font-medium text-sm">{agent.name}</div>
                  <Tag t={`v${agent.version}`} c="gray" />
                </div>
                <div className="text-xs text-ink-500 mt-1.5 leading-relaxed min-h-[3rem]">{agent.description}</div>
                <div className="flex items-center gap-2 mt-3 text-[11px] text-ink-500">
                  <span className={cx("px-2 py-0.5 rounded-full bg-ink-50", "font-mono")}>{agent.code}</span>
                  <span>Skills {agent.skill_count ?? agent.skills.length} · Tools {agent.tool_count ?? agent.tools.length}</span>
                </div>
                <div className="flex justify-end gap-1 mt-3">
                  <Btn v="ghost" onClick={() => void openDetail(agent)}>详情</Btn>
                  <Btn v="ghost" onClick={() => { void openDetail(agent); setRunsOpen(true); }}>调用记录</Btn>
                </div>
              </Card>
            ))}
          </div>
        </div>
      ))}

      {data.length === 0 && <Card><Empty text="暂无 Agent 数据" /></Card>}

      <Modal open={!!detail} title={detail ? detail.name : ""} onClose={() => setDetail(null)} width="max-w-2xl">
        {detail && (
          <div className="text-xs space-y-4">
            <p className="text-ink-600 leading-relaxed">{detail.description}</p>
            <div className="grid grid-cols-3 gap-2">
              <div className="bg-ink-50 rounded p-2"><div className="text-ink-500 text-[11px]">环节</div>{CATEGORY_LABEL[detail.category] ?? detail.category}</div>
              <div className="bg-ink-50 rounded p-2"><div className="text-ink-500 text-[11px]">版本</div>v{detail.version}</div>
              <div className="bg-ink-50 rounded p-2"><div className="text-ink-500 text-[11px]">状态</div>{detail.status === "enabled" ? <Tag t="启用" c="green" /> : <Tag t="停用" c="gray" />}</div>
            </div>
            <div>
              <div className="font-medium text-ink-700 mb-2">职责</div>
              <ul className="space-y-1.5">
                {detail.responsibilities.map((r, i) => (
                  <li key={i} className="flex gap-2 text-ink-600"><span className="text-brand-500">{i + 1}.</span><span className="leading-relaxed">{r}</span></li>
                ))}
              </ul>
            </div>
            <div className="grid grid-cols-2 gap-4">
              <div>
                <div className="font-medium text-ink-700 mb-2">绑定 Skills（{detail.skills.length}）</div>
                {detail.skills.length === 0 ? <span className="text-ink-400">无（本 Agent 仅绑定工具）</span> : (
                  <div className="flex flex-wrap gap-1.5">
                    {detail.skills.map((s) => <span key={s} className="px-2 py-0.5 rounded bg-brand-50 text-brand-700 font-mono text-[11px]">{s}</span>)}
                  </div>
                )}
              </div>
              <div>
                <div className="font-medium text-ink-700 mb-2">绑定 Tools（{detail.tools.length}）</div>
                <div className="flex flex-wrap gap-1.5">
                  {detail.tools.map((t) => <span key={t} className="px-2 py-0.5 rounded bg-ink-100 text-ink-600 font-mono text-[11px]">{t}</span>)}
                </div>
              </div>
            </div>
            {detail.model_info && (detail.model_info.model || detail.model_info.provider) && (
              <div>
                <div className="font-medium text-ink-700 mb-1">模型信息</div>
                <span className="font-mono text-[11px] text-ink-500">{detail.model_info.provider || "-"} / {detail.model_info.model || "-"}</span>
              </div>
            )}
          </div>
        )}
      </Modal>

      <Modal open={runsOpen} title="调用记录" onClose={() => setRunsOpen(false)} width="max-w-2xl">
        {runs.length === 0 ? <Empty text="暂无调用记录" /> : (
          <table className="w-full text-xs">
            <thead><tr className="bg-ink-50 text-ink-500 text-left"><th className="px-2 py-1.5">时间</th><th className="px-2 py-1.5">输入摘要</th><th className="px-2 py-1.5">状态</th><th className="px-2 py-1.5">人工审核</th></tr></thead>
            <tbody>
              {runs.map((r) => (
                <tr key={r.id} className="border-t border-ink-100">
                  <td className="px-2 py-1.5 text-ink-500 whitespace-nowrap">{(r.startedAt ?? "").replace("T", " ").slice(0, 19)}</td>
                  <td className="px-2 py-1.5 text-ink-700">{r.inputSummary ?? "-"}</td>
                  <td className="px-2 py-1.5"><Tag t={r.status === "planned" ? "计划已生成" : r.status === "ok" ? "成功" : r.status === "failed" ? "失败" : "进行中"} c={r.status === "ok" ? "green" : r.status === "failed" ? "red" : "amber"} /></td>
                  <td className="px-2 py-1.5">{r.humanReviewStatus === "approved" ? <Tag t="已通过" c="green" /> : r.humanReviewStatus === "rejected" ? <Tag t="已驳回" c="red" /> : <Tag t="待审核" c="gray" />}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Modal>
    </div>
  );
}
