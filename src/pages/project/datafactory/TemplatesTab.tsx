import { useState } from "react";
import { dataFactoryApi } from "@/api";
import type { DataField, DataStep, DataTemplate, LedgerEnv } from "@/api/types";
import { useApp } from "@/store/app";
import { Btn, Card, Empty, Field, Input, Modal, Select, Table, Tag, Textarea } from "@/components/ui";

const FIELD_TYPES: DataField["type"][] = ["name", "phone", "email", "seq", "uuid", "template", "const"];

interface StepForm {
  name: string; method: DataStep["method"]; path: string;
  bodyText: string; extractText: string; saveText: string;
}

const EMPTY = {
  id: "", name: "", kind: "dataset" as DataTemplate["kind"], count: "20", ttlHours: "24",
  envId: "", description: "",
  fields: [{ name: "姓名", type: "name" as DataField["type"], value: "" }] as DataField[],
  jsonSchemaText: "",
  steps: [] as StepForm[],
};

const SCHEMA_SAMPLE = JSON.stringify({
  type: "object",
  properties: {
    userId: { type: "integer", minimum: 1001, maximum: 1100 },
    name: { type: "string", minLength: 6 },
    email: { type: "string", format: "email" },
    level: { type: "string", enum: ["普通", "黄金", "铂金"] },
    vip: { type: "boolean" },
  },
}, null, 2);

/** 步骤表单 ⇄ 结构体：body 用 JSON、extract 用「变量=JSONPath」、save 用「JSONPath|删除路径」逐行编辑 */
function toPayload(form: typeof EMPTY) {
  let jsonSchema: Record<string, unknown> | undefined;
  if (form.kind === "dataset" && form.jsonSchemaText.trim()) {
    try {
      jsonSchema = JSON.parse(form.jsonSchemaText) as Record<string, unknown>;
    } catch {
      throw new Error("JSON Schema 不是合法 JSON");
    }
  }
  return {
    id: form.id || undefined,
    name: form.name,
    kind: form.kind,
    count: Number(form.count) || 20,
    ttlHours: Number(form.ttlHours) || 24,
    envId: form.envId,
    description: form.description,
    fields: form.kind === "dataset" && !jsonSchema ? form.fields.filter((f) => f.name.trim()) : [],
    jsonSchema: jsonSchema ?? {},
    steps: form.kind === "env-instance" ? form.steps.map((s) => ({
      name: s.name, method: s.method, path: s.path,
      body: s.bodyText.trim() ? JSON.parse(s.bodyText) : null,
      extract: s.extractText.split("\n").map((l) => l.trim()).filter(Boolean)
        .map((l) => ({ name: l.split("=")[0].trim(), path: l.slice(l.indexOf("=") + 1).trim() })),
      save: s.saveText.split("\n").map((l) => l.trim()).filter(Boolean)
        .map((l) => ({ path: l.split("|")[0].trim(), deletePath: (l.split("|")[1] ?? "").trim() })),
    })) : [],
  };
}

export function TemplatesTab({ templates, envs, reload }: { templates: DataTemplate[]; envs: LedgerEnv[]; reload: () => void }) {
  const { toast, setDockOpen } = useApp();
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({ ...EMPTY });
  const [aiPrompt, setAiPrompt] = useState("");
  const [aiConflicts, setAiConflicts] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);

  const edit = (t: DataTemplate) => {
    setForm({
      id: t.id, name: t.name, kind: t.kind, count: String(t.count), ttlHours: String(t.ttlHours),
      envId: t.envId, description: t.description,
      fields: t.fields.length ? t.fields : EMPTY.fields,
      jsonSchemaText: t.jsonSchema && Object.keys(t.jsonSchema).length ? JSON.stringify(t.jsonSchema, null, 2) : "",
      steps: (t.steps ?? []).map((s) => ({
        name: s.name, method: s.method, path: s.path,
        bodyText: s.body ? JSON.stringify(s.body, null, 2) : "",
        extractText: (s.extract ?? []).map((e) => `${e.name}=${e.path}`).join("\n"),
        saveText: (s.save ?? []).map((e) => `${e.path}|${e.deletePath ?? ""}`).join("\n"),
      })),
    });
    setAiConflicts([]);
    setOpen(true);
  };

  const aiDraft = async () => {
    if (!aiPrompt.trim()) { toast("请描述要造的数据"); return; }
    try {
      const draft = await dataFactoryApi.aiDraft(aiPrompt.trim());
      setForm((current) => ({
        ...current,
        name: draft.name ?? current.name,
        kind: (draft.kind as DataTemplate["kind"]) ?? "dataset",
        count: String(draft.count ?? 20),
        fields: (draft.fields ?? []).map((f) => ({ name: f.name, type: f.type, value: f.value ?? "" })),
      }));
      setAiConflicts(draft.conflicts ?? []);
      toast("草稿已填入表单，请核对后保存");
    } catch (err) {
      toast(err instanceof Error ? err.message : "草稿生成失败");
    }
  };

  const save = async () => {
    setBusy(true);
    try {
      const payload = toPayload(form);
      if (form.id) await dataFactoryApi.updateTemplate(form.id, payload);
      else await dataFactoryApi.createTemplate(payload);
      setOpen(false);
      reload();
      toast(form.id ? "模板已更新" : "模板已保存（草稿确认后生效）");
    } catch (err) {
      toast(err instanceof Error ? err.message : "保存失败");
    } finally {
      setBusy(false);
    }
  };

  const run = async (t: DataTemplate) => {
    setDockOpen(true);
    await dataFactoryApi.runTemplate(t.id);
    toast(`造数任务已派发：${t.name}`);
  };

  return (
    <Card title="造数模板" extra={<Btn onClick={() => { setForm({ ...EMPTY }); setAiConflicts([]); setOpen(true); }}>新建模板</Btn>}>
      <Table
        cols={["名称", "形态", "分级", "条数", "TTL", "更新时间", ""]}
        rows={templates.map((t) => [
          t.name,
          <Tag key="k" t={t.kind === "dataset" ? "参数化数据集" : "环境实例"} c={t.kind === "dataset" ? "blue" : "amber"} dot={false} />,
          t.grade,
          String(t.count),
          `${t.ttlHours}h`,
          t.updatedAt,
          <span key="a" className="flex gap-1">
            <Btn v="ghost" onClick={() => void run(t)}>运行</Btn>
            <Btn v="ghost" onClick={() => edit(t)}>编辑</Btn>
          </span>,
        ])}
      />
      {templates.length === 0 && (
        <Empty
          title="暂无造数模板"
          description="这里是造数模板库，定义测试数据怎么生成。数据集模板零外部副作用，建议先从这里开始；环境实例模板需要先在「环境台账」登记环境。"
          actionText="新建造数模板"
          onAction={() => setOpen(true)}
        />
      )}

      <Modal open={open} title={form.id ? `编辑模板 · ${form.name}` : "新建造数模板"} onClose={() => setOpen(false)}>
        <div className="space-y-3">
          <div className="rounded-lg border border-ink-100 p-2.5">
            <div className="mb-2 text-[11px] font-medium text-ink-600">生成草稿（先生成、再核对、后保存）</div>
            <div className="flex gap-2">
              <Input className="flex-1" value={aiPrompt} onChange={(e) => setAiPrompt(e.target.value)}
                placeholder="例如：生成 20 个用户档案，姓名、手机号、邮箱属于同一个人" />
              <Btn v="ghost" onClick={() => void aiDraft()}>生成草稿</Btn>
            </div>
            {aiConflicts.length > 0 && (
              <div className="mt-1.5 text-[10px] text-amber-600">模型输出校验：{aiConflicts.join("；")}</div>
            )}
          </div>

          <div className="grid grid-cols-2 gap-3">
            <Field label="名称"><Input className="w-full" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
            <Field label="形态">
              <Select className="w-full" opts={["dataset", "env-instance"]} value={form.kind}
                onChange={(e) => setForm({ ...form, kind: e.target.value as DataTemplate["kind"] })} />
            </Field>
            <Field label="条数 / 轮数"><Input className="w-full" value={form.count} onChange={(e) => setForm({ ...form, count: e.target.value })} /></Field>
            <Field label="TTL（小时）"><Input className="w-full" value={form.ttlHours} onChange={(e) => setForm({ ...form, ttlHours: e.target.value })} /></Field>
          </div>

          {form.kind === "dataset" ? (
            <div>
              <div className="mb-1.5 flex items-center gap-2">
                <span className="text-[11px] font-medium text-ink-600">字段定义</span>
                <Btn v={form.jsonSchemaText ? "ghost" : "primary"} size="sm"
                  onClick={() => setForm({ ...form, jsonSchemaText: "" })}>字段列表</Btn>
                <Btn v={form.jsonSchemaText ? "primary" : "ghost"} size="sm"
                  onClick={() => setForm({ ...form, jsonSchemaText: form.jsonSchemaText || SCHEMA_SAMPLE })}>JSON Schema</Btn>
              </div>
              {form.jsonSchemaText ? (
                <div>
                  <Textarea className="w-full font-mono text-[11px]" rows={12} value={form.jsonSchemaText}
                    onChange={(e) => setForm({ ...form, jsonSchemaText: e.target.value })} />
                  <div className="mt-1 text-[10px] text-ink-400">
                    按 JSON Schema 生成确定性数据：支持 string/integer/number/boolean/array/object、enum、
                    format(email/uuid/date/date-time/uri)、minLength/maximum 等常用约束；根节点须为 object。
                  </div>
                </div>
              ) : (
                <>
              <div className="mb-1.5 text-[11px] font-medium text-ink-600">字段（template 可用 ${"{seq}"} 或本行字段名，保证行内一致）</div>
              {form.fields.map((f, i) => (
                <div key={i} className="mb-1.5 flex gap-1.5">
                  <Input className="w-28" value={f.name} placeholder="字段名"
                    onChange={(e) => setForm({ ...form, fields: form.fields.map((x, j) => j === i ? { ...x, name: e.target.value } : x) })} />
                  <Select className="w-32" opts={FIELD_TYPES} value={f.type}
                    onChange={(e) => setForm({ ...form, fields: form.fields.map((x, j) => j === i ? { ...x, type: e.target.value as DataField["type"] } : x) })} />
                  <Input className="flex-1" value={f.value ?? ""} placeholder="template/const 时的值"
                    onChange={(e) => setForm({ ...form, fields: form.fields.map((x, j) => j === i ? { ...x, value: e.target.value } : x) })} />
                  <Btn v="danger" onClick={() => setForm({ ...form, fields: form.fields.filter((_, j) => j !== i) })}>删</Btn>
                </div>
              ))}
              <Btn v="ghost" onClick={() => setForm({ ...form, fields: [...form.fields, { name: "", type: "const", value: "" }] })}>+ 字段</Btn>
                </>
              )}
            </div>
          ) : (
            <div>
              <div className="mb-1.5 text-[11px] font-medium text-ink-600">造数步骤（变量 ${"{seq}"} 可用；extract 每行「变量=JSONPath」；save 每行「JSONPath|删除路径」）</div>
              <Field label="目标环境">
                <Select className="w-full" opts={["", ...envs.map((e) => e.id)]} value={form.envId}
                  onChange={(e) => setForm({ ...form, envId: e.target.value })} />
              </Field>
              {form.steps.map((s, i) => (
                <div key={i} className="mb-2 rounded border border-ink-100 p-2">
                  <div className="flex gap-1.5">
                    <Input className="w-28" value={s.name} placeholder="步骤名"
                      onChange={(e) => setForm({ ...form, steps: form.steps.map((x, j) => j === i ? { ...x, name: e.target.value } : x) })} />
                    <Select className="w-24" opts={["POST", "PUT", "PATCH", "GET"]} value={s.method}
                      onChange={(e) => setForm({ ...form, steps: form.steps.map((x, j) => j === i ? { ...x, method: e.target.value as DataStep["method"] } : x) })} />
                    <Input className="flex-1" value={s.path} placeholder="/api/users"
                      onChange={(e) => setForm({ ...form, steps: form.steps.map((x, j) => j === i ? { ...x, path: e.target.value } : x) })} />
                    <Btn v="danger" onClick={() => setForm({ ...form, steps: form.steps.filter((_, j) => j !== i) })}>删</Btn>
                  </div>
                  <Textarea className="mt-1.5 w-full" rows={2} value={s.bodyText} placeholder='请求体 JSON，如 {"name": "测试${seq}"}'
                    onChange={(e) => setForm({ ...form, steps: form.steps.map((x, j) => j === i ? { ...x, bodyText: e.target.value } : x) })} />
                  <div className="mt-1.5 grid grid-cols-2 gap-1.5">
                    <Textarea rows={2} value={s.extractText} placeholder="userId=$.data.id"
                      onChange={(e) => setForm({ ...form, steps: form.steps.map((x, j) => j === i ? { ...x, extractText: e.target.value } : x) })} />
                    <Textarea rows={2} value={s.saveText} placeholder="$.data.id|/api/users/${userId}"
                      onChange={(e) => setForm({ ...form, steps: form.steps.map((x, j) => j === i ? { ...x, saveText: e.target.value } : x) })} />
                  </div>
                </div>
              ))}
              <Btn v="ghost" onClick={() => setForm({ ...form, steps: [...form.steps, { name: "", method: "POST", path: "", bodyText: "", extractText: "", saveText: "" }] })}>+ 步骤</Btn>
            </div>
          )}

          <div className="flex justify-end gap-2 pt-1">
            <Btn v="ghost" onClick={() => setOpen(false)}>取消</Btn>
            <Btn v="primary" disabled={busy} onClick={() => void save()}>{busy ? "保存中…" : "保存模板"}</Btn>
          </div>
        </div>
      </Modal>
    </Card>
  );
}