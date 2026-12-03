import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { codeviewsApi, reposApi } from "@/api";
import type { Hotspots, Repo } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { Btn, Card, Select, Table, Tag } from "@/components/ui";
import { QuadrantChart } from "./codefiles/QuadrantChart";

type Tab = "mostCalled" | "mostCalling" | "longest" | "mostChanged" | "deadCode" | "entry";
const TABS: { key: Tab; label: string }[] = [
  { key: "mostCalled", label: "被调用最多" },
  { key: "mostCalling", label: "调用最多" },
  { key: "longest", label: "最长函数" },
  { key: "mostChanged", label: "改动最频繁" },
  { key: "deadCode", label: "疑似无用代码" },
  { key: "entry", label: "入口函数" },
];

/** 热点（对照代码分析手册 3.7）：改动×依赖象限 + 六类清单。 */
export function TraceHotspots() {
  const { toast, projectId } = useApp();
  const navigate = useNavigate();
  const { data: repos } = useAsync(() => reposApi.list(), [], [] as Repo[]);
  const readyRepos = repos.filter((r) => r.status === "已就绪");
  const [repoId, setRepoId] = useState("");
  const [data, setData] = useState<Hotspots | null>(null);
  const [tab, setTab] = useState<Tab>("mostCalled");
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!repoId && readyRepos.length > 0) setRepoId(readyRepos[0].id);
  }, [readyRepos.length]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!repoId) { setData(null); return; }
    setLoading(true);
    codeviewsApi.hotspots(repoId)
      .then(setData)
      .catch((err) => {
        setData(null);
        toast(err instanceof Error ? err.message : "读取热点失败（需要先生成调用图）");
      })
      .finally(() => setLoading(false));
  }, [repoId]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className="space-y-4">
      <Card title="热点分析" extra={
        <div className="flex items-center gap-2">
          <Select className="w-56" opts={readyRepos.map((r) => r.system || r.name)}
            value={readyRepos.find((r) => r.id === repoId)?.system || ""}
            onChange={(e) => setRepoId(readyRepos.find((r) => (r.system || r.name) === e.target.value)?.id ?? "")} />
          <span className="text-[10px] text-ink-400">测试资源有限时，先照顾这里</span>
        </div>
      }>
        {readyRepos.length === 0 && <div className="text-[11px] text-ink-400">没有已就绪的仓库：请先在「仓库接入」完成克隆。</div>}
        {loading && <div className="py-6 text-center text-xs text-ink-400">读取热点…</div>}
        {data && (
          <>
            <div className="grid grid-cols-12 gap-3">
              <div className="col-span-7">
                <div className="mb-1 text-xs font-medium">改动风险象限（{data.notes.quadrant}）</div>
                <QuadrantChart points={data.quadrant} />
                {data.quadrant.length === 0 && (
                  <div className="text-[11px] text-ink-400">没有同时满足「有改动记录」和「被其他文件调用」的文件。</div>
                )}
              </div>
              <div className="col-span-5">
                <div className="mb-1 text-xs font-medium">象限说明</div>
                <ul className="list-disc space-y-1 pl-4 text-[11px] text-ink-500">
                  <li>右上角：改得多、被依赖多 → 回归优先照顾</li>
                  <li>左下角：很少改、很少被调用 → 不是重点</li>
                  <li>{data.notes.churn}</li>
                  <li>改动次数需要 git 历史；没有历史时不画象限（不编造）</li>
                </ul>
                <div className="mt-3 text-[11px] text-ink-500">
                  疑似无用代码 {data.deadCodeTotal} 个 · 入口函数 {data.entryFunctions.length} 个
                </div>
                <div className="mt-1 text-[10px] text-ink-400">{data.notes.deadCode}</div>
              </div>
            </div>

            <div className="mt-3 flex flex-wrap gap-1.5">
              {TABS.map((t) => (
                <Btn key={t.key} v={tab === t.key ? "primary" : "ghost"} size="sm" onClick={() => setTab(t.key)}>
                  {t.label}
                </Btn>
              ))}
            </div>

            <div className="mt-2">
              {(tab === "mostCalled" || tab === "mostCalling" || tab === "longest") && (
                <Table
                  cols={["函数", "文件:行", "被调用", "调用", "长度（行）", "测试"]}
                  rows={data[tab].map((m) => [
                    <span key="id" className="font-mono text-[11px]">{m.id}</span>,
                    <span key="f" className="font-mono text-[10px]">{m.file}:{m.line}</span>,
                    String(m.fanIn), String(m.callees), String(m.length),
                    <Tag key="t" t={m.covered ? "有测试" : "无测试"} c={m.covered ? "green" : "amber"} dot={false} />,
                  ])}
                />
              )}
              {tab === "mostChanged" && (
                <Table
                  cols={["文件", "改动次数"]}
                  rows={data.mostChanged.map((f) => [
                    <span key="f" className="font-mono text-[11px]">{f.file}</span>, String(f.churn),
                  ])}
                />
              )}
              {tab === "deadCode" && (
                <>
                  <Table
                    cols={["函数", "文件:行"]}
                    rows={data.deadCode.map((m) => [
                      <span key="id" className="font-mono text-[11px]">{m.id}</span>,
                      <span key="f" className="font-mono text-[10px]">{m.file}:{m.line}</span>,
                    ])}
                  />
                  <div className="mt-1 text-[10px] text-ink-400">
                    共 {data.deadCodeTotal} 个；只是「没有找到谁在用它」的线索，框架/反射/配置调用看不到，删除前需人工确认。
                  </div>
                </>
              )}
              {tab === "entry" && (
                <Table
                  cols={["入口函数", "文件:行", "测试"]}
                  rows={data.entryFunctions.map((m) => [
                    <span key="id" className="font-mono text-[11px]">{m.id}</span>,
                    <span key="f" className="font-mono text-[10px]">{m.file}:{m.line}</span>,
                    <Tag key="t" t={m.covered ? "有测试" : "无测试"} c={m.covered ? "green" : "amber"} dot={false} />,
                  ])}
                />
              )}
            </div>
          </>
        )}
        {!data && !loading && repoId && (
          <div className="py-6 text-center text-xs text-ink-400">
            先到
            <button
              onClick={() => navigate(`/project/${projectId}/trace/callgraph?repoId=${encodeURIComponent(repoId)}`)}
              className="mx-1 font-medium text-brand-600 underline-offset-2 hover:underline"
            >
              调用链
            </button>
            页扫描该仓库，再查看热点
          </div>
        )}
      </Card>
    </div>
  );
}