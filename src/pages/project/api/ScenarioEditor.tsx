import { useEffect, useState } from "react";
import { apiTestApi } from "@/api";
import type {
  ApiScenario, ScenarioDebugResult, ScenarioRepairAction, ScenarioStep, ScenarioVariable,
} from "@/api/types";
import { Btn, Input, Tag, Textarea } from "@/components/ui";
import { cx } from "@/lib/cx";
import { useApp } from "@/store/app";
import { ScenarioDebugModal } from "./ScenarioDebugModal";
import { ScenarioStepModal } from "./ScenarioStepModal";

const SOURCE_LABEL: Record<string, string> = {
  functional_case: "功能用例", api_case: "接口用例", manual: "手动", mixed: "混合", smart: "智能编排",
};

function splitEndpoint(endpoint: string): { method: string; path: string } {
  const [method, ...rest] = (endpoint || "").trim().split(" ");
  return rest.length ? { method: method.toUpperCase(), path: rest.join(" ") } : { method: "", path: endpoint || "" };
}

/** 场景用例编辑器：变量表 + 步骤列表 + 保存/运行。 */
export function ScenarioEditor({ scenario, onSave, onRun, onDirtyChange }: {
  scenario: ApiScenario;
  onSave: (patch: { name: string; description: string; variables: ScenarioVariable[]; steps: ScenarioStep[] }) => Promise<void>;
  onRun: () => void;
  onDirtyChange: (dirty: boolean) => void;
}) {
  const [name, setName] = useState(scenario.name);
  const [description, setDescription] = useState(scenario.description || "");
  const [variables, setVariables] = useState<ScenarioVariable[]>(scenario.variables || []);
  const [steps, setSteps] = useState<ScenarioStep[]>(scenario.steps || []);
  const { toast } = useApp();
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [linking, setLinking] = useState(false);
  const [stepOpen, setStepOpen] = useState(false);
  const [editingStep, setEditingStep] = useState<ScenarioStep | null>(null);
  const [dragIndex, setDragIndex] = useState<number | null>(null);
  const [debuggingId, setDebuggingId] = useState("");
  const [debugTarget, setDebugTarget] = useState<ScenarioStep | null>(null);
  const [debugResult, setDebugResult] = useState<ScenarioDebugResult | null>(null);
  const [debugOpen, setDebugOpen] = useState(false);
  const [repairing, setRepairing] = useState(false);
  const [repairActions, setRepairActions] = useState<ScenarioRepairAction[]>([]);

  useEffect(() => {
    setName(scenario.name);
    setDescription(scenario.description || "");
    setVariables(scenario.variables || []);
    setSteps(scenario.steps || []);
    setDirty(false);
  }, [scenario.id, scenario.updatedAt]);

  useEffect(() => { onDirtyChange(dirty); }, [dirty, onDirtyChange]);

  const change = <T,>(setter: (value: T) => void) => (value: T) => { setter(value); setDirty(true); };
  const reorder = (from: number, to: number) => {
    if (to < 0 || to >= steps.length || from === to) return;
    const next = [...steps];
    const [item] = next.splice(from, 1);
    next.splice(to, 0, item);
    setSteps(next.map((step, index) => ({ ...step, order: index + 1 })));
    setDirty(true);
  };
  const saveStep = (step: ScenarioStep) => {
    setSteps((current) => {
      const exists = current.some((item) => item.id === step.id);
      return exists ? current.map((item) => item.id === step.id ? step : item) : [...current, step];
    });
    setDirty(true);
  };
  const linkVariables = async (silent = false) => {
    setLinking(true);
    try {
      const result = await apiTestApi.linkScenarioVariables(steps, variables);
      if (result.changes.length) {
        setSteps(result.steps);
        setVariables(result.variables);
        setDirty(true);
        toast(`已自动关联 ${result.changes.length} 处变量传递`);
      } else if (!silent) {
        toast("没有可自动关联的步骤：需要先有创建接口，后续步骤带 {id} 占位");
      }
    } catch (e) {
      if (!silent) toast(e instanceof Error ? e.message : "自动关联失败");
    } finally {
      setLinking(false);
    }
  };
  const save = async (): Promise<boolean> => {
    setSaving(true);
    try {
      let finalSteps = steps;
      let finalVariables = variables;
      try {
        const linked = await apiTestApi.linkScenarioVariables(steps, variables);
        if (linked.changes.length) {
          finalSteps = linked.steps;
          finalVariables = linked.variables;
          setSteps(finalSteps);
          setVariables(finalVariables);
          toast(`已自动关联上一步返回值：${linked.changes.length} 处`);
        }
      } catch {
        // 自动关联失败不阻断保存，用户可在步骤内手动配置变量
      }
      await onSave({
        name: name.trim() || "未命名场景", description,
        variables: finalVariables, steps: finalSteps,
      });
      setDirty(false);
      return true;
    } catch {
      return false;
    } finally {
      setSaving(false);
    }
  };
  /** 运行前先落库，避免运行使用旧的步骤参数。 */
  const runSaved = async () => {
    if (dirty && !(await save())) return;
    onRun();
  };
  const debugStep = async (target: ScenarioStep, through = true, sourceSteps = steps) => {
    setDebuggingId(target.id);
    setDebugTarget(target);
    try {
      const nextSteps = sourceSteps.some((item) => item.id === target.id)
        ? sourceSteps.map((item) => item.id === target.id ? target : item)
        : [...sourceSteps, target];
      const result = await apiTestApi.debugScenarioStep({
        steps: nextSteps, variables, stepId: target.id, through,
      });
      setDebugResult(result);
      setDebugOpen(true);
    } catch (e) {
      toast(e instanceof Error ? e.message : "调试运行失败");
    } finally {
      setDebuggingId("");
    }
  };
  const repairDebug = async () => {
    if (!debugTarget) return;
    setRepairing(true);
    try {
      const result = await apiTestApi.repairScenarioSteps({
        steps, variables, stepId: debugTarget.id,
      });
      setSteps(result.steps);
      setVariables(result.variables);
      setRepairActions(result.actions);
      setDirty(true);
      toast(result.actions[0]?.description ?? "已应用修复");
      await debugStep(debugTarget, debugResult?.through ?? true, result.steps);
    } catch (e) {
      toast(e instanceof Error ? e.message : "修复失败");
    } finally {
      setRepairing(false);
    }
  };
  const editIndex = editingStep
    ? Math.max(0, steps.findIndex((step) => step.id === editingStep.id))
    : steps.length;
  const availableVariables = [...new Map(
    steps.slice(0, editIndex).flatMap((step, index) =>
      (step.extractions ?? []).filter((item) => item.name)
        .map((item) => [item.name, { name: item.name, from: `步骤 ${index + 1}` }] as const)),
  ).values()];
  /** 前序步骤的入参引用，供后置断言判断响应是否包含本次入参。 */
  const availableInputs = [...new Map(
    steps.slice(0, editIndex).flatMap((step, index) => {
      const items: Array<readonly [string, { name: string; from: string }]> = [];
      for (const key of Object.keys(step.requestBody ?? {})) {
        const name = `step${index + 1}.requestBody.${key}`;
        items.push([name, { name, from: `步骤 ${index + 1} 请求体` }] as const);
      }
      for (const pair of (step.requestQuery ?? "").split("&")) {
        const key = pair.split("=")[0]?.trim();
        if (!key) continue;
        const name = `step${index + 1}.requestQuery.${key}`;
        items.push([name, { name, from: `步骤 ${index + 1} 查询串` }] as const);
      }
      return items;
    }),
  ).values()];

  return (
    <div className="flex min-w-0 flex-1 flex-col pl-4">
      <div className="flex flex-wrap items-start gap-2">
        <div className="min-w-0 flex-1 space-y-2">
          <Input className="h-9 w-full text-[14px] font-semibold" value={name} onChange={(e) => change(setName)(e.target.value)} />
          <Textarea className="h-14 w-full text-[11px]" value={description} onChange={(e) => change(setDescription)(e.target.value)}
            placeholder="场景说明：覆盖什么业务流程、前置条件" />
        </div>
        <div className="flex items-center gap-1.5">
          <Tag t={scenario.status || "草稿"} dot={false} />
          <Tag t={SOURCE_LABEL[scenario.sourceType] ?? scenario.sourceType} c="blue" dot={false} />
          {dirty && <Tag t="未保存" c="amber" dot={false} />}
          <Btn v="secondary" size="sm" loading={saving} onClick={() => void save()}>保存</Btn>
          <Btn size="sm" onClick={() => void runSaved()}>运行</Btn>
        </div>
      </div>

      <div className="mt-4 rounded-xl border border-line p-3">
        <div className="mb-2 flex items-center justify-between">
          <span className="text-[11px] font-medium text-ink-700">场景变量</span>
          <Btn v="ghost" size="sm" onClick={() => { setVariables([...variables, { name: "", value: "" }]); setDirty(true); }}>+ 添加变量</Btn>
        </div>
        <div className="space-y-1.5">
          {variables.map((variable, index) => (
            <div key={index} className="flex gap-1.5">
              <Input className="w-40 font-mono text-[11px]" value={variable.name} placeholder="变量名"
                onChange={(e) => change(setVariables)(variables.map((v, i) => i === index ? { ...v, name: e.target.value } : v))} />
              <Input className="flex-1 font-mono text-[11px]" value={variable.value} placeholder="默认值"
                onChange={(e) => change(setVariables)(variables.map((v, i) => i === index ? { ...v, value: e.target.value } : v))} />
              <Btn v="ghost" size="sm" onClick={() => { setVariables(variables.filter((_, i) => i !== index)); setDirty(true); }}>删除</Btn>
            </div>
          ))}
          {variables.length === 0 && <div className="text-[10px] text-ink-400">变量由步骤提取器写入，可在步骤中用 {"${变量名}"} 引用</div>}
        </div>
      </div>

      <div className="mt-3 flex items-center justify-between gap-2">
        <div>
          <div className="text-[12px] font-semibold text-ink-800">测试步骤（{steps.length}）</div>
          <div className="text-[10px] text-ink-400">创建接口（POST）返回的 id 会自动带到后续步骤的 {"{id}"} 占位与同名参数</div>
        </div>
        <div className="flex shrink-0 items-center gap-1.5">
          <Btn v="secondary" size="sm" loading={linking} onClick={() => void linkVariables()}>自动关联变量</Btn>
          <Btn v="secondary" size="sm" onClick={() => { setEditingStep(null); setStepOpen(true); }}>+ 添加步骤</Btn>
        </div>
      </div>
      <div className="mt-2 flex-1 space-y-1.5 overflow-y-auto">
        {steps.map((step, index) => {
          const { method, path } = splitEndpoint(step.endpoint);
          return (
            <div key={step.id} draggable onDragStart={() => setDragIndex(index)}
              onDragOver={(e) => e.preventDefault()}
              onDrop={() => { if (dragIndex !== null) reorder(dragIndex, index); setDragIndex(null); }}
              className={cx("flex items-start gap-2 rounded-lg border border-line bg-white px-3 py-2",
                step.unmapped && "border-amber-200 bg-amber-50/40")}>
              <span className="mt-1 cursor-move text-ink-300" title="拖拽排序">⠿</span>
              <span className="mt-0.5 w-5 shrink-0 text-center text-[10px] text-ink-400">{index + 1}</span>
              {method ? <Tag t={method} c={method === "GET" ? "blue" : method === "DELETE" ? "red" : "green"} dot={false} /> : null}
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-1.5">
                  <code className="font-mono text-[11px] text-ink-800">{path || "未映射接口"}</code>
                  {step.unmapped && <Tag t="未映射" c="amber" dot={false} />}
                  {step.teardown && <Tag t="清理" c="gray" dot={false} />}
                  {step.continueOnFailure && !step.teardown && <Tag t="失败继续" c="gray" dot={false} />}
                </div>
                <div className="text-[10px] text-ink-500">{step.name}</div>
                <div className="text-[10px] text-ink-400">
                  提取 {(step.extractions ?? []).length} · 断言 {(step.assertions ?? []).length}
                  {step.sourceStep ? ` · 来自功能用例步骤` : ""}
                </div>
              </div>
              <div className="flex shrink-0 items-center gap-0.5">
                <Btn v="ghost" size="sm" onClick={() => reorder(index, index - 1)} disabled={index === 0}>上移</Btn>
                <Btn v="ghost" size="sm" onClick={() => reorder(index, index + 1)} disabled={index === steps.length - 1}>下移</Btn>
                <Btn v="ghost" size="sm" loading={debuggingId === step.id}
                  onClick={() => void debugStep(step, true)}>调试</Btn>
                <Btn v="ghost" size="sm" onClick={() => { setEditingStep(step); setStepOpen(true); }}>编辑</Btn>
                <Btn v="danger" size="sm" onClick={() => { setSteps(steps.filter((_, i) => i !== index)); setDirty(true); }}>删除</Btn>
              </div>
            </div>
          );
        })}
        {steps.length === 0 && <div className="py-10 text-center text-[11px] text-ink-400">还没有步骤，点击「添加步骤」或从来源生成</div>}
      </div>

      <ScenarioStepModal open={stepOpen} step={editingStep}
        order={editingStep ? editIndex + 1 : steps.length + 1}
        availableVariables={availableVariables}
        availableInputs={availableInputs}
        onClose={() => setStepOpen(false)} onSave={saveStep}
        onDebugStep={(target) => debugStep(target, false)} />
      <ScenarioDebugModal open={debugOpen} result={debugResult} onClose={() => setDebugOpen(false)}
        rerunning={!!debuggingId}
        onRerun={(through) => { if (debugTarget) void debugStep(debugTarget, through); }}
        repairing={repairing} repairActions={repairActions} onRepair={() => void repairDebug()} />
    </div>
  );
}
