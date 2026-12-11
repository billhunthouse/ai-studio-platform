import { useEffect, useMemo, useState } from "react";
import { apiTestApi } from "@/api";
import type { ScenarioGenerationResult, TestCase } from "@/api/types";
import { useApp } from "@/store/app";
import { Btn, Input, Modal, Tag } from "@/components/ui";

/** 新建场景：从功能用例或接口用例选择来源。 */
export function ScenarioSourceModal({ open, type, cases, onClose, onGenerated }: {
  open: boolean;
  type: "functional_case" | "api_case";
  cases: TestCase[];
  onClose: () => void;
  onGenerated: (result: ScenarioGenerationResult) => void;
}) {
  const { toast } = useApp();
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [query, setQuery] = useState("");
  const [preview, setPreview] = useState<ScenarioGenerationResult | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!open) return;
    setSelected(new Set());
    setQuery("");
    setPreview(null);
  }, [open, type]);

  const list = useMemo(() => {
    const keyword = query.trim().toLowerCase();
    return cases.filter((item) => !keyword
      || item.title.toLowerCase().includes(keyword)
      || item.module.toLowerCase().includes(keyword)
      || (item.relatedApi || "").toLowerCase().includes(keyword));
  }, [cases, query]);

  const toggle = (id: string) => {
    const next = new Set(selected);
    if (next.has(id)) next.delete(id); else next.add(id);
    setSelected(next);
    setPreview(null);
  };

  const runPreview = async () => {
    if (selected.size === 0) return;
    setBusy(true);
    try {
      setPreview(await apiTestApi.previewScenario(type, Array.from(selected)));
    } catch (e) {
      toast(e instanceof Error ? e.message : "预览失败");
    } finally {
      setBusy(false);
    }
  };

  const generate = async () => {
    if (selected.size === 0) return;
    setBusy(true);
    try {
      const result = type === "functional_case"
        ? await apiTestApi.fromFunctionalCases(Array.from(selected))
        : await apiTestApi.fromApiCases(Array.from(selected));
      onGenerated(result);
      toast(result.existingId
        ? `已存在同来源场景：${result.name}`
        : `已生成场景「${result.name}」，共 ${result.steps.length} 步${result.warnings.length ? `，${result.warnings.length} 条警告` : ""}`);
      onClose();
    } catch (e) {
      toast(e instanceof Error ? e.message : "生成失败");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal open={open} title={type === "functional_case" ? "从功能用例生成场景" : "从接口用例编排场景"}
      onClose={onClose} width="max-w-4xl"
      footer={<>
        <Btn v="ghost" onClick={onClose}>取消</Btn>
        <Btn v="secondary" loading={busy} disabled={selected.size === 0} onClick={() => void runPreview()}>预览</Btn>
        <Btn loading={busy} disabled={selected.size === 0} onClick={() => void generate()}>
          生成场景（{selected.size}）
        </Btn>
      </>}>
      <div className="space-y-2">
        <div className="flex items-center gap-2">
          <Input className="h-8 w-64 text-[11px]" placeholder="搜索用例/接口/模块" value={query}
            onChange={(e) => setQuery(e.target.value)} />
          <Btn v="ghost" size="sm" onClick={() => setSelected(selected.size === list.length ? new Set() : new Set(list.map((item) => item.id)))}>
            {selected.size === list.length && list.length > 0 ? "取消全选" : "全选当前"}
          </Btn>
          <span className="text-[10px] text-ink-400">已选 {selected.size} / {cases.length}</span>
        </div>
        <div className="max-h-[42vh] space-y-1 overflow-auto">
          {list.map((item) => (
            <label key={item.id} className="flex cursor-pointer items-center gap-2 rounded-lg border border-ink-100 px-3 py-2 hover:bg-ink-50">
              <input type="checkbox" checked={selected.has(item.id)} onChange={() => toggle(item.id)} />
              <span className="min-w-0 flex-1 truncate text-[11px] text-ink-700">{item.title}</span>
              <span className="text-[10px] text-ink-400">{item.module || "—"}</span>
              {item.relatedApi ? <code className="max-w-44 truncate font-mono text-[10px] text-ink-400">{item.relatedApi}</code> : <Tag t="无接口" c="amber" dot={false} />}
            </label>
          ))}
          {list.length === 0 && <div className="py-8 text-center text-[11px] text-ink-400">没有匹配的用例</div>}
        </div>
        {preview && (
          <div className="rounded-lg border border-line bg-ink-50/60 p-3 text-[11px]">
            <div className="mb-1 font-medium text-ink-700">
              预览：{preview.steps.length} 步{preview.existingId ? ` · 已存在场景 ${preview.name}` : ""}
            </div>
            <div className="max-h-32 space-y-0.5 overflow-auto">
              {preview.steps.map((step) => (
                <div key={step.id} className="flex items-center gap-2">
                  <Tag t={step.unmapped ? "未映射" : "步骤"} c={step.unmapped ? "amber" : "gray"} dot={false} />
                  <code className="font-mono text-[10px] text-ink-700">{step.endpoint || "—"}</code>
                  <span className="truncate text-ink-500">{step.name}</span>
                </div>
              ))}
            </div>
            {preview.warnings.length > 0 && (
              <div className="mt-2 rounded bg-amber-50 px-2 py-1 text-[10px] text-amber-700">
                {preview.warnings.map((warning, index) => <div key={index}>· {warning}</div>)}
              </div>
            )}
          </div>
        )}
      </div>
    </Modal>
  );
}
