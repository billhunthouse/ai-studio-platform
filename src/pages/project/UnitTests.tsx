import { useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { testcasesApi, reposApi } from "@/api";
import { testRunsApi } from "@/api/test-runs";
import type { Repo, TestCase, TestRun, TestRunConfig } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { Btn, Card, Empty, Select, Stat, Table, Tag } from "@/components/ui";

const RUNNER_LABEL: Record<string, string> = { auto: "自动识别", pytest: "pytest（Python）", maven: "Maven（Java）" };

/** 单元测试：断言骨架用例（挖掘联动生成）+ 仓库级真实单测运行与行覆盖率（pytest / Maven） */
export function UnitTests() {
  const { toast, setDockOpen } = useApp();
  const navigate = useNavigate();
  const { pid = "ecommerce" } = useParams<{ pid: string }>();
  const navigateTo = (id: string) => navigate(`/project/${pid}/testcases/${encodeURIComponent(id)}`);
  const [running, setRunning] = useState("");
  const [busyCase, setBusyCase] = useState("");
  const [expanded, setExpanded] = useState<Set<string>>(new Set());

  const { data: cfg, reload: reloadCfg } = useAsync(() => testRunsApi.config(), [], null as TestRunConfig | null);
  const { data: repos } = useAsync(() => reposApi.list(), [], [] as Repo[]);
  const { data: cases, reload: reloadCases } = useAsync(() => testcasesApi.list().catch(() => []), [], [] as TestCase[]);
  const { data: runs, reload: reloadRuns } = useAsync(
    () => testRunsApi.runs().catch(() => []), [], [] as Array<{ id: string; status: string; coveragePercent: number; finishedAt: string }>);
  const { data: latest } = useAsync(() => testRunsApi.latest().catch(() => null), [], null as TestRun | null);

  const backendRepos = repos.filter((r) => r.status === "已就绪" && r.role !== "frontend");
  const unitCases = cases.filter((c) => c.caseType === "unit");

  /** 维度聚合：按被测代码类（methodId 的 `类#方法` 前缀） */
  const groupKey = (c: TestCase) => (c.methodId || "").split("#")[0] || "未关联方法";
  const groups = (() => {
    const map = new Map<string, {
      cls: string; cases: TestCase[]; p0: number; p1: number; p2: number;
      approved: number; pending: number; lastRun?: { verdict: string; at: string };
    }>();
    for (const c of unitCases) {
      const key = groupKey(c);
      const g = map.get(key) ?? { cls: key, cases: [], p0: 0, p1: 0, p2: 0, approved: 0, pending: 0 };
      g.cases.push(c);
      if (c.priority === "P0") g.p0 += 1;
      else if (c.priority === "P1") g.p1 += 1;
      else g.p2 += 1;
      if (c.status === "通过") g.approved += 1;
      else if (c.status === "待评审") g.pending += 1;
      const at = c.lastRun?.at ?? "";
      if (c.lastRun && (!g.lastRun || at > g.lastRun.at)) g.lastRun = { verdict: c.lastRun.verdict, at };
      map.set(key, g);
    }
    const out = [...map.values()];
    out.sort((a, b) => b.cases.length - a.cases.length);
    for (const g of out) g.cases.sort((a, b) => a.priority.localeCompare(b.priority));
    return out;
  })();

  const persistConfig = async (patch: { enabled: boolean; runner: string; timeoutSeconds: number }) => {
    await testRunsApi.saveConfig(patch);
    reloadCfg();
  };

  const toggleEnabled = async () => {
    if (!cfg) return;
    try {
      await persistConfig({ enabled: !cfg.enabled, runner: cfg.runner, timeoutSeconds: cfg.timeoutSeconds });
      toast(cfg.enabled ? "单测运行已关闭" : "单测运行已开启");
    } catch (e) {
      toast(e instanceof Error ? e.message : "保存失败");
    }
  };

  const saveRunner = async (runner: string) => {
    if (!cfg) return;
    try {
      await persistConfig({ enabled: cfg.enabled, runner, timeoutSeconds: cfg.timeoutSeconds });
      toast(`运行器已设为${RUNNER_LABEL[runner] ?? runner}`);
    } catch (e) {
      toast(e instanceof Error ? e.message : "保存失败");
    }
  };

  const runRepo = async (repo: Repo) => {
    setRunning(repo.id);
    setDockOpen(true);
    try {
      await testRunsApi.run(repo.id);
      toast(`已启动单测：${repo.name}（进度见后台任务）`);
      setTimeout(() => { reloadRuns(); }, 8000);
    } catch (e) {
      toast(e instanceof Error ? e.message : "启动失败");
    } finally {
      setRunning("");
    }
  };

  const runCase = async (c: TestCase) => {
    setBusyCase(c.id);
    try {
      const r = await testcasesApi.run(c.id);
      reloadCases();
      toast(`${c.id} 执行完成：${r.lastRun?.verdict ?? "已执行"}`);
    } catch (e) {
      toast(e instanceof Error ? e.message : "执行失败");
    } finally {
      setBusyCase("");
    }
  };

  return (
    <div className="space-y-4">
      <div className="grid gap-3 md:grid-cols-4">
        <Stat label="单元用例" value={unitCases.length} tip="口径：当前项目登记的单元测试用例数（pytest，真实执行）。" />
        <Stat label="最近行覆盖率" value={latest?.coverage?.percent != null ? `${latest.coverage.percent}%` : "—"} tip="口径：最近一次仓库级单测运行的行覆盖率（覆盖率工具采集的真实执行数据）。说明：取自最近一次运行，非全量趋势。" />
        <Stat label="运行状态" value={cfg?.enabled ? "已开启" : "未开启"} tip="口径：仓库级单测运行开关。说明：需项目负责人在此开启后，平台才允许真实执行该仓库的单元测试。" />
        <div>
          <div className="text-[12px] text-ink-500">单测运行器</div>
          <Select className="mt-1 w-full" opts={Object.entries(RUNNER_LABEL).map(([value, label]) => ({ value, label }))}
            value={cfg?.runner ?? "auto"} disabled={!cfg}
            onChange={(e) => void saveRunner(e.target.value)} />
          <div className="mt-1 text-[10px] text-ink-400">自动识别：有 pom.xml 用 Maven，其余用 pytest</div>
        </div>
      </div>

      <Card title="仓库级单测运行"
        extra={<div className="flex items-center gap-2">
          <span className="text-[10px] text-ink-400">真实执行仓库单测并采集行覆盖率</span>
          <Btn v="secondary" size="sm" onClick={() => void toggleEnabled()}>
            {cfg?.enabled ? "关闭运行" : "开启运行"}
          </Btn>
        </div>}>
        {backendRepos.length === 0 ? (
          <Empty text="没有已就绪的后端仓库：先在「仓库接入」完成克隆" />
        ) : (
          <Table
            cols={["仓库", "系统", "路径", "运行器"]}
            rows={backendRepos.map((r) => {
              const label = cfg?.runner === "auto" ? (cfg?.repoRunners?.[r.id] ?? "pytest") : (cfg?.runner ?? "pytest");
              return [r.name, r.system || "—", <span key="p" className="font-mono text-[10px]">{r.path}</span>,
                <span key="r" className="text-[11px]">{label === "maven" ? "Maven（Java）" : "pytest（Python）"}</span>];
            })}
            actions={(i) => (
              <Btn v="secondary" size="sm" loading={running === backendRepos[i].id}
                disabled={!cfg?.enabled}
                title={cfg?.enabled ? "运行该仓库单测并采集行覆盖率" : "请先开启单测运行"}
                onClick={() => void runRepo(backendRepos[i])}>运行单测</Btn>
            )}
          />
        )}
      </Card>

      <Card title="单元用例（按代码类聚合）"
        extra={<span className="text-[10px] text-ink-400">由需求挖掘联动生成 · 点行展开明细 · 断言 TODO 补全后可执行</span>}>
        {unitCases.length === 0 ? (
          <Empty text="暂无单元用例：在「需求管理 → 从代码挖掘」勾选「同时生成测试用例」即可生成" />
        ) : (() => {
          const rows: React.ReactNode[][] = [];
          const meta: Array<{ cls?: string; case?: TestCase }> = [];
          for (const g of groups) {
            const open = expanded.has(g.cls);
            rows.push([
              <div key="c" className="min-w-0">
                <div className="truncate font-mono text-[12px] font-medium text-ink-800" title={g.cls}>{g.cls}</div>
              </div>,
              <span key="n" className="tabular-nums text-[12px] font-medium text-ink-800">{g.cases.length}</span>,
              <Tag key="p0" t={String(g.p0)} c="red" dot={false} />,
              <Tag key="p1" t={String(g.p1)} c="amber" dot={false} />,
              <Tag key="p2" t={String(g.p2)} c="blue" dot={false} />,
              <span key="s" className="flex flex-wrap gap-1">
                {g.approved > 0 && <Tag t={`已通过 ${g.approved}`} c="green" dot={false} />}
                {g.pending > 0 && <Tag t={`待评审 ${g.pending}`} c="amber" dot={false} />}
              </span>,
              g.lastRun
                ? <span key="r" className="flex items-center gap-1.5">
                    <Tag t={g.lastRun.verdict} c={g.lastRun.verdict === "通过" ? "green" : "amber"} dot={false} />
                    <span className="text-[10px] text-ink-400">{g.lastRun.at?.slice(5, 16)}</span>
                  </span>
                : <span key="r" className="text-[10px] text-ink-300">—</span>,
            ]);
            meta.push({ cls: g.cls });
            if (open) {
              for (const c of g.cases) {
                rows.push([
                  <div key="cc" className="min-w-0 pl-6">
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-[10px] text-ink-400">{c.id}</span>
                      <span className="truncate text-[12px] text-ink-700" title={c.title}>{c.title}</span>
                    </div>
                  </div>,
                  <span key="n" className="text-[10px] text-ink-300">—</span>,
                  <Tag key="pp" t={c.priority} c={c.priority === "P0" ? "red" : c.priority === "P1" ? "amber" : "blue"} dot={false} />,
                  <span key="m" className="font-mono text-[10px] text-ink-500">{c.methodId?.split("#")[1] || "—"}</span>,
                  <span key="s" className="text-[10px] text-ink-500">{c.status}</span>,
                  c.lastRun
                    ? <Tag key="r" t={c.lastRun.verdict} c={c.lastRun.verdict === "通过" ? "green" : "amber"} dot={false} />
                    : <span key="r" className="text-[10px] text-ink-300">未运行</span>,
                  <span key="x" className="text-[10px] text-ink-300">—</span>,
                ]);
                meta.push({ case: c });
              }
            }
          }
          return (
            <Table
              cols={["代码类", "用例数", "P0", "P1", "P2", "评审状态", "最近运行"]}
              rows={rows}
              onRowClick={(i) => {
                const m = meta[i];
                if (m?.case) navigateTo(m.case.id);
                else if (m?.cls) {
                  const next = new Set(expanded);
                  if (next.has(m.cls)) next.delete(m.cls); else next.add(m.cls);
                  setExpanded(next);
                }
              }}
              actions={(i) => {
                const m = meta[i];
                if (m?.case) {
                  return (
                    <>
                      <Btn v="secondary" size="sm" loading={busyCase === m.case.id}
                        onClick={(e) => { e.stopPropagation(); void runCase(m.case!); }}>运行骨架</Btn>
                      <Btn v="secondary" size="sm" onClick={(e) => { e.stopPropagation(); navigateTo(m.case!.id); }}>详情</Btn>
                    </>
                  );
                }
                const cls = m?.cls;
                if (!cls) return null;
                return (
                  <Btn v="secondary" size="sm" onClick={(e) => {
                    e.stopPropagation();
                    const next = new Set(expanded);
                    if (next.has(cls)) next.delete(cls); else next.add(cls);
                    setExpanded(next);
                  }}>{expanded.has(cls) ? "收起" : "展开"}</Btn>
                );
              }}
            />
          );
        })()}
      </Card>

      <Card title="运行记录" extra={<span className="text-[10px] text-ink-400">{runs.length} 次</span>}>
        {runs.length === 0 ? (
          <Empty text="暂无单测运行记录" />
        ) : (
          <Table
            cols={["记录", "状态", "行覆盖率", "完成时间"]}
            rows={runs.slice(0, 15).map((r) => [
              <span key="id" className="font-mono text-[10px]">{r.id}</span>,
              <Tag key="s" t={r.status} dot={false} />,
              `${r.coveragePercent ?? 0}%`,
              r.finishedAt,
            ])}
          />
        )}
      </Card>
    </div>
  );
}
