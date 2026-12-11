import type { ApiScenario } from "@/api/types";
import { Input, Tag } from "@/components/ui";
import { cx } from "@/lib/cx";

const SOURCE_LABEL: Record<string, string> = {
  functional_case: "功能用例", api_case: "接口用例", manual: "手动", mixed: "混合",
};

/** 场景用例左侧列表。 */
export function ScenarioList({ scenarios, selectedId, onSelect, query, onQuery }: {
  scenarios: ApiScenario[];
  selectedId: string;
  onSelect: (id: string) => void;
  query: string;
  onQuery: (value: string) => void;
}) {
  const keyword = query.trim().toLowerCase();
  const list = keyword
    ? scenarios.filter((item) => item.name.toLowerCase().includes(keyword)
      || (item.description || "").toLowerCase().includes(keyword))
    : scenarios;
  return (
    <div className="flex w-[300px] shrink-0 flex-col border-r border-ink-100 pr-3">
      <Input className="mb-2 h-8 w-full text-[11px]" placeholder="搜索场景名称/描述" value={query}
        onChange={(e) => onQuery(e.target.value)} />
      <div className="flex-1 space-y-1 overflow-y-auto pr-1">
        {list.length === 0 && <div className="py-10 text-center text-[11px] text-ink-400">还没有场景用例</div>}
        {list.map((item) => (
          <button key={item.id} onClick={() => onSelect(item.id)}
            className={cx("w-full rounded-lg border px-3 py-2 text-left transition-colors",
              selectedId === item.id ? "border-brand-200 bg-brand-50" : "border-transparent hover:bg-ink-50")}>
            <div className="flex items-center gap-1.5">
              <span className="min-w-0 flex-1 truncate text-[12px] font-medium text-ink-800">{item.name}</span>
              <Tag t={item.status || "草稿"} dot={false} />
            </div>
            <div className="mt-1 flex items-center gap-2 text-[10px] text-ink-400">
              <span>{item.steps?.length ?? 0} 步</span>
              <span>{SOURCE_LABEL[item.sourceType] ?? item.sourceType}</span>
              {item.updatedAt && <span>{item.updatedAt}</span>}
            </div>
          </button>
        ))}
      </div>
    </div>
  );
}
