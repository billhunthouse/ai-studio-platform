import { useEffect, useMemo, useState } from "react";
import { apiTestApi } from "@/api";
import type { ApiScenario, ApiSuite, TestCase } from "@/api/types";
import { useApp } from "@/store/app";
import { Btn, Input, Modal, Tag } from "@/components/ui";

type Kind = "all" | "api" | "scenario";

const SOURCE_LABEL: Record<string, string> = {
  functional_case: "功能用例", api_case: "接口用例", manual: "手动", mixed: "混合", smart: "智能编排",
};

interface Row {
  id: string;
  title: string;
  kind: "api" | "scenario";
  meta: string;
  tag: string;
}

/** 编辑套件用例集合：API 用例 + 场景用例。 */
export function SuiteCasesModal({ suite, cases, scenarios, open, onClose, onSaved }: {
  suite: ApiSuite | null;
  cases: TestCase[];
  scenarios: ApiScenario[];
  open: boolean;
  onClose: () => void;
  onSaved: () => void;
}) {
  const { toast } = useApp();
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [query, setQuery] = useState("");
  const [kind, setKind] = useState<Kind>("all");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!open) return;
    setSelected(new Set(suite?.caseIds ?? []));
    setQuery("");
    setKind("all");
  }, [open, suite]);

  const rows = useMemo<Row[]>(() => [
    ...cases.map((item) => ({
      id: item.id, title: item.title, kind: "api" as const,
      meta: item.relatedApi || "—", tag: item.priority || "P2",
    })),
    ...scenarios.map((item) => ({
      id: item.id, title: item.name, kind: "scenario" as const,
      meta: `${item.steps?.length ?? 0} 步 · ${(item.steps ?? []).map((step) => step.endpoint.split(" ")[0]).filter(Boolean).join("/") || "未配置"}`,
      tag: SOURCE_LABEL[item.sourceType] ?? item.sourceType,
    })),
  ], [cases, scenarios]);

  const list = useMemo(() => {
    const keyword = query.trim().toLowerCase();
    return rows.filter((item) => (kind === "all" || item.kind === kind)
      && (!keyword || item.title.toLowerCase().includes(keyword) || item.meta.toLowerCase().includes(keyword)));
  }, [rows, kind, query]);

  const toggle = (id: string) => {
    const next = new Set(selected);
    if (next.has(id)) next.delete(id); else next.add(id);
    setSelected(next);
  };
  const allPicked = list.length > 0 && list.every((item) => selected.has(item.id));

  const save = async () => {
    if (!suite) return;
    setBusy(true);
    try {
      await apiTestApi.updateSuite(suite.id, { caseIds: Array.from(selected) });
      toast(`已保存 ${selected.size} 条用例（含场景）`);
      onSaved();
      onClose();
    } catch (e) {
      toast(e instanceof Error ? e.message : "保存失败");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal open={open} title={`编辑用例 · ${suite?.name ?? ""}`} onClose={onClose} width="max-w-3xl"
      footer={<>
        <Btn v="ghost" onClick={onClose}>取消</Btn>
        <Btn loading={busy} onClick={() => void save()}>保存（{selected.size} 条）</Btn>
      </>}>
      <div className="space-y-2">
        <div className="flex flex-wrap items-center gap-2">
          <Input className="h-8 w-56 text-[11px]" placeholder="搜索用例/场景/接口" value={query}
            onChange={(e) => setQuery(e.target.value)} />
          {([
            { key: "all", label: `全部 ${rows.length}` },
            { key: "api", label: `API 用例 ${cases.length}` },
            { key: "scenario", label: `场景用例 ${scenarios.length}` },
          ] as Array<{ key: Kind; label: string }>).map((item) => (
            <button key={item.key} type="button" onClick={() => setKind(item.key)}
              className={kind === item.key
                ? "rounded-md border border-brand-300 bg-brand-50 px-2 py-1 text-[10px] text-brand-700"
                : "rounded-md border border-line bg-white px-2 py-1 text-[10px] text-ink-600"}>
              {item.label}
            </button>
          ))}
          <Btn v="ghost" size="sm"
            onClick={() => {
              const next = new Set(selected);
              if (allPicked) list.forEach((item) => next.delete(item.id));
              else list.forEach((item) => next.add(item.id));
              setSelected(next);
            }}>
            {allPicked ? "取消当前全选" : "全选当前"}
          </Btn>
          <span className="text-[10px] text-ink-400">已选 {selected.size} / {rows.length}</span>
        </div>
        <div className="max-h-[55vh] space-y-1 overflow-auto">
          {list.map((item) => (
            <label key={item.id} className="flex cursor-pointer items-center gap-2 rounded-lg border border-ink-100 px-3 py-2 hover:bg-ink-50">
              <input type="checkbox" checked={selected.has(item.id)} onChange={() => toggle(item.id)} />
              <Tag t={item.kind === "scenario" ? "场景" : "API"} c={item.kind === "scenario" ? "blue" : "gray"} dot={false} />
              <span className="min-w-0 flex-1 truncate text-[11px] text-ink-700">{item.title}</span>
              <Tag t={item.tag} dot={false} />
              <code className="max-w-56 truncate font-mono text-[10px] text-ink-400">{item.meta}</code>
            </label>
          ))}
          {list.length === 0 && <div className="py-8 text-center text-[11px] text-ink-400">没有匹配的用例或场景</div>}
        </div>
        <div className="text-[10px] text-ink-400">
          场景用例按完整业务流程执行（含清理步骤）；未选择任何用例时，套件执行项目内全部 API 用例（兼容旧套件行为）。
        </div>
      </div>
    </Modal>
  );
}
