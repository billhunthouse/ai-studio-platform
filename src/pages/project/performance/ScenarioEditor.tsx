/** 压测场景编辑：线程模型、变量、步骤、数据集、SLA 与发起压测。 */
import { useEffect, useMemo, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { apiTestApi, perfApi } from "@/api";
import type { ApiEndpoint, PerfDataset, PerfScenario, PerfStep } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { Btn, Card, Field, Input, Modal, Select, Tag } from "@/components/ui";
import { StepCard } from "./StepCard";
import { ScenarioModals } from "./ScenarioModals";

const emptyStep = (index: number): PerfStep => ({
  id: `s${Date.now()}-${index}`,
  name: `步骤 ${index + 1}`,
  method: "GET",
  url: "",
  headers: [],
  params: [],
  bodyType: "none",
  body: "",
  thinkTime: 0,
  extractors: [],
  assertions: [],
});

export function ScenarioEditor() {
  const { sid = "" } = useParams();
  const { projectId, toast } = useApp();
  const navigate = useNavigate();
  const { data: loaded, loading } = useAsync<PerfScenario | null>(
    () => perfApi.scenario(sid).catch(() => null), [sid], null);
  const { data: datasets } = useAsync(() => perfApi.datasets().catch(() => [] as PerfDataset[]), [projectId], [] as PerfDataset[]);
  const { data: apis } = useAsync(() => apiTestApi.definitions().catch(() => []), [projectId], [] as ApiEndpoint[]);

  const [form, setForm] = useState<PerfScenario | null>(null);
  const [busy, setBusy] = useState(false);
  const [dragIndex, setDragIndex] = useState<number | null>(null);
  const [importOpen, setImportOpen] = useState(false);
  const [picked, setPicked] = useState<string[]>([]);
  const [runOpen, setRunOpen] = useState(false);
  const [authorized, setAuthorized] = useState(false);
  const [issues, setIssues] = useState<string[]>([]);

  useEffect(() => { if (loaded) setForm(loaded); }, [loaded]);

  const thread = form?.thread;
  const steps = form?.steps ?? [];
  const overLimit = (thread?.vus ?? 0) > 2000;
  const rampTooLong = (thread?.rampUpSeconds ?? 0) > (thread?.durationSeconds ?? 0) && (thread?.durationSeconds ?? 0) > 0;

  const displayUrl = useMemo(() => {
    let url = steps[0]?.url ?? "—";
    for (const pair of form?.variables ?? []) {
      if (pair.name) url = url.split(`\${${pair.name}}`).join(pair.value);
    }
    return url;
  }, [steps, form?.variables]);

  const knownVars = useMemo(() => {
    const names = new Set((form?.variables ?? []).map((v) => v.name).filter(Boolean));
    for (const step of steps) for (const ex of step.extractors) if (ex.name) names.add(ex.name);
    const ds = datasets.find((d) => d.id === form?.datasetId);
    for (const col of ds?.columns ?? []) names.add(col);
    return names;
  }, [form?.variables, steps, datasets, form?.datasetId]);

  if (loading && !form) return <div className="text-[12px] text-ink-400">加载中…</div>;
  if (!form) return <div className="text-[12px] text-ink-400">场景不存在或已被删除</div>;

  const patch = (part: Partial<PerfScenario>) => setForm({ ...form, ...part });
  const patchThread = (part: Partial<PerfScenario["thread"]>) =>
    setForm({ ...form, thread: { ...form.thread, ...part } });
  const setSteps = (next: PerfStep[]) => patch({ steps: next });

  const save = async (): Promise<boolean> => {
    setBusy(true);
    try {
      const saved = await perfApi.updateScenario(form.id, {
        name: form.name, description: form.description, status: form.status,
        thread: form.thread, variables: form.variables, steps: form.steps,
        datasetId: form.datasetId, sla: form.sla,
      });
      setForm(saved);
      toast("已保存");
      return true;
    } catch (e) {
      toast(e instanceof Error ? e.message : "保存失败");
      return false;
    } finally {
      setBusy(false);
    }
  };

  const uploadDataset = async (file: File) => {
    try {
      const content = await file.text();
      const ds = await perfApi.uploadDataset({ name: file.name, fileName: file.name, content });
      const list = await perfApi.datasets();
      toast(`数据集已导入：${ds.rowCount} 行`);
      patch({ datasetId: ds.id });
      void list;
    } catch (e) {
      toast(e instanceof Error ? e.message : "上传失败");
    }
  };

  const importApis = async () => {
    if (!picked.length) { toast("请先勾选接口"); return; }
    try {
      const res = await perfApi.importFromApis({ scenarioId: form.id, apiIds: picked });
      const fresh = await perfApi.scenario(form.id);
      setForm(fresh);
      setImportOpen(false);
      setPicked([]);
      toast(`已导入 ${res.imported} 个步骤${res.skipped ? `，跳过 ${res.skipped} 个` : ""}`);
    } catch (e) {
      toast(e instanceof Error ? e.message : "导入失败");
    }
  };

  const openRun = async () => {
    if (!(await save())) return;
    try {
      const check = await perfApi.readiness(form.id);
      setIssues(check.issues.map((i) => i.message));
      setAuthorized(false);
      setRunOpen(true);
    } catch (e) {
      toast(e instanceof Error ? e.message : "就绪检查失败");
    }
  };

  const startRun = async () => {
    setBusy(true);
    try {
      const res = await perfApi.run({ scenarioId: form.id, authorized });
      setRunOpen(false);
      toast("压测已启动，进度见全局任务悬浮窗");
      navigate(`/project/${projectId}/perf/runs/${res.execution.id}`);
    } catch (e) {
      toast(e instanceof Error ? e.message : "启动失败");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      <Card
        title="场景配置"
        extra={
          <div className="flex items-center gap-2">
            <Btn v="secondary" size="sm" onClick={() => setImportOpen(true)}>从接口导入</Btn>
            <Btn v="secondary" size="sm" loading={busy} onClick={() => void save()}>保存</Btn>
            <Btn size="sm" onClick={() => void openRun()}>开始压测</Btn>
          </div>
        }
      >
        <div className="grid grid-cols-2 gap-3">
          <Field label="场景名称">
            <Input value={form.name} onChange={(e) => patch({ name: e.target.value })} />
          </Field>
          <Field label="状态">
            <Select opts={[{ value: "草稿", label: "草稿" }, { value: "就绪", label: "就绪" }, { value: "已归档", label: "已归档" }]}
              value={form.status} onChange={(e) => patch({ status: e.target.value as PerfScenario["status"] })} />
          </Field>
          <Field label="说明" className="col-span-2">
            <Input value={form.description} placeholder="这个场景压的是什么链路"
              onChange={(e) => patch({ description: e.target.value })} />
          </Field>
        </div>

        <div className="mt-4 grid grid-cols-4 gap-3">
          <Field label="并发(VU)" hint={overLimit ? "超过上限 2000" : undefined}>
            <Input type="number" min={1} value={form.thread.vus}
              onChange={(e) => patchThread({ vus: Number(e.target.value) || 1 })} />
          </Field>
          <Field label="Ramp-up(秒)" hint={rampTooLong ? "不能超过持续时长" : undefined}>
            <Input type="number" min={0} value={form.thread.rampUpSeconds}
              onChange={(e) => patchThread({ rampUpSeconds: Number(e.target.value) || 0 })} />
          </Field>
          <Field label="持续时长(秒)" hint="与循环次数二选一">
            <Input type="number" min={0} value={form.thread.durationSeconds}
              onChange={(e) => patchThread({ durationSeconds: Number(e.target.value) || 0, loops: 0 })} />
          </Field>
          <Field label="循环次数" hint="0 表示按持续时长">
            <Input type="number" min={0} value={form.thread.loops}
              onChange={(e) => patchThread({ loops: Number(e.target.value) || 0, durationSeconds: 0 })} />
          </Field>
        </div>
      </Card>

      <Card title="场景变量" extra={<span className="text-[11px] text-ink-400">用 ${"${变量名}"} 在 URL / 请求体 / 参数中引用</span>}>
        <div className="space-y-2">
          {form.variables.map((pair, i) => (
            <div key={i} className="flex items-center gap-2">
              <Input className="w-40" value={pair.name} placeholder="变量名"
                onChange={(e) => patch({ variables: form.variables.map((p, idx) => idx === i ? { ...p, name: e.target.value } : p) })} />
              <Input className="flex-1" value={pair.value} placeholder="值"
                onChange={(e) => patch({ variables: form.variables.map((p, idx) => idx === i ? { ...p, value: e.target.value } : p) })} />
              <Btn v="ghost" size="sm"
                onClick={() => patch({ variables: form.variables.filter((_, idx) => idx !== i) })}>移除</Btn>
            </div>
          ))}
        </div>
        <Btn v="text" size="sm" className="mt-1"
          onClick={() => patch({ variables: [...form.variables, { name: "", value: "" }] })}>+ 添加变量</Btn>
      </Card>

      <Card
        title={`压测步骤（${steps.length}）`}
        extra={<Btn v="secondary" size="sm" onClick={() => setSteps([...steps, emptyStep(steps.length)])}>+ 添加步骤</Btn>}
      >
        {steps.length === 0 ? (
          <div className="py-6 text-center text-[12px] text-ink-400">
            还没有步骤，点「从接口导入」或「添加步骤」开始配置
          </div>
        ) : (
          <div className="space-y-2">
            {steps.map((step, index) => (
              <div key={step.id}
                draggable
                onDragStart={() => setDragIndex(index)}
                onDragOver={(e) => e.preventDefault()}
                onDrop={() => {
                  if (dragIndex === null || dragIndex === index) return;
                  const next = [...steps];
                  const [moved] = next.splice(dragIndex, 1);
                  next.splice(index, 0, moved);
                  setSteps(next);
                  setDragIndex(null);
                }}>
                <StepCard
                  step={step}
                  index={index}
                  onChange={(value) => setSteps(steps.map((s, i) => i === index ? value : s))}
                  onRemove={() => setSteps(steps.filter((_, i) => i !== index))}
                  onDuplicate={() => setSteps([...steps.slice(0, index + 1), { ...step, id: `${step.id}-copy` }, ...steps.slice(index + 1)])}
                />
              </div>
            ))}
            <div className="text-[11px] text-ink-400">拖拽步骤卡片可调整执行顺序</div>
          </div>
        )}
      </Card>

      <Card title="数据集与 SLA">
        <div className="grid grid-cols-2 gap-3">
          <Field label="参数化数据集" hint="CSV 列名可直接作为 ${列名} 引用">
            <div className="flex items-center gap-2">
              <Select className="flex-1" opts={[{ value: "", label: "不使用数据集" },
                ...datasets.map((d) => ({ value: d.id, label: `${d.name}（${d.rowCount} 行）` }))]}
                value={form.datasetId} onChange={(e) => patch({ datasetId: e.target.value })} />
              <label className="cursor-pointer text-[12px] text-brand-600">
                上传 CSV
                <input type="file" accept=".csv,text/csv" className="hidden"
                  onChange={(e) => { const f = e.target.files?.[0]; if (f) void uploadDataset(f); }} />
              </label>
            </div>
          </Field>
          <Field label="已知变量" hint={[...knownVars].slice(0, 8).join("、") || "暂无"}>
            <div className="flex h-9 flex-wrap items-center gap-1">
              {[...knownVars].slice(0, 6).map((v) => <Tag key={v} t={v} c="gray" dot={false} />)}
            </div>
          </Field>
          <Field label="P95 上限(ms)">
            <Input type="number" min={1} value={form.sla.p95Ms}
              onChange={(e) => patch({ sla: { ...form.sla, p95Ms: Number(e.target.value) || 1 } })} />
          </Field>
          <Field label="错误率上限(%)">
            <Input type="number" min={0} step="0.1" value={form.sla.errorRatePercent}
              onChange={(e) => patch({ sla: { ...form.sla, errorRatePercent: Number(e.target.value) || 0 } })} />
          </Field>
          <Field label="最低 TPS" hint="0 表示不校验">
            <Input type="number" min={0} value={form.sla.minTps}
              onChange={(e) => patch({ sla: { ...form.sla, minTps: Number(e.target.value) || 0 } })} />
          </Field>
        </div>
      </Card>

      <ScenarioModals
        importOpen={importOpen}
        onCloseImport={() => setImportOpen(false)}
        apis={apis}
        picked={picked}
        onTogglePick={(id) => setPicked((prev) => prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id])}
        onImport={() => void importApis()}
        runOpen={runOpen}
        onCloseRun={() => setRunOpen(false)}
        targetUrl={displayUrl}
        threadLabel={`${form.thread.vus} VU · ${form.thread.durationSeconds || `${form.thread.loops} 次循环`}`}
        issues={issues}
        authorized={authorized}
        onAuthorized={setAuthorized}
        busy={busy}
        onStart={() => void startRun()}
      />
    </div>
  );
}
