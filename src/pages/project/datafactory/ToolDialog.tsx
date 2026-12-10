/** 工具弹窗：按参数声明渲染表单（不写工具分支），执行并展示结果。 */
import { useEffect, useState } from "react";
import { dataToolsApi } from "@/api";
import type { ToolDef, ToolResult } from "@/api/types";
import { useApp } from "@/store/app";
import { Btn, Field, Input, Modal, Select, Tag } from "@/components/ui";

function fieldValue(param: ToolDef["params"][number]): unknown {
  return param.example ?? param.default ?? (param.type === "int" || param.type === "number" ? 1 : "");
}

function renderValue(value: unknown): string {
  if (value === null || value === undefined) return "—";
  return typeof value === "string" ? value : JSON.stringify(value, null, 2);
}

export function ToolDialog({
  tool, onClose, onSaved,
}: {
  tool: ToolDef | null;
  onClose: () => void;
  onSaved: () => void;
}) {
  const { toast } = useApp();
  const [params, setParams] = useState<Record<string, unknown>>({});
  const [result, setResult] = useState<ToolResult | null>(null);
  const [save, setSave] = useState(false);
  const [tags, setTags] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!tool) return;
    const next: Record<string, unknown> = {};
    for (const param of tool.params) next[param.name] = fieldValue(param);
    setParams(next);
    setResult(null);
    setError("");
    setSave(false);
    setTags("");
  }, [tool]);

  if (!tool) return null;

  const run = async (asBatch: boolean) => {
    setBusy(true);
    setError("");
    try {
      if (asBatch) {
        const count = Number(params.count ?? 5) || 5;
        const res = await dataToolsApi.batch({
          key: tool.key, params, count, save, tags: tags ? tags.split(",").map((t) => t.trim()) : [],
        });
        setResult({ value: res.values, kind: "list" });
        toast(`已生成 ${res.count} 条`);
      } else {
        const res = await dataToolsApi.execute({
          key: tool.key, params, save, tags: tags ? tags.split(",").map((t) => t.trim()) : [],
        });
        setResult(res);
      }
      if (save) onSaved();
    } catch (e) {
      setError(e instanceof Error ? e.message : "执行失败");
    } finally {
      setBusy(false);
    }
  };

  const download = () => {
    if (!result?.download) return;
    const link = document.createElement("a");
    link.href = result.download.dataUrl;
    link.download = result.download.filename;
    link.click();
  };

  return (
    <Modal
      open
      title={`${tool.name} · ${tool.key}`}
      width="max-w-2xl"
      onClose={onClose}
      footer={
        <>
          <Btn v="ghost" onClick={onClose}>关闭</Btn>
          <Btn v="secondary" loading={busy} onClick={() => void run(true)}>批量生成</Btn>
          <Btn loading={busy} disabled={!tool.available} onClick={() => void run(false)}>执行</Btn>
        </>
      }
    >
      <div className="space-y-3">
        {!tool.available && (
          <div className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-[11px] text-amber-700">
            依赖未安装：{tool.requires.join("、")}。安装后即可使用，当前不返回伪造结果。
          </div>
        )}
        <div className="text-[12px] text-ink-500">{tool.description}</div>
        <div className="text-[11px] text-ink-400">
          可在任意支持变量的输入中写 <code className="font-mono">{`\${${tool.key}(${tool.params.map((p) => p.name).join(", ")})}`}</code>
        </div>

        {tool.params.length > 0 && (
          <div className="grid grid-cols-2 gap-3">
            {tool.params.map((param) => (
              <Field key={param.name} label={param.label + (param.required ? " *" : "")}
                hint={param.description || undefined}>
                {param.type === "bool" ? (
                  <label className="flex h-9 items-center gap-2 text-[12px] text-ink-600">
                    <input type="checkbox" checked={Boolean(params[param.name])}
                      onChange={(e) => setParams({ ...params, [param.name]: e.target.checked })} />
                    {param.label}
                  </label>
                ) : param.type === "text" ? (
                  <textarea
                    className="min-h-[72px] w-full rounded-lg border border-line px-2.5 py-2 font-mono text-[12px] outline-none focus:border-brand-400"
                    value={String(params[param.name] ?? "")}
                    onChange={(e) => setParams({ ...params, [param.name]: e.target.value })}
                  />
                ) : (
                  <Input
                    type={param.type === "int" || param.type === "number" ? "number" : "text"}
                    value={String(params[param.name] ?? "")}
                    onChange={(e) => setParams({
                      ...params,
                      [param.name]: param.type === "int" || param.type === "number"
                        ? Number(e.target.value) : e.target.value,
                    })}
                  />
                )}
              </Field>
            ))}
          </div>
        )}

        <div className="flex items-center gap-3 rounded-lg bg-ink-50 px-3 py-2">
          <label className="flex items-center gap-2 text-[12px] text-ink-600">
            <input type="checkbox" checked={save} onChange={(e) => setSave(e.target.checked)} /> 保存到历史
          </label>
          {save && (
            <Input className="w-56" placeholder="标签，逗号分隔" value={tags}
              onChange={(e) => setTags(e.target.value)} />
          )}
        </div>

        {error && <div className="rounded-lg bg-rose-50 px-3 py-2 text-[11px] text-rose-700">{error}</div>}

        {result && (
          <div className="rounded-lg border border-line p-3">
            <div className="mb-2 flex items-center justify-between">
              <span className="text-[11px] font-medium text-ink-600">执行结果</span>
              <div className="flex items-center gap-2">
                <Tag t={result.kind} c="gray" dot={false} />
                {result.download && <Btn v="text" size="sm" onClick={download}>下载 {result.download.filename}</Btn>}
              </div>
            </div>
            {result.kind === "image" ? (
              <img src={String((result.value as { dataUrl?: string })?.dataUrl ?? "")} alt="生成结果"
                className="max-h-64 rounded border border-line" />
            ) : (
              <pre className="max-h-64 overflow-auto rounded bg-ink-50 p-2 font-mono text-[11px] text-ink-700">
                {renderValue(result.value)}
              </pre>
            )}
          </div>
        )}
      </div>
    </Modal>
  );
}
