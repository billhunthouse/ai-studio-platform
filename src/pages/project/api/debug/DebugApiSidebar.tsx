import { useMemo, useState } from "react";
import { Input, Tag } from "@/components/ui";

export interface DebugApiListItem {
  id: string;
  method: string;
  path: string;
  summary: string;
  service: string;
}

const METHOD_TONE: Record<string, "blue" | "green" | "red" | "amber" | "gray"> = {
  GET: "blue", POST: "green", PUT: "amber", DELETE: "red", PATCH: "amber",
};

/** 调试面板左侧接口列表：ApiFox 风格的接口集合侧栏，直接点击选择接口。 */
export function DebugApiSidebar({ apis, selectedPath, loading, onPick }: {
  apis: DebugApiListItem[];
  selectedPath: string;
  loading: boolean;
  onPick: (api: DebugApiListItem) => void;
}) {
  const [keyword, setKeyword] = useState("");
  const filtered = useMemo(() => {
    const kw = keyword.trim().toLowerCase();
    if (!kw) return apis.slice(0, 80);
    return apis.filter((a) => a.path.toLowerCase().includes(kw)
      || a.summary.toLowerCase().includes(kw)
      || a.method.toLowerCase().includes(kw)).slice(0, 100);
  }, [apis, keyword]);

  return (
    <aside className="sticky top-4 flex h-[calc(100vh-230px)] max-h-[780px] min-h-[520px] w-64 shrink-0 flex-col self-start overflow-hidden rounded-xl border border-line bg-white shadow-card">
      <div className="border-b border-ink-100 px-3 py-3">
        <div className="flex items-center justify-between">
          <span className="text-[12px] font-semibold text-ink-800">接口列表</span>
          <span className="rounded-full bg-ink-100 px-2 py-0.5 text-[10px] text-ink-500">{keyword.trim() ? `${filtered.length}/` : ""}{apis.length}</span>
        </div>
        <Input className="mt-2 h-8 w-full text-[11px]"
          placeholder="搜索路径 / 名称" value={keyword}
          onChange={(e) => setKeyword(e.target.value)} />
      </div>
      <div className="min-h-0 flex-1 space-y-0.5 overflow-y-auto p-2">
        {filtered.length === 0 && (
          <div className="px-2 py-8 text-center text-[11px] text-ink-400">
            {loading ? "加载接口中…" : apis.length === 0 ? "当前项目暂无接口" : "无匹配接口"}
          </div>
        )}
        {filtered.map((api) => (
          <button key={api.id || `${api.method}-${api.path}`} type="button"
            onClick={() => onPick(api)}
            className={`flex w-full items-start gap-2 rounded-md px-2 py-1.5 text-left transition-colors ${selectedPath === api.path ? "bg-brand-50 ring-1 ring-brand-200" : "hover:bg-ink-50"}`}>
            <Tag t={api.method} c={METHOD_TONE[api.method] ?? "gray"} dot={false} />
            <span className="min-w-0 flex-1">
              <span className="block truncate font-mono text-[10px] text-ink-700" title={api.path}>{api.path}</span>
              {api.summary && <span className="mt-0.5 block truncate text-[10px] text-ink-400">{api.summary}</span>}
            </span>
          </button>
        ))}
        {loading && <div className="px-2 py-2 text-[10px] text-ink-400">契约加载中…</div>}
      </div>
    </aside>
  );
}
