import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { codeviewsApi, reposApi } from "@/api";
import type { CodeGraph, ModuleDeps, Repo } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { Btn, Card, Select, Stat, Tag } from "@/components/ui";
import { CallgraphSymbol } from "@/components/business";
import { ForceGraph } from "./codefiles/ForceGraph";
import { ModuleGraph } from "./codefiles/ModuleGraph";

/** 代码依赖图：用于查看函数调用关系、模块依赖和循环依赖。 */
export function TraceGalaxy() {
  const { toast, projectId } = useApp();
  const navigate = useNavigate();
  const { data: repos } = useAsync(() => reposApi.list(), [], [] as Repo[]);
  const readyRepos = repos.filter((r) => r.status === "已就绪");
  const [repoId, setRepoId] = useState("");
  const [view, setView] = useState<"galaxy" | "modules">("galaxy");
  const [colorMode, setColorMode] = useState<"test" | "dir">("test");
  const [depth, setDepth] = useState(1);
  const [graph, setGraph] = useState<CodeGraph | null>(null);
  const [modules, setModules] = useState<ModuleDeps | null>(null);
  const [symbol, setSymbol] = useState<{ open: boolean; methodId: string }>({ open: false, methodId: "" });
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!repoId && readyRepos.length > 0) setRepoId(readyRepos[0].id);
  }, [readyRepos.length]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!repoId) return;
    setLoading(true);
    const load = view === "galaxy"
      ? codeviewsApi.graph(repoId, 300).then((doc) => { setGraph(doc); setModules(null); })
      : codeviewsApi.modules(repoId, depth).then((doc) => { setModules(doc); });
    load
      .catch((err) => toast(err instanceof Error ? err.message : "读取失败（需要先生成调用图）"))
      .finally(() => setLoading(false));
  }, [repoId, view, depth]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className="space-y-4">
      <Card title="代码依赖图" extra={
        <div className="flex items-center gap-2">
          <Select className="w-52" opts={readyRepos.map((r) => r.system || r.name)}
            value={readyRepos.find((r) => r.id === repoId)?.system || ""}
            onChange={(e) => setRepoId(readyRepos.find((r) => (r.system || r.name) === e.target.value)?.id ?? "")} />
          <Btn v={view === "galaxy" ? "primary" : "ghost"} size="sm" onClick={() => setView("galaxy")}>调用关系</Btn>
          <Btn v={view === "modules" ? "primary" : "ghost"} size="sm" onClick={() => setView("modules")}>模块依赖</Btn>
        </div>
      }>
        {readyRepos.length === 0 && <div className="text-[11px] text-ink-400">没有已就绪的仓库：请先在「仓库接入」完成克隆。</div>}
        {loading && <div className="py-6 text-center text-xs text-ink-400">读取中…</div>}

        {view === "galaxy" && graph && !loading && (
          <>
            <div className="grid grid-cols-4 gap-3">
              <Stat label="节点（函数）" value={graph.stats.nodes} />
              <Stat label="调用边" value={graph.stats.edges} />
              <Stat label="接口入口" value={graph.stats.entries} />
              <Stat label="仓库方法总数" value={graph.stats.totalNodes} />
            </div>
            <div className="mt-2 flex items-center gap-2 text-[11px]">
              {graph.stats.truncated && <Tag t={`已截断显示（优先保留入口与高被调）`} c="amber" dot={false} />}
              <Btn v={colorMode === "test" ? "primary" : "ghost"} size="sm" onClick={() => setColorMode("test")}>按测试着色</Btn>
              <Btn v={colorMode === "dir" ? "primary" : "ghost"} size="sm" onClick={() => setColorMode("dir")}>按目录着色</Btn>
              <span className="text-ink-400">{graph.note}</span>
            </div>
            <div className="mt-2">
              <ForceGraph graph={graph} colorMode={colorMode} onNodeClick={(methodId) => setSymbol({ open: true, methodId })} />
            </div>
          </>
        )}

        {view === "modules" && modules && !loading && (
          <>
            <div className="mb-2 flex items-center gap-2 text-[11px]">
              <span className="text-ink-500">层级</span>
              {[1, 2, 3].map((value) => (
                <Btn key={value} v={depth === value ? "primary" : "ghost"} size="sm" onClick={() => setDepth(value)}>
                  {value} 级目录
                </Btn>
              ))}
              <span className="ml-2 text-ink-400">
                {modules.modules.length} 个模块 · {modules.edges.length} 条依赖 · 循环 {modules.cycles.length} 组
              </span>
            </div>
            <ModuleGraph data={modules} />
            <div className="mt-2 max-h-40 overflow-auto">
              {modules.edges.map((edge) => (
                <div key={`${edge.from}->${edge.to}`} className="flex items-center gap-2 text-[11px]">
                  <span className="font-mono text-ink-600">{edge.from}</span>
                  <span className="text-ink-300">→</span>
                  <span className="font-mono text-ink-600">{edge.to}</span>
                  <span className="text-ink-400">（{edge.count} 次）</span>
                </div>
              ))}
              {modules.edges.length === 0 && <div className="text-[11px] text-ink-400">该层级下没有跨模块调用。</div>}
            </div>
          </>
        )}

        {!loading && repoId && !graph && !modules && (
          <div className="py-6 text-center text-xs text-ink-400">
            先到
            <button
              onClick={() => navigate(`/project/${projectId}/trace/callgraph?repoId=${encodeURIComponent(repoId)}`)}
              className="mx-1 font-medium text-brand-600 underline-offset-2 hover:underline"
            >
              调用链
            </button>
            页扫描该仓库，再查看调用关系与模块依赖。
          </div>
        )}
      </Card>

      <CallgraphSymbol open={symbol.open} repoId={repoId} methodId={symbol.methodId}
        onClose={() => setSymbol({ open: false, methodId: "" })} />
    </div>
  );
}