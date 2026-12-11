import { useEffect, useMemo, useState } from "react";
import { apiTestApi } from "@/api";
import type {
  ScenarioGenerationResult, ScenarioResourceCandidate, ScenarioStep, SmartScenarioDraft,
} from "@/api/types";
import { useApp } from "@/store/app";
import { Btn, Field, Input, Modal, Select, Tag } from "@/components/ui";

type Mode = "resource" | "goal";

function methodOf(endpoint: string): string {
  return endpoint.trim().split(" ")[0] || "";
}

function StepRow({ step, index }: { step: ScenarioStep; index: number }) {
  const method = methodOf(step.endpoint);
  const path = step.endpoint.trim().split(" ").slice(1).join(" ");
  return (
    <div className="flex items-start gap-2 rounded-lg border border-line px-2.5 py-2">
      <span className="mt-0.5 w-4 shrink-0 text-center text-[10px] text-ink-400">{index + 1}</span>
      <Tag t={method || "API"} c={method === "GET" ? "blue" : method === "DELETE" ? "red" : "green"} dot={false} />
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-[11px] font-medium text-ink-800">{step.name}</span>
          {step.teardown && <Tag t="清理" c="gray" dot={false} />}
          {(step.extractions ?? []).map((item) => (
            <Tag key={item.name} t={`提取 ${item.name}`} c="blue" dot={false} />
          ))}
          {(step.assertions ?? []).length > 0 && (
            <Tag t={`断言 ${step.assertions!.length}`} c="gray" dot={false} />
          )}
        </div>
        <code className="block truncate font-mono text-[10px] text-ink-500">{path}</code>
      </div>
    </div>
  );
}

/** 智能编排：选资源或输入目标，预览后生成可运行场景。 */
export function SmartScenarioModal({ open, onClose, onGenerated }: {
  open: boolean;
  onClose: () => void;
  onGenerated: (result: ScenarioGenerationResult) => void;
}) {
  const { toast } = useApp();
  const [mode, setMode] = useState<Mode>("resource");
  const [resources, setResources] = useState<ScenarioResourceCandidate[]>([]);
  const [resource, setResource] = useState("");
  const [goal, setGoal] = useState("");
  const [cleanup, setCleanup] = useState(true);
  const [draft, setDraft] = useState<SmartScenarioDraft | null>(null);
  const [loading, setLoading] = useState(false);
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!open) return;
    setDraft(null);
    setError("");
    void apiTestApi.scenarioResources()
      .then((items) => {
        setResources(items);
        setResource((current) => current || items[0]?.path || "");
      })
      .catch((e) => toast(e instanceof Error ? e.message : "资源读取失败"));
  }, [open]);

  const resourceOpts = useMemo(
    () => resources.map((item) => ({
      value: item.path,
      label: `${item.label}（${item.path} · ${item.count} 个接口）`,
    })),
    [resources],
  );

  const preview = async () => {
    setLoading(true);
    setError("");
    try {
      const result = await apiTestApi.smartScenarioPreview({
        goal: mode === "goal" ? goal.trim() : "",
        resource: mode === "resource" ? resource : "",
        cleanup,
      });
      setDraft(result);
    } catch (e) {
      setDraft(null);
      setError(e instanceof Error ? e.message : "预览生成失败");
    } finally {
      setLoading(false);
    }
  };

  const create = async () => {
    if (!draft) return;
    setCreating(true);
    try {
      const result = await apiTestApi.smartScenarioGenerate({
        goal: mode === "goal" ? goal.trim() : "",
        resource: mode === "resource" ? resource : "",
        cleanup,
        name: `智能场景 · ${draft.label}`,
      });
      toast(result.warnings[0] || `已生成场景：${result.name}`);
      onGenerated(result);
      onClose();
    } catch (e) {
      toast(e instanceof Error ? e.message : "生成场景失败");
    } finally {
      setCreating(false);
    }
  };

  return (
    <Modal open={open} title="智能编排场景" onClose={onClose} width="max-w-3xl"
      footer={<>
        <Btn v="ghost" onClick={onClose}>取消</Btn>
        <Btn v="secondary" loading={loading} onClick={() => void preview()}>生成预览</Btn>
        <Btn loading={creating} disabled={!draft} onClick={() => void create()}>创建场景</Btn>
      </>}>
      <div className="space-y-3">
        <div className="grid grid-cols-[180px_1fr] gap-3">
          <Field label="编排方式">
            <Select className="w-full" value={mode} onChange={(e) => { setMode(e.target.value as Mode); setDraft(null); }}
              opts={[{ value: "resource", label: "选择接口资源" }, { value: "goal", label: "描述测试目标" }]} />
          </Field>
          {mode === "resource" ? (
            <Field label="接口资源">
              <Select className="w-full" value={resource}
                onChange={(e) => { setResource(e.target.value); setDraft(null); }}
                opts={resourceOpts.length ? resourceOpts : [{ value: "", label: "暂无可用资源" }]} />
            </Field>
          ) : (
            <Field label="测试目标" hint="例如：验证仓库创建、修改后列表能查到">
              <Input className="w-full" value={goal} placeholder="验证仓库创建、修改后列表能查到"
                onChange={(e) => { setGoal(e.target.value); setDraft(null); }} />
            </Field>
          )}
        </div>
        <label className="flex items-center gap-2 text-[11px] text-ink-600">
          <input type="checkbox" checked={cleanup} onChange={(e) => { setCleanup(e.target.checked); setDraft(null); }} />
          自动添加清理步骤（使用创建返回的 id 调用删除接口）
        </label>
        {error && <div className="rounded-lg bg-rose-50 px-3 py-2 text-[11px] text-rose-700">{error}</div>}

        {draft && (
          <div className="space-y-2">
            <div className="rounded-lg bg-ink-50 px-3 py-2 text-[11px] text-ink-600">
              将生成 <b>{draft.steps.length}</b> 个步骤：{draft.summary}
            </div>
            {draft.warnings.length > 0 && (
              <div className="rounded-lg border border-amber-200 bg-amber-50/50 px-3 py-2 text-[11px] text-amber-700">
                {draft.warnings.map((warning) => <div key={warning}>· {warning}</div>)}
              </div>
            )}
            <div className="max-h-[42vh] space-y-1.5 overflow-y-auto">
              {draft.steps.map((step, index) => <StepRow key={step.id} step={step} index={index} />)}
            </div>
          </div>
        )}
        {!draft && !error && (
          <div className="rounded-lg border border-dashed border-line px-3 py-8 text-center text-[11px] text-ink-400">
            选择资源或输入目标后点击「生成预览」，确认步骤与断言再创建场景
          </div>
        )}
      </div>
    </Modal>
  );
}
