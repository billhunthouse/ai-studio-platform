import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { callgraphApi, reposApi, tasksApi } from "@/api";
import type { ApiChainRow, CallgraphSummary, ChainNode, ChainResult, CoverageSummary, LinkageLink, Repo } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { Btn, Card, Field, Input, Select, Stat, Table, Tag } from "@/components/ui";
import { CallgraphSymbol, DetailDrawer } from "@/components/business";
import { CaseCompareCard } from "./callgraph/CaseCompareCard";
import { RealCoverageCard } from "./callgraph/RealCoverageCard";
import { CoverageCard } from "./callgraph/CoverageCard";
import { layerOf, LAYER_LEGEND } from "./callgraph/layer";

/** 静态调用图（地基四 P1）：接口 → 调用链 → 每步是否有测试（估算）。 */
export function TraceCallgraph() {
  const { toast, setDockOpen, projectId, projects } = useApp();
  const { data: summary, reload: reloadSummary } = useAsync(() => callgraphApi.summary(), [], { ready: false } as CallgraphSummary);
  const { data: apis, reload: reloadApis } = useAsync(() => callgraphApi.apis(), [], null as Awaited<ReturnType<typeof callgraphApi.apis>> | null);
  const { data: repos } = useAsync(() => reposApi.list(), [], [] as Repo[]);
  const { data: linkageDoc, reload: reloadLinkage } = useAsync(() => callgraphApi.linkage(), [], { ready: false, links: [] as LinkageLink[], stats: {} });

  const boundRepoPath = projects.find((p) => p.id === projectId)?.repoPath ?? "";
  const [repo, setRepo] = useState("");
  const [busy, setBusy] = useState(false);
  const [detail, setDetail] = useState<(ChainResult & ApiChainRow) | null>(null);
  // 从「热点 / 代码依赖图」页跳转携带 ?repoId=，定位到对应仓库
  const [searchParams] = useSearchParams();
  const targetRepoId = searchParams.get("repoId") ?? "";
  // 覆盖估算（按仓库）与符号详情抽屉
  const backendRepos = repos.filter((r) => r.status === "已就绪" && r.role !== "frontend");
  const [coverageRepoId, setCoverageRepoId] = useState("");
  const [symbol, setSymbol] = useState<{ open: boolean; methodId: string }>({ open: false, methodId: "" });
  const { data: coverage } = useAsync<CoverageSummary | null>(
    () => (coverageRepoId ? callgraphApi.coverage(coverageRepoId) : Promise.resolve(null)),
    [coverageRepoId], null);
  useEffect(() => {
    if (!coverageRepoId && backendRepos.length > 0) setCoverageRepoId(backendRepos[0].id);
  }, [backendRepos.length]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (boundRepoPath && !repo) setRepo(boundRepoPath);
  }, [boundRepoPath]); // eslint-disable-line react-hooks/exhaustive-deps

  // 携带 ?repoId= 跳转时，优先定位到该仓库，保证「热点/代码依赖图 → 调用链」关联正确
  useEffect(() => {
    if (!targetRepoId) return;
    const target = repos.find((r) => r.id === targetRepoId);
    if (target?.path) setRepo(target.path);
    if (target) setCoverageRepoId(target.id);
  }, [targetRepoId, repos]); // eslint-disable-line react-hooks/exhaustive-deps

  const scan = async () => {
    if (!repo.trim()) { toast("请填写 Java 仓库目录（绝对路径）"); return; }
    setBusy(true);
    setDockOpen(true);
    try {
      // 若填写的路径对应某个已就绪仓库，带上 repoId 让后端精确关联
      const matchRepo = repos.find((r) => r.path === repo.trim());
      const task = await callgraphApi.scan({ repo: repo.trim(), repoId: matchRepo?.id });
      const final = await tasksApi.waitDone(task.id);
      if (final.status === "已完成") {
        toast(`调用图已生成：${final.result ?? ""}`);
        reloadSummary();
        reloadApis();
      } else {
        toast(`扫描未完成：${final.result ?? final.status}`);
      }
    } catch (err) {
      toast(err instanceof Error ? err.message : "扫描失败");
    } finally {
      setBusy(false);
    }
  };

  const scanAll = async () => {
    setBusy(true);
    setDockOpen(true);
    try {
      const task = await callgraphApi.scanAll();
      const final = await tasksApi.waitDone(task.id);
      if (final.status === "已完成") {
        toast(`多仓库扫描完成：${final.result ?? ""}`);
        reloadSummary(); reloadApis(); reloadLinkage();
      } else {
        toast(`扫描未完成：${final.result ?? final.status}`);
      }
    } catch (err) {
      toast(err instanceof Error ? err.message : "扫描失败");
    } finally {
      setBusy(false);
    }
  };

  const openChain = async (row: ApiChainRow) => {
    try {
      setDetail(await callgraphApi.chain(row.apiId));
    } catch (err) {
      toast(err instanceof Error ? err.message : "读取调用链失败");
    }
  };

  const stats = summary.stats;

  return (
    <div className="space-y-4">
      <Card title="静态调用图" extra={<span className="text-[10px] text-ink-400">解析 Java 源码，不执行仓库代码；覆盖为静态估算</span>}>
        <div className="flex items-end gap-2">
          <Field label={boundRepoPath ? "Java 仓库目录（来自项目绑定）" : "Java 仓库目录（绝对路径）"} className="flex-1">
            <Input className="w-full" value={repo} onChange={(e) => setRepo(e.target.value)} placeholder="/Users/me/repo/backend" />
          </Field>
          <Btn v="primary" disabled={busy} onClick={() => void scan()}>{busy ? "扫描中…" : "扫描该目录"}</Btn>
          <Btn v="secondary" disabled={busy || repos.filter((r) => r.status === "已就绪").length === 0}
            onClick={() => void scanAll()}>扫描全部已就绪仓库（{repos.filter((r) => r.status === "已就绪").length}）</Btn>
        </div>
        <div className="mt-1 text-[10px] text-ink-400">
          多仓库项目推荐「扫描全部」：后端仓库生成调用图，前端仓库参与联动匹配（见下方联动关系）。
        </div>
        {summary.ready && stats && (
          <div className="mt-3 grid grid-cols-5 gap-3">
            <Stat label="方法" value={stats.methods} />
            <Stat label="调用边" value={stats.edges} />
            <Stat label="类" value={stats.classes} />
            <Stat label="测试引用命中（估算）" value={stats.testMatchedMethods} />
            <Stat label="歧义调用（按名未定）" value={stats.ambiguousCalls} />
          </div>
        )}
        {summary.ready && (
          <div className="mt-2 text-[11px] text-ink-500">
            生成于 {summary.generatedAt}
            {stats?.truncated ? " · 方法数超上限已截断" : ""}
            {(summary.repos ?? []).length > 0 && (
              <span className="ml-2">
                已扫描：{summary.repos!.map((r) => `${r.name}（${r.methods}）`).join("、")}
              </span>
            )}
            {summary.linkage && (
              <span className="ml-2 text-brand-600">
                联动 {summary.linkage.links} 条（后端 {summary.linkage.backendLinks} / 前端 {summary.linkage.frontendLinks}）
              </span>
            )}
          </div>
        )}
        {!summary.ready && <div className="mt-3 text-[11px] text-ink-400">尚未生成调用图。扫描后可按接口查看调用链与测试缺口。</div>}
      </Card>

      <Card title="覆盖率口径" extra={
        <Select className="w-64" opts={["", ...backendRepos.map((r) => r.system || r.name)]}
          value={backendRepos.find((r) => r.id === coverageRepoId)?.system || ""}
          onChange={(e) => {
            const picked = backendRepos.find((r) => (r.system || r.name) === e.target.value);
            setCoverageRepoId(picked?.id ?? "");
          }} />
      }>
        <div className="text-[11px] text-ink-500">
          静态估算与真实行覆盖率分开：本页只展示静态估算（测试代码对方法的引用，沿调用最多三层）。
          真实行覆盖率需在隔离环境执行仓库单测，当前未启用，不会用估算值冒充。
        </div>
      </Card>

      <CoverageCard coverage={coverage} onOpenSymbol={(methodId) => setSymbol({ open: true, methodId })} />

      <RealCoverageCard repoId={coverageRepoId} />

      <CaseCompareCard repoId={coverageRepoId} />

      <Card
        title="接口调用链覆盖（估算）"
        extra={apis && <span className="text-[10px] text-ink-400">{apis.stats.note}</span>}
      >
        {apis ? (
          <>
            <Table
              cols={["接口", "入口", "链规模", "有测试（估算）", "覆盖", ""]}
              rows={apis.items.map((row) => [
                `${row.method} ${row.path}`,
                <span key="e" className="font-mono text-[11px]">{row.entryPoint}</span>,
                String(row.chainSize),
                `${row.covered}`,
                row.missing
                  ? <Tag key="m" t="缺入口节点" c="gray" dot={false} />
                  : <Tag key="r" t={`${Math.round(row.ratio * 100)}%`}
                      c={row.ratio >= 0.5 ? "green" : row.ratio > 0 ? "amber" : "red"} dot={false} />,
                <span key="a" className="flex gap-1">
                  {!row.missing && <Btn v="ghost" onClick={() => void openChain(row)}>调用链</Btn>}
                  {row.missing && <span className="text-[10px] text-ink-400">请重扫源码</span>}
                </span>,
              ])}
            />
            <div className="mt-2 text-[10px] text-ink-400">
              缺口 {apis.stats.missingEntries} 个接口未找到入口方法；有测试的接口 {apis.stats.withCoverage} 个。
              覆盖 = 调用链中被 src/test 引用到的方法占比（估算，不执行代码）。
            </div>
          </>
        ) : (
          <div className="px-2 py-6 text-center text-xs text-ink-400">先生成调用图</div>
        )}
      </Card>

      {linkageDoc.ready && (
        <Card title={`跨仓库联动（${linkageDoc.links.length}）`}
          extra={<span className="text-[10px] text-ink-400">按路径字面量静态匹配；网关前缀/动态拼接/RPC 可能漏检</span>}>
          <Table
            cols={["类型", "调用方", "位置", "调用的接口", "所属系统"]}
            rows={linkageDoc.links.slice(0, 100).map((link) => [
              <Tag key="k" t={link.kind === "frontend" ? "前端→后端" : "后端→后端"}
                c={link.kind === "frontend" ? "blue" : "green"} dot={false} />,
              `${link.fromSystem || link.fromRepo}`,
              <span key="f" className="font-mono text-[10px]">{link.fromFile}</span>,
              `${link.method} ${link.path}`,
              link.toRepo || "—",
            ])}
          />
          {linkageDoc.links.length === 0 && (
            <div className="px-2 py-4 text-xs text-ink-400">
              暂无联动：请确认仓库已克隆并执行「扫描全部已就绪仓库」；前后端联动需要前端工程角色为 frontend。
            </div>
          )}
        </Card>
      )}

      <DetailDrawer
        open={!!detail}
        title={detail ? `调用链 · ${detail.method} ${detail.path}` : ""}
        onClose={() => setDetail(null)}
        fields={detail ? [
          { label: "入口", value: detail.entryPoint },
          { label: "链节点", value: String(detail.coverage.total) },
          { label: "有测试（估算）", value: `${detail.coverage.covered}（${Math.round(detail.coverage.ratio * 100)}%）` },
          { label: "深度", value: `${detail.levels.length} 层${detail.truncated ? "（已截断，浅层分析）" : ""}` },
        ] : []}
      >
        {detail && (
          <div className="space-y-3">
            <div className="flex flex-wrap items-center gap-1.5 rounded border border-ink-100 bg-ink-50/50 px-2 py-1.5 text-[10px] text-ink-500">
              <span>分层图例：</span>
              {LAYER_LEGEND.map((l) => (
                <Tag key={l.role} t={l.label} c={l.tone} dot={false} />
              ))}
              <span className="ml-auto text-ink-400">按类名启发式标注</span>
            </div>
            {detail.levels.map((level, index) => (
              <div key={index}>
                <div className="mb-1 text-[11px] font-medium text-ink-500">
                  {index === 0 ? "入口层（Controller）" : `第 ${index} 层调用`}
                </div>
                <div className="space-y-1">
                  {level.map((node: ChainNode) => {
                    const ly = layerOf(node);
                    return (
                      <button key={node.id}
                        onClick={() => setSymbol({ open: true, methodId: node.id })}
                        className="flex w-full items-center gap-2 rounded border border-ink-100 px-2 py-1.5 text-left text-xs hover:border-brand-300">
                        <Tag t={ly.label} c={ly.tone} dot={false} />
                        <Tag t={node.covered ? "有测试" : "无测试"} c={node.covered ? "green" : "amber"} dot={false} />
                        {node.runtimeOnly && <Tag t="运行时" c="blue" dot={false} />}
                        <span className="font-mono text-ink-700">{node.name}</span>
                        <span className="truncate font-mono text-[10px] text-ink-400" title={node.file}>
                          {node.klass}.java:{node.line}
                        </span>
                      </button>
                    );
                  })}
                </div>
              </div>
            ))}
            <div className="text-[10px] text-ink-400">
              「有测试」为静态估算（src/test 中对方法名的引用）；真实行覆盖率需隔离执行环境，当前未启用。分层标签按类名启发式推断，可能存在误判。
            </div>
          </div>
        )}
      </DetailDrawer>

      <CallgraphSymbol
        open={symbol.open}
        repoId={coverageRepoId}
        methodId={symbol.methodId}
        onClose={() => setSymbol({ open: false, methodId: "" })}
      />
    </div>
  );
}