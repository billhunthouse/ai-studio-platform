import { useMemo, useState } from "react";
import type { TestCase } from "@/api/types";
import { Btn, Tag } from "@/components/ui";
import { cx } from "@/lib/cx";
import { splitEndpoint } from "./endpoint";

const TYPES = ["全部类型", "正向", "反向", "边界", "安全"];

/** 接口用例左侧接口树：模块 → 接口（接口与用例一对多，用例在右侧展示）。 */
export function ApiCaseTree({ cases, query, type, onQuery, onType, selectedEndpoint, onSelectEndpoint }: {
  cases: TestCase[];
  query: string;
  type: string;
  onQuery: (value: string) => void;
  onType: (value: string) => void;
  selectedEndpoint: string;
  onSelectEndpoint: (endpoint: string) => void;
}) {
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());

  const groups = useMemo(() => {
    const keyword = query.trim().toLowerCase();
    const filtered = cases.filter((item) => {
      if (type !== "全部类型" && item.type !== type) return false;
      if (!keyword) return true;
      return [item.title, item.relatedApi ?? "", item.module].some((text) => text.toLowerCase().includes(keyword));
    });
    const modules = new Map<string, Map<string, TestCase[]>>();
    for (const item of filtered) {
      const module = item.module || "未分组";
      const endpoint = item.relatedApi || "未关联接口";
      if (!modules.has(module)) modules.set(module, new Map());
      const endpoints = modules.get(module)!;
      if (!endpoints.has(endpoint)) endpoints.set(endpoint, []);
      endpoints.get(endpoint)!.push(item);
    }
    return Array.from(modules.entries()).sort((a, b) => a[0].localeCompare(b[0]));
  }, [cases, query, type]);

  const endpointTotal = groups.reduce((sum, [, endpoints]) => sum + endpoints.size, 0);

  const toggle = (key: string) => {
    const next = new Set(collapsed);
    if (next.has(key)) next.delete(key); else next.add(key);
    setCollapsed(next);
  };
  const expandAll = () => setCollapsed(new Set());
  const collapseAll = () => setCollapsed(new Set(groups.map(([module]) => `m:${module}`)));

  return (
    <div className="flex w-[340px] shrink-0 flex-col border-r border-ink-100 pr-3">
      <div className="space-y-2 pb-2">
        <input
          className="h-8 w-full rounded-lg border border-line bg-white px-2.5 text-[11px] outline-none focus:border-brand-400"
          placeholder="搜索接口/模块/用例" value={query} onChange={(e) => onQuery(e.target.value)}
        />
        <select
          className="h-8 w-full rounded-lg border border-line bg-white px-2 text-[11px] text-ink-700 outline-none focus:border-brand-400"
          value={type} onChange={(e) => onType(e.target.value)}
        >
          {TYPES.map((item) => <option key={item} value={item}>{item}</option>)}
        </select>
        <div className="flex items-center gap-1">
          <Btn v="ghost" size="sm" onClick={expandAll}>展开全部</Btn>
          <Btn v="ghost" size="sm" onClick={collapseAll}>折叠全部</Btn>
          <span className="ml-auto text-[10px] text-ink-400">{endpointTotal} 个接口</span>
        </div>
      </div>
      <div className="flex-1 overflow-y-auto pr-1">
        {groups.length === 0 && <div className="py-10 text-center text-[11px] text-ink-400">没有匹配的接口</div>}
        {groups.map(([module, endpoints]) => {
          const moduleKey = `m:${module}`;
          const moduleCollapsed = collapsed.has(moduleKey);
          const caseCount = Array.from(endpoints.values()).reduce((n, list) => n + list.length, 0);
          return (
            <div key={module} className="mb-1">
              <button onClick={() => toggle(moduleKey)}
                className="flex w-full items-center gap-1.5 rounded px-1.5 py-1 text-left text-[11px] font-medium text-ink-700 hover:bg-ink-50">
                <span className="w-3 text-ink-400">{moduleCollapsed ? "▸" : "▾"}</span>
                <span className="truncate">{module}</span>
                <span className="ml-auto tabular-nums text-[10px] text-ink-400">{endpoints.size} 接口 / {caseCount} 用例</span>
              </button>
              {!moduleCollapsed && Array.from(endpoints.entries()).map(([endpoint, list]) => {
                const { method, path } = splitEndpoint(endpoint);
                return (
                  <button key={endpoint} onClick={() => onSelectEndpoint(endpoint)}
                    title={endpoint}
                    className={cx("flex w-full items-center gap-1.5 rounded px-1.5 py-1.5 text-left text-[11px]",
                      selectedEndpoint === endpoint ? "bg-brand-50 text-brand-700" : "text-ink-600 hover:bg-ink-50")}>
                    {method ? (
                      <Tag t={method} c={method === "GET" ? "blue" : method === "DELETE" ? "red" : "green"} dot={false} />
                    ) : <span className="text-[10px] text-ink-300">—</span>}
                    <code className="min-w-0 flex-1 truncate font-mono text-[10px]" title={path}>{path}</code>
                    <span className="tabular-nums text-[10px] text-ink-400">{list.length}</span>
                  </button>
                );
              })}
            </div>
          );
        })}
      </div>
    </div>
  );
}
