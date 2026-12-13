import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { apiTestApi } from "@/api";
import type { ApiEndpoint, TestCase } from "@/api/types";
import { useApp } from "@/store/app";
import { Btn, Empty, Table, Tag } from "@/components/ui";

interface Group {
  api: string;
  method: string;
  path: string;
  summary: string;
  cases: TestCase[];
  p0: number;
  p1: number;
  p2: number;
  passed: number;
  pending: number;
  lastRun?: { verdict: string; at: string };
}

const PRIORITY_TONE: Record<string, "red" | "amber" | "blue"> = { P0: "red", P1: "amber", P2: "blue" };

/** API 用例按接口维度聚合：接口 × 用例数 × P0/P1/P2 分布，展开看用例明细，可一键补齐/运行。 */
export function ApiCaseGroups({
  cases, apiDefs, selected, activeFilter, running,
  onToggleCase, onToggleGroup, onRunApi, onRunCase, onReload,
}: {
  cases: TestCase[];
  apiDefs: ApiEndpoint[];
  selected: Set<string>;
  activeFilter: boolean;
  running: boolean;
  onToggleCase: (id: string) => void;
  onToggleGroup: (ids: string[]) => void;
  onRunApi: (api: string) => void;
  onRunCase: (id: string) => void;
  onReload: () => void;
}) {
  const { toast, projectId } = useApp();
  const navigate = useNavigate();
  const [expanded, setExpanded] = useState<Set<string>>(new Set());
  const [generating, setGenerating] = useState("");

  const groups = useMemo<Group[]>(() => {
    const byApi = new Map<string, TestCase[]>();
    for (const c of cases) {
      if (!(c.caseType === "api" || (c.relatedApi || "").trim())) continue;
      const key = (c.relatedApi || "").trim();
      if (!key) continue;
      byApi.set(key, [...(byApi.get(key) ?? []), c]);
    }

    // 有筛选时只展示命中的接口；无筛选时以接口台账为骨架（含 0 用例的接口）
    if (activeFilter) {
      return [...byApi.entries()]
        .map(([key, list]) => {
          const [method, ...rest] = key.split(" ");
          const path = rest.join(" ");
          const def = apiDefs.find((d) => d.method === method && d.path === path);
          return build(key, method, path, def?.summary ?? "", list);
        })
        .sort((a, b) => a.api.localeCompare(b.api));
    }

    const rows: Group[] = [];
    const seen = new Set<string>();
    for (const d of apiDefs) {
      const key = `${d.method} ${d.path}`;
      if (seen.has(key)) continue;
      seen.add(key);
      rows.push(build(key, d.method, d.path, d.summary, byApi.get(key) ?? []));
    }
    for (const [key, list] of byApi) {
      if (seen.has(key)) continue;
      const [method, ...rest] = key.split(" ");
      rows.push(build(key, method, rest.join(" "), "", list));
    }
    return rows;
  }, [cases, apiDefs, activeFilter]);

  function build(api: string, method: string, path: string, summary: string, list: TestCase[]): Group {
    const sorted = [...list].sort((a, b) => a.priority.localeCompare(b.priority));
    const last = sorted
      .map((c) => c.lastRun)
      .filter(Boolean)
      .sort((a, b) => (b!.at ?? "").localeCompare(a!.at ?? ""))[0];
    return {
      api, method, path, summary, cases: sorted,
      p0: sorted.filter((c) => c.priority === "P0").length,
      p1: sorted.filter((c) => c.priority === "P1").length,
      p2: sorted.filter((c) => c.priority === "P2").length,
      passed: sorted.filter((c) => c.status === "通过").length,
      pending: sorted.filter((c) => c.status === "待评审").length,
      lastRun: last ? { verdict: last.verdict, at: last.at } : undefined,
    };
  }

  const toggle = (api: string) => {
    const next = new Set(expanded);
    if (next.has(api)) next.delete(api); else next.add(api);
    setExpanded(next);
  };

  const fillCases = async (g: Group) => {
    setGenerating(g.api);
    try {
      const r = await apiTestApi.generateCases({ method: g.method, path: g.path, run: true });
      toast(`已为 ${g.api} 生成 ${r.created} 条用例${r.created ? "（草稿/自检见详情）" : "（均已存在）"}`);
      onReload();
    } catch (e) {
      toast(e instanceof Error ? e.message : "生成失败");
    } finally {
      setGenerating("");
    }
  };

  if (groups.length === 0) {
    return <Empty text={activeFilter ? "没有匹配筛选条件的接口或 API 用例" : "没有匹配的接口或 API 用例"} />;
  }

  const rows: React.ReactNode[][] = [];
  const rowMeta: Array<{ group?: Group; caseId?: string }> = [];

  const checkbox = (checked: boolean, disabled: boolean, onChange: () => void, label: string) => (
    <span onClick={(e) => e.stopPropagation()} className="inline-flex">
      <input
        type="checkbox"
        className="accent-brand-600"
        checked={checked}
        disabled={disabled}
        onChange={onChange}
        aria-label={label}
        title={label}
      />
    </span>
  );

  for (const g of groups) {
    const open = expanded.has(g.api);
    const caseIds = g.cases.map((c) => c.id);
    const allPicked = caseIds.length > 0 && caseIds.every((id) => selected.has(id));
    rows.push([
      checkbox(allPicked, caseIds.length === 0, () => onToggleGroup(caseIds), `选择接口 ${g.api} 的全部用例`),
      <div key="api" className="min-w-0">
        <div className="flex items-center gap-2">
          <span className="font-mono text-[10px] text-ink-400">{g.method}</span>
          <span className="truncate font-mono text-[12px] font-medium text-ink-800" title={g.api}>{g.path}</span>
        </div>
        {g.summary && <div className="mt-0.5 truncate text-[10px] text-ink-400">{g.summary}</div>}
      </div>,
      <span key="n" className="tabular-nums text-[12px] font-medium text-ink-800">{g.cases.length}</span>,
      <Tag key="p0" t={String(g.p0)} c="red" dot={false} />,
      <Tag key="p1" t={String(g.p1)} c="amber" dot={false} />,
      <Tag key="p2" t={String(g.p2)} c="blue" dot={false} />,
      <span key="st" className="flex flex-wrap gap-1">
        {g.passed > 0 && <Tag t={`通过 ${g.passed}`} c="green" dot={false} />}
        {g.pending > 0 && <Tag t={`待评审 ${g.pending}`} c="amber" dot={false} />}
        {g.cases.length === 0 && <span className="text-[10px] text-ink-300">未生成用例</span>}
      </span>,
      g.lastRun
        ? <span key="r" className="flex items-center gap-1.5">
            <Tag t={g.lastRun.verdict} c={g.lastRun.verdict === "通过" ? "green" : g.lastRun.verdict === "不符" || g.lastRun.verdict === "失败" ? "red" : "amber"} dot={false} />
            <span className="text-[10px] text-ink-400">{g.lastRun.at?.slice(5, 16)}</span>
          </span>
        : <span key="r" className="text-[10px] text-ink-300">—</span>,
    ]);
    rowMeta.push({ group: g });

    if (open) {
      for (const c of g.cases) {
        // BDD 标签：后端有 feature/story 时优先，缺失按模块/接口回退
        const feature = c.feature?.trim() || c.module || "未分组";
        const story = c.story?.trim() || c.relatedApi || c.requirementId || "未关联故事";
        rows.push([
          checkbox(selected.has(c.id), false, () => onToggleCase(c.id), `选择用例 ${c.id}`),
          <div key="c" className="min-w-0 pl-5">
            <div className="flex items-center gap-2">
              <span className="font-mono text-[10px] text-ink-400">{c.id}</span>
              <span className="truncate text-[12px] text-ink-700" title={c.title}>
                <span className="text-ink-400">Scenario</span> · {c.title}
              </span>
            </div>
            <div className="mt-0.5 truncate text-[10px] text-ink-400" title={`Feature: ${feature} · Story: ${story}`}>
              <span className="text-ink-300">Feature</span> {feature}
              <span className="mx-1 text-ink-300">·</span>
              <span className="text-ink-300">Story</span> {story}
            </div>
          </div>,
          <span key="n" className="text-[10px] text-ink-300">—</span>,
          <span key="p" className="flex gap-1"><Tag t={c.priority} c={PRIORITY_TONE[c.priority] ?? "gray"} dot={false} /></span>,
          <span key="t" className="text-[11px] text-ink-500">{c.type}</span>,
          <span key="v" className="text-[10px] text-ink-400">{c.status}</span>,
          c.lastRun
            ? <Tag key="r" t={c.lastRun.verdict} c={c.lastRun.verdict === "通过" ? "green" : "amber"} dot={false} />
            : <span key="r" className="text-[10px] text-ink-300">未运行</span>,
          <span key="x" className="text-[10px] text-ink-300">—</span>,
        ]);
        rowMeta.push({ caseId: c.id });
      }
    }
  }

  return (
    <Table
      cols={["", "接口 / 用例", "用例数", "P0", "P1", "P2", "状态分布", "最近执行"]}
      rows={rows}
      onRowClick={(i) => {
        const meta = rowMeta[i];
        if (meta?.caseId) navigate(`/project/${projectId}/testcases/${encodeURIComponent(meta.caseId)}`);
        else if (meta?.group) toggle(meta.group.api);
      }}
      actions={(i) => {
        const meta = rowMeta[i];
        if (meta?.caseId) {
          return (
            <>
              <Btn v="secondary" size="sm" onClick={(e) => {
                e.stopPropagation();
                navigate(`/project/${projectId}/testcases/${encodeURIComponent(meta.caseId!)}`);
              }}>详情</Btn>
              <Btn v="ghost" size="sm" disabled={running} onClick={(e) => {
                e.stopPropagation();
                onRunCase(meta.caseId!);
              }}>运行</Btn>
            </>
          );
        }
        const g = meta?.group;
        if (!g) return null;
        return (
          <>
            <Btn v="secondary" size="sm" onClick={(e) => { e.stopPropagation(); toggle(g.api); }}>
              {expanded.has(g.api) ? "收起" : "展开"}
            </Btn>
            <Btn v="secondary" size="sm" loading={generating === g.api}
              title="按接口契约生成/补齐校验点用例并即时自检"
              onClick={(e) => { e.stopPropagation(); void fillCases(g); }}>
              补齐用例
            </Btn>
            <Btn v="ghost" size="sm" disabled={running || g.cases.length === 0}
              title="按接口筛选运行该接口全部用例"
              onClick={(e) => { e.stopPropagation(); onRunApi(g.api); }}>
              运行接口
            </Btn>
          </>
        );
      }}
    />
  );
}
