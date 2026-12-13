import { useEffect, useMemo, useState } from "react";
import { apiTestApi, tasksApi, testcasesApi } from "@/api";
import type { ApiBatchFilters, ApiEndpoint, TestCase } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { Btn, Card, Input, Select, Stat } from "@/components/ui";
import { ApiCaseGroups } from "./testcase/ApiCaseGroups";

const NOT_RUN = "未运行";

interface CaseFilters {
  module: string;
  priority: string;
  type: string;
  lastVerdict: string;
  keyword: string;
}

const EMPTY_FILTERS: CaseFilters = { module: "", priority: "", type: "", lastVerdict: "", keyword: "" };

const unique = (values: Array<string | undefined | null>) =>
  [...new Set(values.filter((v): v is string => Boolean(v)))].sort((a, b) => a.localeCompare(b));

/** API 测试 → 接口用例：自动生成的 API 自动化用例，按接口维度聚合（P0–P2 分布） */
export function ApiCases() {
  const { toast, setDockOpen } = useApp();
  const [filters, setFilters] = useState<CaseFilters>(EMPTY_FILTERS);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [running, setRunning] = useState(false);
  const [generatingAll, setGeneratingAll] = useState(false);
  const { data: cases, reload: reloadCases } = useAsync(
    () => testcasesApi.list().catch(() => []), [], [] as TestCase[]);
  const { data: apiDefs } = useAsync(
    () => apiTestApi.definitions().catch(() => []), [], [] as ApiEndpoint[]);

  const apiCases = useMemo(
    () => cases.filter((c) => c.caseType === "api" || (c.relatedApi || "").trim().length > 0),
    [cases],
  );
  const withCases = new Set(apiCases.map((c) => (c.relatedApi || "").trim())).size;
  const covered = apiCases.filter((c) => c.lastRun?.verdict === "通过").length;

  const modules = useMemo(
    () => unique(apiCases.flatMap((c) => [c.module, c.feature])),
    [apiCases],
  );
  const types = useMemo(() => unique(apiCases.map((c) => c.type)), [apiCases]);
  const verdicts = useMemo(() => unique(apiCases.map((c) => c.lastRun?.verdict ?? "")), [apiCases]);

  const filtered = useMemo(() => {
    const keyword = filters.keyword.trim().toLowerCase();
    return apiCases.filter((c) => {
      if (filters.module && c.module !== filters.module && c.feature !== filters.module) return false;
      if (filters.priority && c.priority !== filters.priority) return false;
      if (filters.type && c.type !== filters.type) return false;
      if (filters.lastVerdict === NOT_RUN && c.lastRun) return false;
      if (filters.lastVerdict && filters.lastVerdict !== NOT_RUN && c.lastRun?.verdict !== filters.lastVerdict) return false;
      if (keyword) {
        const haystack = [c.id, c.title, c.module, c.feature, c.story, c.relatedApi, c.designMethod]
          .filter(Boolean).join(" ").toLowerCase();
        if (!haystack.includes(keyword)) return false;
      }
      return true;
    });
  }, [apiCases, filters]);

  const activeFilter = Boolean(
    filters.module || filters.priority || filters.type || filters.lastVerdict || filters.keyword.trim(),
  );

  // 筛选变化后清空选择，避免「运行选中」带上已被筛掉的用例
  useEffect(() => {
    setSelected(new Set());
  }, [filters.module, filters.priority, filters.type, filters.lastVerdict, filters.keyword]);

  const filteredIds = useMemo(() => filtered.map((c) => c.id), [filtered]);
  const allPicked = filteredIds.length > 0 && filteredIds.every((id) => selected.has(id));

  const togglePickAll = () => {
    const next = new Set(selected);
    if (allPicked) filteredIds.forEach((id) => next.delete(id));
    else filteredIds.forEach((id) => next.add(id));
    setSelected(next);
  };

  const toggleCase = (id: string) => {
    const next = new Set(selected);
    if (next.has(id)) next.delete(id); else next.add(id);
    setSelected(next);
  };

  const toggleGroup = (ids: string[]) => {
    const next = new Set(selected);
    const all = ids.length > 0 && ids.every((id) => next.has(id));
    ids.forEach((id) => (all ? next.delete(id) : next.add(id)));
    setSelected(next);
  };

  /** 统一执行入口：后台任务 → 打开任务悬浮窗 → 等待终态 → 刷新用例 */
  const runBatch = async (batchFilters: ApiBatchFilters, trigger: "batch" | "api") => {
    if (running) return;
    setRunning(true);
    setDockOpen(true);
    try {
      const task = await apiTestApi.runBatch({
        filters: batchFilters,
        options: { retries: 0, stopOnFail: false },
        trigger,
      });
      const final = await tasksApi.waitDone(task.id);
      if (final.status === "已完成") {
        toast(`执行完成：${final.result ?? "报告已生成"}`);
      } else {
        toast(`执行未完成：${final.result ?? final.status}`);
      }
    } catch (err) {
      toast(err instanceof Error ? err.message : "执行失败");
    } finally {
      setRunning(false);
      reloadCases();
    }
  };

  const filtersToApi = (): ApiBatchFilters => {
    const body: ApiBatchFilters = {};
    if (filters.module) body.module = filters.module;
    if (filters.priority) body.priority = filters.priority as "P0" | "P1" | "P2";
    if (filters.type) body.type = filters.type;
    if (filters.lastVerdict) body.lastVerdict = filters.lastVerdict;
    if (filters.keyword.trim()) body.keyword = filters.keyword.trim();
    return body;
  };

  const runFiltered = () => void runBatch(filtersToApi(), "batch");

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="接口用例" value={apiCases.length} />
        <Stat label="覆盖接口" value={`${withCases}/${apiDefs.length}`} />
        <Stat label="自检通过" value={covered} />
        <Stat label="P0 用例" value={apiCases.filter((c) => c.priority === "P0").length} />
      </div>

      <Card title="接口用例（按接口聚合）"
        extra={<div className="flex items-center gap-2">
          <span className="text-[10px] text-ink-400">点行展开用例明细 · 行内可运行接口/单条用例</span>
          <Btn v="secondary" size="sm" loading={generatingAll}
            title="为所有无用例的接口按契约生成（幂等，已存在的跳过）"
            onClick={async () => {
              setGeneratingAll(true);
              let total = 0;
              try {
                const used = new Set(apiCases.map((c) => (c.relatedApi || "").trim()));
                for (const d of apiDefs) {
                  const key = `${d.method} ${d.path}`;
                  if (used.has(key)) continue;
                  const r = await apiTestApi.generateCases({ method: d.method, path: d.path, run: true });
                  total += r.created;
                }
                reloadCases();
                toast(total > 0 ? `已补齐 ${total} 条接口用例` : "所有接口均已有用例");
              } catch (e) {
                toast(e instanceof Error ? e.message : "批量生成失败");
              } finally {
                setGeneratingAll(false);
              }
            }}>
            为未覆盖接口补齐
          </Btn>
        </div>}>
        <div className="mb-3 space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <Select className="h-8 text-[12px]" value={filters.module}
              opts={["", ...modules].map((m) => ({ value: m, label: m || "全部模块" }))}
              onChange={(e) => setFilters({ ...filters, module: e.target.value })} aria-label="按模块筛选" />
            <Select className="h-8 text-[12px]" value={filters.priority}
              opts={["", "P0", "P1", "P2"].map((p) => ({ value: p, label: p || "全部优先级" }))}
              onChange={(e) => setFilters({ ...filters, priority: e.target.value })} aria-label="按优先级筛选" />
            <Select className="h-8 text-[12px]" value={filters.type}
              opts={["", ...types].map((t) => ({ value: t, label: t || "全部类型" }))}
              onChange={(e) => setFilters({ ...filters, type: e.target.value })} aria-label="按类型筛选" />
            <Select className="h-8 text-[12px]" value={filters.lastVerdict}
              opts={["", ...verdicts, NOT_RUN].map((v) => ({
                value: v, label: v === "" ? "最近结果" : v === NOT_RUN ? "未运行" : v,
              }))}
              onChange={(e) => setFilters({ ...filters, lastVerdict: e.target.value })} aria-label="按最近结果筛选" />
            <Input className="h-8 w-56 text-[12px]" placeholder="关键字：标题 / ID / 模块 / 接口"
              value={filters.keyword} onChange={(e) => setFilters({ ...filters, keyword: e.target.value })} />
            <Btn v="ghost" size="sm" disabled={!activeFilter} onClick={() => setFilters(EMPTY_FILTERS)}>清除</Btn>
            <span className="ml-auto text-[11px] text-ink-500">
              命中 {filtered.length} / {apiCases.length} 条
            </span>
          </div>

          <div className="flex flex-wrap items-center gap-x-3 gap-y-2 rounded-lg border border-line bg-ink-50/60 px-3 py-2 text-[11px] text-ink-600">
            <label className="flex items-center gap-1.5">
              <input type="checkbox" className="accent-brand-600" checked={allPicked}
                onChange={togglePickAll} title="全选当前筛选结果" />
              全选筛选结果（{filtered.length}）
            </label>
            <span>已选 {selected.size} 条</span>
            {selected.size > 0 && (
              <Btn v="ghost" size="sm" onClick={() => setSelected(new Set())}>清空选择</Btn>
            )}
            <span className="flex-1" />
            <Btn size="sm" loading={running} disabled={running || selected.size === 0}
              onClick={() => void runBatch({ caseIds: [...selected] }, "batch")}>
              {running ? "执行中…" : `运行选中(${selected.size})`}
            </Btn>
            <Btn v="secondary" size="sm" disabled={running || filtered.length === 0}
              onClick={runFiltered}>
              {running ? "执行中…" : "按筛选运行"}
            </Btn>
          </div>
        </div>

        <ApiCaseGroups
          cases={filtered}
          apiDefs={apiDefs}
          selected={selected}
          activeFilter={activeFilter}
          running={running}
          onToggleCase={toggleCase}
          onToggleGroup={toggleGroup}
          onRunApi={(api) => void runBatch({ relatedApi: api }, "api")}
          onRunCase={(id) => void runBatch({ caseIds: [id] }, "api")}
          onReload={reloadCases}
        />
      </Card>
    </div>
  );
}
