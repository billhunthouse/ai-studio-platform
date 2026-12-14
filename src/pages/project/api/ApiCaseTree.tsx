import { useEffect, useMemo, useRef, useState } from "react";
import type { TestCase } from "@/api/types";
import { Btn, Tag } from "@/components/ui";
import { cx } from "@/lib/cx";
import { normalizedEndpointKey, splitEndpoint } from "./endpoint";

const TYPES = ["全部类型", "正向", "反向", "边界", "安全"];

type EndpointMap = Map<string, TestCase[]>;
interface DomainNode {
  path: string;
  label: string;
  endpoints: EndpointMap;
  children: Map<string, { path: string; label: string; endpoints: EndpointMap }>;
}

/** 接口用例左侧接口树：与接口管理一致，按 业务域 → 模块 → 接口 展示。 */
export function ApiCaseTree({ cases, catalogByEndpoint, catalogOrder, query, type, onQuery, onType, selectedEndpoint, onSelectEndpoint }: {
  cases: TestCase[];
  catalogByEndpoint: Map<string, string>;
  catalogOrder: Map<string, number>;
  query: string;
  type: string;
  onQuery: (value: string) => void;
  onType: (value: string) => void;
  selectedEndpoint: string;
  onSelectEndpoint: (endpoint: string) => void;
}) {
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());
  const listRef = useRef<HTMLDivElement | null>(null);
  useEffect(() => {
    if (query.trim()) setCollapsed(new Set());
  }, [query]);

  // 从“去接口用例页查看”等入口带 endpoint 参数进入时：
  // 自动展开目标接口所在的业务域/模块，并把左侧目录滚动到该接口。
  useEffect(() => {
    if (!selectedEndpoint) return;
    const catalog = catalogByEndpoint.get(selectedEndpoint)
      ?? catalogByEndpoint.get(normalizedEndpointKey(selectedEndpoint))
      ?? "";
    const segments = catalog.split("/").map((part) => part.trim()).filter(Boolean);
    const keys: string[] = [];
    if (segments[0]) keys.push(`d:${segments[0]}`);
    if (segments.length > 1) keys.push(`m:${segments[0]}/${segments.slice(1).join("/")}`);
    if (keys.length) {
      setCollapsed((current) => {
        if (!keys.some((key) => current.has(key))) return current;
        const next = new Set(current);
        for (const key of keys) next.delete(key);
        return next;
      });
    }
    const timer = window.setTimeout(() => {
      const items = Array.from(listRef.current?.querySelectorAll<HTMLElement>("[data-endpoint]") ?? []);
      const target = items.find((item) => item.getAttribute("data-endpoint") === selectedEndpoint);
      target?.scrollIntoView({ block: "center", behavior: "smooth" });
    }, 60);
    return () => window.clearTimeout(timer);
  }, [selectedEndpoint, catalogByEndpoint, cases]);

  const domains = useMemo<DomainNode[]>(() => {
    const keyword = query.trim().toLowerCase();
    const filtered = cases.filter((item) => {
      if (type !== "全部类型" && item.type !== type) return false;
      if (!keyword) return true;
      const endpoint = item.relatedApi || "未关联接口";
      const catalog = catalogByEndpoint.get(endpoint)
        ?? catalogByEndpoint.get(normalizedEndpointKey(endpoint))
        ?? item.module
        ?? "未分组";
      return [item.title, item.relatedApi ?? "", item.module, catalog]
        .some((text) => text.toLowerCase().includes(keyword));
    });

    const map = new Map<string, DomainNode>();
    for (const item of filtered) {
      const endpoint = item.relatedApi || "未关联接口";
      const catalog = catalogByEndpoint.get(endpoint)
        ?? catalogByEndpoint.get(normalizedEndpointKey(endpoint))
        ?? item.module
        ?? "未分组";
      const segments = catalog.split("/").map((part) => part.trim()).filter(Boolean);
      const domainPath = segments[0] || "未分组";
      const modulePath = segments.slice(1).join("/");
      const domain = map.get(domainPath) ?? {
        path: domainPath, label: domainPath, endpoints: new Map(), children: new Map(),
      };
      if (modulePath) {
        const childPath = `${domainPath}/${modulePath}`;
        const child = domain.children.get(modulePath) ?? {
          path: childPath, label: modulePath, endpoints: new Map(),
        };
        if (!child.endpoints.has(endpoint)) child.endpoints.set(endpoint, []);
        child.endpoints.get(endpoint)!.push(item);
        domain.children.set(modulePath, child);
      } else {
        if (!domain.endpoints.has(endpoint)) domain.endpoints.set(endpoint, []);
        domain.endpoints.get(endpoint)!.push(item);
      }
      map.set(domainPath, domain);
    }

    const orderOf = (path: string, fallback: number) => catalogOrder.get(path) ?? fallback;
    return [...map.values()]
      .map((domain) => ({
        ...domain,
        children: new Map([...domain.children.entries()].sort((a, b) =>
          orderOf(a[1].path, 999) - orderOf(b[1].path, 999) || a[1].label.localeCompare(b[1].label))),
      }))
      .sort((a, b) => {
        const aOrder = orderOf(a.path, Math.min(999, ...[...a.children.values()].map((child) => orderOf(child.path, 999))));
        const bOrder = orderOf(b.path, Math.min(999, ...[...b.children.values()].map((child) => orderOf(child.path, 999))));
        return aOrder - bOrder || a.label.localeCompare(b.label);
      });
  }, [cases, catalogByEndpoint, catalogOrder, query, type]);

  const toggle = (key: string) => {
    setCollapsed((current) => {
      const next = new Set(current);
      if (next.has(key)) next.delete(key); else next.add(key);
      return next;
    });
  };
  const expandAll = () => setCollapsed(new Set());
  const collapseAll = () => setCollapsed(new Set(domains.flatMap((domain) => [
    `d:${domain.path}`, ...[...domain.children.values()].map((child) => `m:${child.path}`),
  ])));
  const renderEndpoints = (endpoints: EndpointMap, depth: 1 | 2) => Array.from(endpoints.entries()).map(([endpoint, list]) => {
    const { method, path } = splitEndpoint(endpoint);
    return (
      <button key={endpoint} data-endpoint={endpoint} onClick={() => onSelectEndpoint(endpoint)} title={endpoint}
        className={cx("flex w-full items-center gap-1.5 rounded px-1.5 py-1.5 text-left text-[11px]",
          depth === 2 && "pl-6",
          selectedEndpoint === endpoint ? "bg-brand-50 text-brand-700" : "text-ink-600 hover:bg-ink-50")}>
        {method ? (
          <Tag t={method} c={method === "GET" ? "blue" : method === "DELETE" ? "red" : "green"} dot={false} />
        ) : <span className="text-[10px] text-ink-300">—</span>}
        <code className="min-w-0 flex-1 truncate font-mono text-[10px]" title={path}>{path}</code>
        <span className="tabular-nums text-[10px] text-ink-400">{list.length}</span>
      </button>
    );
  });

  return (
    <div className="flex w-[340px] shrink-0 flex-col border-r border-ink-100 pr-3">
      <div className="space-y-2 pb-2">
        <input
          className="h-8 w-full rounded-lg border border-line bg-white px-2.5 text-[11px] outline-none focus:border-brand-400"
          placeholder="搜索接口/目录/用例" value={query} onChange={(e) => onQuery(e.target.value)}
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
        </div>
      </div>
      <div ref={listRef} className="flex-1 overflow-y-auto pr-1">
        {domains.length === 0 && <div className="py-10 text-center text-[11px] text-ink-400">没有匹配的接口</div>}
        {domains.map((domain) => {
          const domainKey = `d:${domain.path}`;
          const domainCollapsed = collapsed.has(domainKey);
          return (
            <div key={domain.path} className="mb-1">
              <button onClick={() => toggle(domainKey)}
                className="flex w-full items-center gap-1.5 rounded px-1.5 py-1 text-left text-[11px] font-medium text-ink-700 hover:bg-ink-50">
                <span className="w-3 text-ink-400">{domainCollapsed ? "▸" : "▾"}</span>
                <span className="truncate">{domain.label}</span>
              </button>
              {!domainCollapsed && (
                <>
                  {renderEndpoints(domain.endpoints, 1)}
                  {[...domain.children.values()].map((child) => {
                    const childKey = `m:${child.path}`;
                    const childCollapsed = collapsed.has(childKey);
                    return (
                      <div key={child.path}>
                        <button onClick={() => toggle(childKey)}
                          className="flex w-full items-center gap-1.5 rounded py-1 pl-4 pr-1.5 text-left text-[11px] font-medium text-ink-600 hover:bg-ink-50">
                          <span className="w-3 text-ink-400">{childCollapsed ? "▸" : "▾"}</span>
                          <span className="truncate">{child.label}</span>
                        </button>
                        {!childCollapsed && renderEndpoints(child.endpoints, 2)}
                      </div>
                    );
                  })}
                </>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
