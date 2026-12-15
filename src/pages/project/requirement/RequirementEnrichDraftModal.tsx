import { useEffect, useState } from "react";
import type { EnrichAcceptance, EnrichBusinessRule, RequirementEnrichDraft } from "@/api/requirements";
import { Btn, Field, Modal, Tag, Textarea } from "@/components/ui";

interface EditAcceptance extends Omit<EnrichAcceptance, "then"> {
  thenText: string;
}

function editableAcceptance(items: EnrichAcceptance[]): EditAcceptance[] {
  return items.map((item) => ({
    ...item,
    thenText: (item.then ?? []).join("\n"),
  }));
}

function payloadAcceptance(items: EditAcceptance[]): EnrichAcceptance[] {
  return items.map((item) => {
    const { thenText, ...rest } = item;
    return {
      ...rest,
      given: rest.given.trim(),
      when: rest.when.trim(),
      then: thenText.split("\n").map((line) => line.trim()).filter(Boolean),
    };
  });
}

export function RequirementEnrichDraftModal({
  open,
  draft,
  saving,
  onClose,
  onSave,
}: {
  open: boolean;
  draft: RequirementEnrichDraft | null;
  saving: boolean;
  onClose: () => void;
  onSave: (businessRules: EnrichBusinessRule[], acceptance: EnrichAcceptance[]) => void;
}) {
  const [rules, setRules] = useState<EnrichBusinessRule[]>([]);
  const [acceptance, setAcceptance] = useState<EditAcceptance[]>([]);

  useEffect(() => {
    if (!open || !draft) return;
    setRules(draft.businessRules.map((item) => ({ ...item })));
    setAcceptance(editableAcceptance(draft.acceptance));
  }, [open, draft]);

  const updateRule = (index: number, text: string) => {
    setRules((prev) => prev.map((item, i) => (i === index ? { ...item, text } : item)));
  };
  const removeRule = (index: number) => {
    setRules((prev) => prev.filter((_, i) => i !== index));
  };
  const addRule = () => setRules((prev) => [...prev, { text: "" }]);

  const updateAcceptance = (index: number, patch: Partial<EditAcceptance>) => {
    setAcceptance((prev) => prev.map((item, i) => (i === index ? { ...item, ...patch } : item)));
  };
  const removeAcceptance = (index: number) => {
    setAcceptance((prev) => prev.filter((_, i) => i !== index));
  };
  const addAcceptance = () => {
    setAcceptance((prev) => [...prev, { given: "", when: "", then: [], thenText: "" }]);
  };

  const hasRules = rules.some((item) => item.text.trim());
  const hasAcceptance = acceptance.some(
    (item) => item.given.trim() && item.when.trim() && item.thenText.split("\n").some((line) => line.trim()),
  );
  const canSave = !saving && (hasRules || hasAcceptance);

  const submit = () => {
    if (!canSave) return;
    const businessRules = rules
      .map((item) => ({ ...item, text: item.text.trim() }))
      .filter((item) => item.text);
    const normalizedAcceptance = payloadAcceptance(acceptance)
      .filter((item) => item.given && item.when && item.then.length > 0);
    onSave(businessRules, normalizedAcceptance);
  };

  return (
    <Modal
      open={open}
      title="补全需求草稿"
      width="max-w-4xl"
      onClose={onClose}
      footer={<>
        <span className="mr-auto text-[11px] text-ink-400">生成内容仅为草稿，确认写入前不会修改需求文档。</span>
        <Btn v="ghost" onClick={onClose}>取消</Btn>
        <Btn v="primary" loading={saving} disabled={!canSave} onClick={submit}>确认写入</Btn>
      </>}
    >
      <div className="space-y-4">
        {draft && (
          <div className="rounded-lg border border-brand-100 bg-brand-50/50 p-3">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-xs font-semibold text-ink-800">关联知识库要点</span>
              <Tag t={draft.knowledgeUsed ? `命中 ${draft.knowledge.length} 条` : "未命中"} c={draft.knowledgeUsed ? "blue" : "amber"} dot={false} />
              <span className="text-[11px] text-ink-500">评估整改建议 {draft.suggestionsUsed} 条</span>
            </div>
            {draft.knowledge.length > 0 ? (
              <div className="mt-2 space-y-2">
                {draft.knowledge.map((hit, index) => (
                  <div key={`${hit.docId}-${hit.chunkIndex}-${index}`} className="rounded-md border border-line bg-white px-3 py-2">
                    <div className="flex flex-wrap items-center gap-2 text-[11px] text-ink-500">
                      <Tag t={hit.kbName} c="blue" dot={false} />
                      <span>{hit.doc || "未命名文档"}</span>
                      <span>片段 {hit.chunkIndex}</span>
                      {typeof hit.score === "number" && <span>相关度 {hit.score}</span>}
                    </div>
                    <p className="mt-1 whitespace-pre-wrap text-[11px] leading-5 text-ink-700">{hit.content}</p>
                  </div>
                ))}
              </div>
            ) : (
              <p className="mt-2 text-[11px] leading-5 text-ink-600">
                未检索到与当前需求业务相关的项目知识库要点，本次仅基于需求原文与评估建议生成，请重点核对内容后修改。
              </p>
            )}
          </div>
        )}

        <section>
          <div className="mb-2 flex items-center justify-between">
            <h3 className="text-sm font-semibold text-ink-900">业务规则（可编辑）</h3>
            <Btn v="ghost" size="sm" onClick={addRule}>+ 添加规则</Btn>
          </div>
          <div className="space-y-2">
            {rules.map((rule, index) => (
              <div key={`rule-${index}`} className="flex items-start gap-2">
                <Textarea
                  className="w-full"
                  rows={2}
                  aria-label={`业务规则 ${index + 1}`}
                  value={rule.text}
                  onChange={(event) => updateRule(index, event.target.value)}
                />
                <Btn v="ghost" size="sm" onClick={() => removeRule(index)}>删除</Btn>
              </div>
            ))}
            {rules.length === 0 && <p className="text-xs text-ink-400">暂无业务规则，可点击“添加规则”手动补充。</p>}
          </div>
        </section>

        <section>
          <div className="mb-2 flex items-center justify-between">
            <h3 className="text-sm font-semibold text-ink-900">验收标准（可编辑）</h3>
            <Btn v="ghost" size="sm" onClick={addAcceptance}>+ 添加验收标准</Btn>
          </div>
          <div className="space-y-3">
            {acceptance.map((item, index) => (
              <div key={`acceptance-${index}`} className="rounded-lg border border-line p-3">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-medium text-ink-600">验收项 {index + 1}</span>
                  <Btn v="ghost" size="sm" onClick={() => removeAcceptance(index)}>删除</Btn>
                </div>
                <div className="mt-2 grid gap-2">
                  <Field label={`Given ${index + 1}`}>
                    <Textarea
                      className="w-full"
                      rows={1}
                      aria-label={`Given ${index + 1}`}
                      value={item.given}
                      onChange={(event) => updateAcceptance(index, { given: event.target.value })}
                    />
                  </Field>
                  <Field label={`When ${index + 1}`}>
                    <Textarea
                      className="w-full"
                      rows={1}
                      aria-label={`When ${index + 1}`}
                      value={item.when}
                      onChange={(event) => updateAcceptance(index, { when: event.target.value })}
                    />
                  </Field>
                  <Field label={`Then ${index + 1}（每行一条可验证结果）`}>
                    <Textarea
                      className="w-full"
                      rows={2}
                      aria-label={`Then ${index + 1}`}
                      value={item.thenText}
                      onChange={(event) => updateAcceptance(index, { thenText: event.target.value })}
                    />
                  </Field>
                </div>
              </div>
            ))}
            {acceptance.length === 0 && <p className="text-xs text-ink-400">暂无验收标准，可点击“添加验收标准”手动补充。</p>}
          </div>
        </section>
      </div>
    </Modal>
  );
}
