import { useState, type FormEvent } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import type { QualitySkill } from "@/api/types";
import { Btn, Card, Field, Stat, Tag, Textarea } from "@/components/ui";
import { Code, errorClass, errorText, json, selectClass, type QualityProps } from "./shared";

const gate = "release-readiness-check";
const gateInputs = new Set(["quality-report-generation", "defect-risk-analysis"]);

export function QualityAgent({ pid, api, workspace, catalog, refresh }: QualityProps) {
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const grouped = new Set(catalog.skills.flatMap(item => item.members ?? []));
  const available = catalog.skills.filter(item => !grouped.has(item.id));
  const requested = params.get("skill") ?? "";
  const initial = available.find(item => item.id === requested || item.members?.includes(requested)) ??
    catalog.skills.find(item => item.id === "requirements-review") ?? catalog.skills[0];
  const [skill, setSkill] = useState(initial);
  const plainText = skill.tool === "combined-review";
  const [input, setInput] = useState("");
  const [evidenceIds, setEvidenceIds] = useState<string[]>([]);
  const [upstreamIds, setUpstreamIds] = useState<string[]>([]);
  const [useModel, setUseModel] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const upstream = workspace.runs.filter(run => skill.id !== gate || gateInputs.has(run.skill) && run.review === "approved");

  function changeSkill(next: QualitySkill) {
    setSkill(next);
    setInput("");
    setUpstreamIds([]);
    setUseModel(false);
    setError("");
  }

  function toggle(ids: string[], id: string) {
    return ids.includes(id) ? ids.filter(item => item !== id) : [...ids, id];
  }

  async function fillEvidence() {
    setError("");
    setBusy(true);
    try {
      const id = evidenceIds[0];
      const item = await api.evidence(id);
      if (skill.id === "quality-report-generation" && item.kind === "execution" && item.body.trim().startsWith("<")) {
        setInput(json(await api.junit(id)));
        return;
      }
      if (plainText) {
        setInput(item.body);
        return;
      }
      const fields = Object.entries(skill.schema.properties);
      if (fields.length === 1 && fields[0][1].type === "string") {
        const value: unknown = item.body.trim().startsWith("{") ? tryJson(item.body) : undefined;
        if (value && typeof value === "object" && Object.prototype.hasOwnProperty.call(value, fields[0][0])) setInput(json(value));
        else setInput(json({ [fields[0][0]]: item.body }));
        return;
      }
      const value = tryJson(item.body);
      if (!value || typeof value !== "object" || Array.isArray(value)) {
        throw new Error("此 Skill 需要符合输入契约的 JSON 证据");
      }
      setInput(json(value));
    } catch (cause) {
      setError(errorText(cause));
    } finally {
      setBusy(false);
    }
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError("");
    const value = plainText ? { text: input } : tryJson(input);
    if (!value || typeof value !== "object" || Array.isArray(value)) {
      setError("请输入有效的 JSON 对象");
      return;
    }
    setBusy(true);
    try {
      const run = await api.execute({ skill: skill.id, input: value as Record<string, unknown>, evidenceIds, upstreamIds, useModel });
      navigate("/project/" + pid + "/quality/runs?run=" + encodeURIComponent(run.id));
      void refresh().catch(() => undefined);
    } catch (cause) {
      setError(errorText(cause));
    } finally {
      setBusy(false);
    }
  }

  return <div className="space-y-4">
    <div className="grid gap-3 sm:grid-cols-3">
      <Stat label="项目证据" value={workspace.evidence.length} />
      <Stat label="质量任务" value={workspace.runs.length} />
      <Stat label="待审批" value={workspace.runs.filter(run => run.review === "pending").length} />
    </div>
    <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
      <Card title="新建质量任务">
        <form className="space-y-4" onSubmit={submit}>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="专业 Agent">
              <select className={selectClass} value={skill.agent} disabled={busy} onChange={event => {
                const next = available.find(item => item.agent === event.target.value);
                if (next) changeSkill(next);
              }}>
                {Object.entries(catalog.agents).filter(([id]) => available.some(item => item.agent === id)).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
              </select>
            </Field>
            <Field label="Skill">
              <select className={selectClass} value={skill.id} disabled={busy} onChange={event => {
                const next = available.find(item => item.id === event.target.value);
                if (next) changeSkill(next);
              }}>
                {available.filter(item => item.agent === skill.agent).map(item =>
                  <option key={item.id} value={item.id}>{item.title}</option>)}
              </select>
            </Field>
          </div>
          <fieldset disabled={busy || !workspace.canEdit} className="grid gap-3 sm:grid-cols-2">
            <CheckList title="关联证据" choices={workspace.evidence.map(item => ({ id: item.id, label: item.title }))}
              selected={evidenceIds} toggle={id => setEvidenceIds(toggle(evidenceIds, id))} />
            <CheckList title="关联上游任务" choices={upstream.map(run => ({
              id: run.id, label: (catalog.skills.find(item => item.id === run.skill)?.title ?? run.skill) + " · " + run.id.slice(0, 10),
            }))} selected={upstreamIds} toggle={id => setUpstreamIds(toggle(upstreamIds, id))} />
          </fieldset>
          <div className="flex flex-wrap gap-2">
            <Btn type="button" v="secondary" disabled={busy} onClick={() => setInput(plainText ? String(skill.examples[0].input.text) : json(skill.examples[0].input))}>填入正例</Btn>
            <Btn type="button" v="secondary" disabled={busy || evidenceIds.length !== 1} onClick={fillEvidence}>从证据填入</Btn>
          </div>
          <Field label={plainText ? "评审材料" : "任务输入"} hint={plainText ? "粘贴正文，或从项目证据填入。" : "使用 JSON 填写，字段定义见右侧 Skill 契约。"}>
            <Textarea className="w-full font-mono" rows={7} required spellCheck={false} value={input}
              onChange={event => setInput(event.target.value)} />
          </Field>
          {skill.modelEnabled && <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={useModel} onChange={event => setUseModel(event.target.checked)} />使用本地 Ollama 补充评审
          </label>}
          {error && <p role="alert" className={errorClass}>{error}</p>}
          <Btn type="submit" loading={busy} disabled={!workspace.canEdit}>运行 Skill</Btn>
          {!workspace.canEdit && <p className="text-xs text-ink-500">当前角色可以查看结果与契约。运行任务需要开发者或管理员权限。</p>}
        </form>
      </Card>
      <Card title={skill.title} extra={<Tag t={"v" + skill.version} c="gray" dot={false} />}>
        <p className="text-sm text-ink-700">{skill.description}</p>
        {skill.id === gate && <p className="mt-3 text-xs text-ink-600">各选一项已审批的质量报告和缺陷风险任务，再填写通过率阈值。</p>}
        <dl className="mt-4 text-xs text-ink-600">
          <dt className="font-medium">执行工具</dt><dd className="mt-1 font-mono">{skill.tool}</dd>
        </dl>
        <details className="mt-4 space-y-2 border-t border-line pt-3 text-sm">
          <summary className="cursor-pointer font-medium">输入 Schema</summary><Code value={skill.schema} />
        </details>
      </Card>
    </div>
  </div>;
}

function tryJson(value: string): unknown {
  try { return JSON.parse(value); } catch { return undefined; }
}

function CheckList({ title, choices, selected, toggle }: {
  title: string; choices: { id: string; label: string }[]; selected: string[]; toggle: (id: string) => void;
}) {
  return <fieldset className="min-w-0 rounded-lg border border-line px-3 pb-2">
    <legend className="px-1 text-xs font-medium text-ink-600">{title}</legend>
    <div className="max-h-32 space-y-1 overflow-auto py-1">
      {choices.length === 0 && <p className="text-xs text-ink-500">暂无可关联记录</p>}
      {choices.map(item => <label key={item.id} className="flex items-start gap-2 py-1 text-xs text-ink-700">
        <input type="checkbox" className="mt-0.5 accent-brand-500" checked={selected.includes(item.id)}
          disabled={selected.length >= 30 && !selected.includes(item.id)} onChange={() => toggle(item.id)} />
        <span className="break-all">{item.label}</span>
      </label>)}
    </div>
  </fieldset>;
}
