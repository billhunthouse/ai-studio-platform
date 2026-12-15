import { useMemo } from "react";
import { useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { prdApi, requirementsApi, traceApi } from "@/api";
import type { Requirement } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { Btn, Card, Input, Select, Table, Tag } from "@/components/ui";
import { requirementEntryState, requirementFilterParams } from "./requirement/navigation";

const STATUS_OPTIONS = ["全部状态", "待解析", "解析中", "已解析", "待评审", "已完成", "已驳回"];
const PRIORITY_OPTIONS = ["全部优先级", "P0", "P1", "P2"];

type Coverage = {
  requirementCoverage: number;
  verifiedCoverage: number;
  detail: { withCase: number; verified: number; caseTotal: number; caseNotRun: number };
};

function priorityTone(priority: string) {
  return priority === "P0" ? "red" : priority === "P1" ? "amber" : "blue";
}

function countTone(value: number) {
  return value > 0 ? "green" : "gray";
}

export function RequirementWorkbench() {
  const { projectId } = useApp();
  const navigate = useNavigate();
  const location = useLocation();
  const [params, setParams] = useSearchParams();
  const query = params.get("q") || "";
  const status = params.get("status") || "全部状态";
  const priority = params.get("priority") || "全部优先级";
  const owner = params.get("owner") || "全部负责人";
  const filter = (values: Record<string, string>) => setParams(current => requirementFilterParams(current, values), { replace: true });
  const { data: requirements, loading } = useAsync(() => requirementsApi.list(), [projectId], [] as Requirement[]);
  const { data: overview } = useAsync(() => traceApi.overview().catch(() => null), [projectId], null);
  const { data: matrix } = useAsync(() => traceApi.matrix().catch(() => ({ columns: [], rows: [] })), [projectId], { columns: [], rows: [] });
  const { data: coverage } = useAsync(() => prdApi.coverage().catch(() => null), [projectId], null as Coverage | null);

  const roots = useMemo(() => (requirements ?? []).filter((item) => !item.parentId), [requirements]);
  const matrixMap = useMemo(() => new Map((matrix.rows ?? []).map((row) => [row.id, row])), [matrix]);
  const ownerOptions = useMemo(
    () => ["全部负责人", ...Array.from(new Set(roots.map((item) => item.owner).filter(Boolean))).sort()],
    [roots],
  );
  const filtered = useMemo(() => roots.filter((item) => {
    const normalized = query.trim().toLowerCase();
    const textMatch = !normalized || item.id.toLowerCase().includes(normalized) || item.title.toLowerCase().includes(normalized);
    return textMatch
      && (status === "全部状态" || item.status === status)
      && (priority === "全部优先级" || item.priority === priority)
      && (owner === "全部负责人" || item.owner === owner);
  }), [roots, query, status, priority, owner]);
  const activeFilterCount = [status !== "全部状态", priority !== "全部优先级", owner !== "全部负责人"].filter(Boolean).length;

  const coverageRate = coverage ? Math.round(coverage.requirementCoverage * 100) : overview ? Math.round(overview.coverageRate * 100) : 0;
  const linkedRate = overview ? Math.round(overview.linkedRate * 100) : 0;
  const gapCount = overview?.gaps?.length ?? 0;

  return (
    <div className="space-y-5">
      <header className="flex flex-wrap items-end justify-between gap-4 border-b border-line pb-4">
        <div>
          <div className="text-[11px] font-medium text-ink-500">需求管理 / 工作台</div>
          <h1 className="mt-1 text-[24px] font-semibold tracking-[-0.025em] text-ink-950">需求工作台</h1>
          <p className="mt-1 text-[13px] text-ink-500">从需求出发，查看测试覆盖与实现关联。</p>
        </div>
        <div className="flex gap-2">
          <Btn v="secondary" size="sm" onClick={() => navigate(`/project/${projectId}/trace`)}>需求追踪</Btn>
          <Btn size="sm" onClick={() => navigate(`/project/${projectId}/requirements`)}>管理需求</Btn>
        </div>
      </header>

      <section className="border-y border-line bg-white px-4 py-3 sm:px-5">
        <div className="flex flex-wrap items-baseline justify-between gap-3">
          <div className="text-[12px] font-medium text-ink-700">工作概览</div>
          <div className="text-[11px] text-ink-500">{roots.length} 条主需求 · {requirements?.length ?? 0} 条记录含子需求</div>
        </div>
        <div className="mt-3 grid grid-cols-2 gap-x-5 gap-y-3 text-[12px] sm:grid-cols-4 sm:divide-x sm:divide-line">
          {[
            ["测试覆盖", `${coverageRate}%`, coverage ? `${coverage.detail.caseNotRun}/${coverage.detail.caseTotal} 待执行` : "暂无覆盖数据"],
            ["技术关联", `${linkedRate}%`, "已关联至少一层资产"],
            ["待确认关系", overview?.pendingRelationCount ?? "—", "需要人工确认"],
            ["待处理缺口", gapCount || "—", gapCount ? "页面、接口或代码" : "暂无缺口"],
          ].map(([label, value, hint]) => (
            <div key={String(label)} className="min-w-0 sm:px-4 first:sm:pl-0 last:sm:pr-0">
              <div className="text-[11px] text-ink-500">{label}</div>
              <div className="mt-1 tabular-nums font-semibold text-ink-900">{value}</div>
              <div className="mt-0.5 truncate text-[11px] text-ink-500">{hint}</div>
            </div>
          ))}
        </div>
      </section>

      <Card title="需求清单" extra={<span className="text-[11px] text-ink-500">{filtered.length} / {roots.length} 条</span>}>
        <div className="mb-4 border-b border-line pb-4">
          <div className="flex flex-wrap items-center gap-2">
            <Input aria-label="搜索需求" className="w-full sm:w-72" placeholder="搜索编号或需求名称" value={query} onChange={(event) => filter({ q: event.target.value })} />
            <Select aria-label="筛选需求状态" opts={STATUS_OPTIONS} value={status} onChange={(event) => filter({ status: event.target.value })} />
            <Select aria-label="筛选需求优先级" opts={PRIORITY_OPTIONS} value={priority} onChange={(event) => filter({ priority: event.target.value })} />
            <Select aria-label="筛选需求负责人" opts={ownerOptions} value={owner} onChange={(event) => filter({ owner: event.target.value })} />
            {(query || activeFilterCount > 0) && <Btn v="ghost" size="sm" onClick={() => filter({ q: "", status: "", priority: "", owner: "" })}>清除筛选</Btn>}
          </div>
          <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-[11px] text-ink-500">
            <span>{activeFilterCount ? `跨字段按 AND 组合，当前 ${activeFilterCount} 个条件生效` : "可按状态、优先级和负责人组合筛选"}</span>
            <span>点击需求进入详情</span>
          </div>
        </div>
        <Table
          cols={["需求", "优先级", "状态", "负责人", "覆盖", "页面", "接口", "代码", "数据表", "缺口"]}
          rows={filtered.map((item) => {
            const row = matrixMap.get(item.id);
            const missing = row?.missing ?? [];
            return [
              <div className="min-w-[220px]"><div className="font-medium text-ink-900">{item.title}</div><div className="mt-0.5 font-mono text-[10px] text-ink-500">{item.id}</div></div>,
              <Tag t={item.priority} c={priorityTone(item.priority)} />,
              <Tag t={item.status} />,
              item.owner || "—",
              row ? <span className="tabular-nums">{row.coverage}%</span> : "—",
              <span className="tabular-nums text-ink-600">{row?.page ?? 0}</span>,
              <span className="tabular-nums text-ink-600">{row?.api ?? 0}</span>,
              <span className="tabular-nums text-ink-600">{row?.code_artifact ?? 0}</span>,
              <span className="tabular-nums text-ink-600">{row?.table ?? 0}</span>,
              missing.length ? <Tag t={`${missing.length} 项`} c="amber" /> : <span className="text-ink-400">—</span>,
            ];
          })}
          onRowClick={(index) => { const item = filtered[index]; if (item) navigate(`/project/${projectId}/requirements/${encodeURIComponent(item.id)}`, { state: requirementEntryState(location, projectId) }); }}
        />
        {!loading && filtered.length === 0 && <div className="py-10 text-center text-xs text-ink-500">没有符合条件的需求，请调整搜索或筛选条件。</div>}
      </Card>

      <Card title="下一步" extra={<span className="text-[11px] text-ink-500">{filtered.length} 条结果{activeFilterCount ? ` · ${activeFilterCount} 个筛选条件` : ""}</span>}>
        <div className="divide-y divide-line text-[13px]">
          {([
            ["查看测试覆盖缺口", `/project/${projectId}/requirements-coverage`, gapCount > 0],
            ["确认待处理追踪关系", `/project/${projectId}/trace?tab=pending`, (overview?.pendingRelationCount ?? 0) > 0],
            ["新建或导入需求", `/project/${projectId}/requirements`, true],
          ] as const).map(([label, href, actionable]) => (
            <button key={label} className={`flex w-full items-center justify-between py-3 text-left ${actionable ? "text-ink-700 hover:text-brand-600" : "text-ink-400"}`} onClick={() => actionable && navigate(href)} disabled={!actionable}>
              <span>{label}</span><span aria-hidden="true">→</span>
            </button>
          ))}
        </div>
      </Card>
    </div>
  );
}
