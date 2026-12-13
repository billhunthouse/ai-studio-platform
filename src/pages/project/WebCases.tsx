import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { apiTestApi, testcasesApi, webuiApi } from "@/api";
import type { UiCaseIndexItem } from "@/api/webui";
import type { TestCase } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { Btn, Card, Empty, Input, Stat, Table, Tag } from "@/components/ui";
import { OneLinerModal } from "./one-liner/OneLinerModal";

interface Group {
  pageId: string;
  pageName: string;
  pagePath: string;
  cases: TestCase[];
  p0: number;
  p1: number;
  p2: number;
  runnable: number;
  passed: number;
  lastRun?: { verdict: string; at: string };
}

/** Web 自动化用例：按页面聚合（P0–P2 分布），展开明细，支持单条真实执行 */
export function WebCases() {
  const { toast, projectId } = useApp();
  const navigate = useNavigate();
  const [query, setQuery] = useState("");
  const [expanded, setExpanded] = useState<Set<string>>(new Set());
  const [running, setRunning] = useState("");
  const [oneLinerOpen, setOneLinerOpen] = useState(false);

  const { data: cases } = useAsync(() => testcasesApi.list().catch(() => []), [], [] as TestCase[]);
  const { data: index, reload: reloadIndex } = useAsync(
    () => webuiApi.caseIndex().catch(() => null), [], null as { cases: UiCaseIndexItem[] } | null);
  // 平台探测：纯 App 项目里的 functional 用例是 App 功能用例，不是 Web 用例
  const { data: execInfo } = useAsync(
    () => apiTestApi.executors().catch(() => null), [projectId], null as { platforms: string[] } | null);
  const appOnly = !!execInfo?.platforms?.length
    && !execInfo.platforms.some((p) => p === "web" || p === "h5");

  const byId = useMemo(() => {
    const m = new Map<string, UiCaseIndexItem>();
    (index?.cases ?? []).forEach((c) => m.set(c.caseId, c));
    return m;
  }, [index]);

  const groups = useMemo<Group[]>(() => {
    const map = new Map<string, Group>();
    for (const c of cases) {
      // Web/功能用例：functional 且（有页面绑定或可编译为 UI）
      const kind = c.caseType ?? (c.relatedApi ? "api" : "functional");
      if (kind !== "functional") continue;
      const idx = byId.get(c.id);
      const b = idx?.binding;
      // 聚合维度：绑定页面 → 退化为 Page Object 流程名 → 模块名
      const pageName = b?.pageName || idx?.pageObject || c.module || (idx ? "未归类" : "未编译");
      const pageId = b?.pageId || "";
      const key = b?.pageId || pageName;
      const g: Group = map.get(key) ?? {
        pageId, pageName, pagePath: b?.pagePath || "",
        cases: [], p0: 0, p1: 0, p2: 0, runnable: 0, passed: 0,
      };
      g.cases.push(c);
      if (c.priority === "P0") g.p0 += 1;
      else if (c.priority === "P1") g.p1 += 1;
      else g.p2 += 1;
      if (idx?.uiRunnable) g.runnable += 1;
      if (c.lastRun?.verdict === "通过") g.passed += 1;
      const at = c.lastRun?.at ?? "";
      if (c.lastRun && (!g.lastRun || at > g.lastRun.at)) {
        g.lastRun = { verdict: c.lastRun.verdict, at };
      }
      map.set(key, g);
    }
    if (appOnly) return [];
    const out = [...map.values()];
    for (const g of out) g.cases.sort((a, b) => (a.priority ?? "").localeCompare(b.priority ?? ""));
    out.sort((a, b) => b.cases.length - a.cases.length);
    return out.filter((g) => {
      if (!query) return true;
      const q = query.toLowerCase();
      return g.pageName.toLowerCase().includes(q) || g.pagePath.toLowerCase().includes(q)
        || g.cases.some((c) => c.title.toLowerCase().includes(q) || c.id.toLowerCase().includes(q));
    });
  }, [cases, byId, query, appOnly]);

  const toggle = (k: string) => {
    const next = new Set(expanded);
    if (next.has(k)) next.delete(k); else next.add(k);
    setExpanded(next);
  };

  const runOne = async (c: TestCase) => {
    const idx = byId.get(c.id);
    if (!idx?.uiRunnable) { toast("该用例没有可执行的 UI 步骤，请先在用例详情补充步骤"); return; }
    setRunning(c.id);
    try {
      const r = await webuiApi.runOne({ caseId: c.id, delayMs: 300, force: idx.writeFlow });
      toast(`${c.id}：${r.verdict} · 步骤 ${r.steps.filter((s) => s.status === "passed").length}/${r.steps.length} · 断言 ${r.assertionsPassed}/${r.assertions}`);
      reloadIndex();
    } catch (e) {
      toast(e instanceof Error ? e.message : "执行失败");
    } finally {
      setRunning("");
    }
  };

  const total = groups.reduce((s, g) => s + g.cases.length, 0);
  const rows: React.ReactNode[][] = [];
  const meta: Array<{ group?: Group; case?: TestCase }> = [];

  for (const g of groups) {
    const key = g.pageId || "__unbound__";
    const open = expanded.has(key);
    rows.push([
      <div key="p" className="min-w-0">
        <div className="truncate text-[12px] font-medium text-ink-800" title={g.pageName}>{g.pageName}</div>
        {g.pagePath && <div className="font-mono text-[10px] text-ink-400">{g.pagePath}</div>}
      </div>,
      <span key="n" className="tabular-nums text-[12px] font-medium text-ink-800">{g.cases.length}</span>,
      <Tag key="p0" t={String(g.p0)} c="red" dot={false} />,
      <Tag key="p1" t={String(g.p1)} c="amber" dot={false} />,
      <Tag key="p2" t={String(g.p2)} c="blue" dot={false} />,
      <span key="r" className="text-[11px] text-ink-500">{g.runnable}/{g.cases.length} 可执行</span>,
      g.lastRun
        ? <span key="l" className="flex items-center gap-1.5">
            <Tag t={g.lastRun.verdict} c={g.lastRun.verdict === "通过" ? "green" : "amber"} dot={false} />
            <span className="text-[10px] text-ink-400">{g.lastRun.at?.slice(5, 16)}</span>
          </span>
        : <span key="l" className="text-[10px] text-ink-300">—</span>,
    ]);
    meta.push({ group: g });
    if (open) {
      for (const c of g.cases) {
        const idx = byId.get(c.id);
        rows.push([
          <div key="c" className="min-w-0 pl-6">
            <div className="flex items-center gap-2">
              <span className="font-mono text-[10px] text-ink-400">{c.id}</span>
              <span className="truncate text-[12px] text-ink-700" title={c.title}>{c.title}</span>
              {idx?.writeFlow && <Tag t="写操作" c="red" dot={false} />}
            </div>
          </div>,
          <span key="n" className="text-[10px] text-ink-300">—</span>,
          <Tag key="pp" t={c.priority} c={c.priority === "P0" ? "red" : c.priority === "P1" ? "amber" : "blue"} dot={false} />,
          <span key="s" className="text-[10px] text-ink-500">{c.status}</span>,
          <span key="st" className="text-[10px] text-ink-400">{idx ? `${idx.executable}/${idx.totalSteps} 步` : "—"}</span>,
          c.lastRun
            ? <Tag key="rl" t={c.lastRun.verdict} c={c.lastRun.verdict === "通过" ? "green" : "amber"} dot={false} />
            : <span key="rl" className="text-[10px] text-ink-300">未运行</span>,
          <span key="a" className="text-[10px] text-ink-400">{idx?.assertions ?? 0} 断言</span>,
        ]);
        meta.push({ case: c });
      }
    }
  }

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="Web 用例" value={total} />
        <Stat label="覆盖页面/流程" value={groups.length} />
        <Stat label="可执行" value={groups.reduce((s, g) => s + g.runnable, 0)} />
        <Stat label="P0 用例" value={groups.reduce((s, g) => s + g.p0, 0)} />
      </div>

      <Card title="Web 用例（按页面聚合）"
        extra={<div className="flex items-center gap-2">
          <span className="text-[10px] text-ink-400">点行展开用例 · 行内可真实执行</span>
          <Input className="h-7 w-48 text-[11px]" placeholder="搜索页面/用例" value={query}
            onChange={(e) => setQuery(e.target.value)} />
          <Btn v="primary" size="sm" onClick={() => setOneLinerOpen(true)}>一句话生成</Btn>
        </div>}>
        {groups.length === 0 ? (
          appOnly ? (
            <Empty text="当前项目未探测到 Web/H5 平台，功能用例属于 App 端；请到「App 自动化 → 自动化用例」查看与生成草稿" />
          ) : (
            <Empty
              title="暂无 Web 用例"
              description="这里是 Web 自动化用例库，按页面聚合管理。第一步：用「录制回放」在真实浏览器里录一遍操作自动生成脚本，或到「需求管理 → 从代码挖掘」同步生成草稿。"
              actionText="去录制回放"
              onAction={() => navigate(`/project/${projectId}/webui/recorder`)}
              linkText="一句话生成"
              onLink={() => setOneLinerOpen(true)}
            />
          )
        ) : (
          <Table
            cols={["页面 / 流程", "用例数", "P0", "P1", "P2", "可执行", "最近执行"]}
            rows={rows}
            onRowClick={(i) => {
              const m = meta[i];
              if (m?.case) navigate(`/project/${projectId}/testcases/${encodeURIComponent(m.case.id)}`);
              else if (m?.group) toggle(m.group.pageId || m.group.pageName);
            }}
            actions={(i) => {
              const m = meta[i];
              if (m?.case) {
                return (
                  <>
                    <Btn v="secondary" size="sm" loading={running === m.case.id}
                      onClick={(e) => { e.stopPropagation(); void runOne(m.case!); }}>执行</Btn>
                    <Btn v="secondary" size="sm" onClick={(e) => {
                      e.stopPropagation();
                      navigate(`/project/${projectId}/testcases/${encodeURIComponent(m.case!.id)}`);
                    }}>详情</Btn>
                  </>
                );
              }
              const g = m?.group;
              if (!g) return null;
              return <Btn v="secondary" size="sm" onClick={(e) => { e.stopPropagation(); toggle(g.pageId || g.pageName); }}>
                {expanded.has(g.pageId || g.pageName) ? "收起" : "展开"}
              </Btn>;
            }}
          />
        )}
      </Card>

      {oneLinerOpen && <OneLinerModal defaultTarget="webui" onClose={() => setOneLinerOpen(false)}
        onPublished={() => reloadIndex()} />}
    </div>
  );
}
