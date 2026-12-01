import { useState } from "react";
import { flowApi, mcpMarketApi, skillHubApi } from "@/api";
import type { SpecFlowNode, FlowTemplate } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { useAuth } from "@/store/auth";
import { useNavigate } from "react-router-dom";
import { Btn, Card, Empty, Field, Input, Modal, Select, Switch, Tag, Textarea } from "@/components/ui";

const KIND_LABEL: Record<string, string> = { spec_skill: "规范校验", skill: "Skill 执行", mcp: "MCP 调用", human_review: "人工复核", condition: "条件分支", notification: "通知" };
const KINDS = Object.keys(KIND_LABEL);
const L_TONE: Record<string, "gray" | "amber" | "green"> = { L1: "gray", L2: "amber", L3: "green" };

export function FlowTemplates() {
  const { data, reload } = useAsync(() => flowApi.templates(), [], [] as FlowTemplate[]);
  const { data: hubSkills } = useAsync(() => skillHubApi.list({}), [], []);
  const { data: mcpServices } = useAsync(() => mcpMarketApi.list({}), [], []);
  const [editing, setEditing] = useState<FlowTemplate | null>(null);
  const [form, setForm] = useState({ name: "", pipelineType: "requirement_review" });
  const [nodes, setNodes] = useState<SpecFlowNode[]>([]);
  const [running, setRunning] = useState<FlowTemplate | null>(null);
  const [runInput, setRunInput] = useState("");
  const { toast, projectId } = useApp();
  const { user } = useAuth();
  const canEdit = user?.role === "管理员" || user?.role === "开发者";
  const navigate = useNavigate();

  const openCreate = () => {
    setEditing(null); setForm({ name: "", pipelineType: "requirement_review" }); setNodes([]);
  };

  const openEdit = (tpl: FlowTemplate) => {
    setEditing(tpl); setForm({ name: tpl.name, pipelineType: tpl.pipelineType }); setNodes(tpl.nodes);
  };

  const save = async () => {
    const body = { ...form, lLevel: editing?.lLevel ?? "L1", nodes, edges: [] };
    try {
      if (editing) await flowApi.updateTemplate(editing.id, body);
      else await flowApi.createTemplate(body);
      setEditing(null); setForm({ name: "", pipelineType: "requirement_review" }); setNodes([]);
      toast("流程模板已保存"); reload();
    } catch (err) { toast(err instanceof Error ? err.message : "保存失败"); }
  };

  const switchLevel = async (tpl: FlowTemplate, level: string) => {
    const reason = window.prompt(`切换 ${tpl.lLevel} → ${level} 的原因`);
    if (reason === null) return;
    try {
      await flowApi.switchLevel(tpl.id, level, reason);
      toast(`已切换到 ${level}`); reload();
    } catch (err) { toast(err instanceof Error ? err.message : "切换失败"); }
  };

  const run = async () => {
    if (!running) return;
    try {
      const result = await flowApi.run(running.id, runInput);
      setRunning(null); setRunInput("");
      toast(result.status === "paused_human" ? "流程暂停，等待人工介入" : `运行结束：${result.status === "passed" ? "通过" : "失败"}`);
      navigate(`/project/${projectId}/flow/runs`);
    } catch (err) { toast(err instanceof Error ? err.message : "运行失败"); }
  };

  const addNode = () => setNodes([...nodes, { nodeId: `n${nodes.length + 1}`, kind: "spec_skill", name: "", refId: "", refVersion: "", config: {}, forceHumanReview: false, onBlocker: "pause" }]);
  const refOptions = (kind: string) => kind === "mcp" ? mcpServices.map((s) => ({ id: s.id, name: s.name })) : hubSkills.map((s) => ({ id: s.id, name: s.name }));
  const editingOpen = form.name !== "" || editing !== null || nodes.length > 0;

  return (
    <div>
      <div className="flex justify-end mb-4">{canEdit && <Btn onClick={openCreate}>新建流程模板</Btn>}</div>
      {data.length === 0 ? <Card><Empty text="暂无流程模板。预置四类流水线：需求评审流 / 开发自检流 / 测试执行流 / 上线验收流" /></Card> : (
        <div className="grid grid-cols-2 gap-4">
          {data.map((tpl) => (
            <Card key={tpl.id}>
              <div className="flex justify-between items-start">
                <div>
                  <div className="font-medium text-sm">{tpl.name}</div>
                  <div className="text-xs text-ink-500 mt-0.5">{tpl.pipelineLabel} · {tpl.nodes.length} 个节点 · 运行 {tpl.runCount} 次</div>
                </div>
                <Tag t={tpl.lLevel} c={L_TONE[tpl.lLevel]} />
              </div>
              <div className="flex gap-1.5 mt-2 flex-wrap">
                {tpl.nodes.map((n) => <Tag key={n.nodeId} t={n.name || KIND_LABEL[n.kind]} c={n.kind === "spec_skill" ? "blue" : n.kind === "human_review" ? "amber" : "gray"} dot={false} />)}
              </div>
              {tpl.lLevel !== "L3" && tpl.l3Eligibility && (
                <div className="mt-2 text-[11px] text-ink-500">
                  L3 准入：试运行 {tpl.l3Eligibility.trialRuns}/5 次 · 复核通过率 {(tpl.l3Eligibility.humanPassRate * 100).toFixed(0)}%（需 ≥95%）
                </div>
              )}
              <div className="flex gap-1.5 mt-3 items-center flex-wrap">
                <Btn size="sm" onClick={() => setRunning(tpl)}>运行</Btn>
                {canEdit && <Btn size="sm" v="ghost" onClick={() => openEdit(tpl)}>编辑</Btn>}
                {canEdit && tpl.lLevel !== "L3" && <Btn size="sm" v="secondary" onClick={() => void switchLevel(tpl, tpl.lLevel === "L1" ? "L2" : "L3")}>升为 {tpl.lLevel === "L1" ? "L2" : "L3"}</Btn>}
                {canEdit && tpl.lLevel !== "L1" && <Btn size="sm" v="ghost" onClick={() => void switchLevel(tpl, tpl.lLevel === "L3" ? "L2" : "L1")}>降为 {tpl.lLevel === "L3" ? "L2" : "L1"}</Btn>}
                {canEdit && <Btn size="sm" v="danger" onClick={() => void flowApi.deleteTemplate(tpl.id).then(() => { toast("已删除"); reload(); })}>删除</Btn>}
              </div>
            </Card>
          ))}
        </div>
      )}

      {/* 编排弹窗 */}
      <Modal open={editingOpen} title={editing ? `编辑流程 · ${editing.name}` : "新建流程模板"} onClose={() => { setEditing(null); setForm({ name: "", pipelineType: "requirement_review" }); setNodes([]); }} width="max-w-3xl"
        footer={<><Btn v="ghost" onClick={() => { setEditing(null); setForm({ name: "", pipelineType: "requirement_review" }); setNodes([]); }}>取消</Btn><Btn onClick={() => void save()}>保存</Btn></>}>
        <div className="space-y-3 text-xs">
          <div className="grid grid-cols-2 gap-3">
            <Field label="流程名称"><Input className="w-full" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
            <Field label="流水线类型">
              <Select className="w-full" opts={["requirement_review", "dev_check", "test_exec", "release_accept"]} value={form.pipelineType}
                onChange={(e) => setForm({ ...form, pipelineType: e.target.value })} />
            </Field>
          </div>
          <div>
            <div className="flex justify-between items-center mb-2">
              <span className="font-medium text-ink-700">节点编排（按顺序执行）</span>
              <Btn size="sm" v="secondary" onClick={addNode}>添加节点</Btn>
            </div>
            {nodes.map((node, i) => (
              <div key={i} className="flex gap-2 items-center mb-2 flex-wrap">
                <span className="text-ink-400 w-6">{i + 1}.</span>
                <Select opts={KINDS} value={node.kind} onChange={(e) => setNodes(nodes.map((n, j) => j === i ? { ...n, kind: e.target.value as SpecFlowNode["kind"], refId: "" } : n))} />
                <Input placeholder="节点名称" value={node.name} onChange={(e) => setNodes(nodes.map((n, j) => j === i ? { ...n, name: e.target.value } : n))} />
                {(node.kind === "spec_skill" || node.kind === "skill" || node.kind === "mcp") && (
                  <select value={node.refId} onChange={(e) => setNodes(nodes.map((n, j) => j === i ? { ...n, refId: e.target.value } : n))}
                    className="h-9 pl-3 pr-8 rounded-lg border border-line bg-white text-[13px]">
                    <option value="">选择市场资源</option>
                    {refOptions(node.kind).map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
                  </select>
                )}
                <label className="flex items-center gap-1 text-ink-600">
                  <Switch checked={node.forceHumanReview} onChange={(v) => setNodes(nodes.map((n, j) => j === i ? { ...n, forceHumanReview: v } : n))} />
                  强制复核
                </label>
                <Btn v="danger" size="sm" onClick={() => setNodes(nodes.filter((_, j) => j !== i))}>删</Btn>
              </div>
            ))}
            {nodes.length === 0 && <div className="text-ink-400 py-4 text-center">点击「添加节点」开始编排，节点可直接引用技能市场/MCP 市场资源</div>}
          </div>
        </div>
      </Modal>

      {/* 运行弹窗 */}
      <Modal open={!!running} title={running ? `运行流程 · ${running.name}（${running.lLevel}）` : ""} onClose={() => setRunning(null)} width="max-w-xl"
        footer={<><Btn v="ghost" onClick={() => setRunning(null)}>取消</Btn><Btn onClick={() => void run()}>启动</Btn></>}>
        <Field label="流程输入（需求/代码/用例文本）" hint="启动前自动进行流程内容安全扫描；L3 模式下满足条件将自主闭环走完">
          <Textarea className="w-full h-40" value={runInput} onChange={(e) => setRunInput(e.target.value)} />
        </Field>
      </Modal>
    </div>
  );
}
