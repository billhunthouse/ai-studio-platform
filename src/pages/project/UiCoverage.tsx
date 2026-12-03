import { useState } from "react";
import { webuiApi, type FeCoverageRun } from "@/api/webui";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { Btn, Card, Empty, Input, Tag, Textarea } from "@/components/ui";

/** 前端代码覆盖率：按路由采集浏览器 JS 覆盖（CDP），展示每次采集与逐文件明细 */
export function UiCoverage() {
  const { toast } = useApp();
  const [baseUrl, setBaseUrl] = useState("http://127.0.0.1:5174");
  const [routes, setRoutes] = useState("/cart\n/checkout");
  const [busy, setBusy] = useState(false);
  const [expanded, setExpanded] = useState<string>("");
  const { data, reload } = useAsync(() => webuiApi.feCoverageRuns().catch(() => null), [], null);

  const start = async () => {
    setBusy(true);
    try {
      const list = routes.split("\n").map((s) => s.trim()).filter(Boolean);
      const r = await webuiApi.feCoverageStart({ baseUrl, routes: list });
      toast(r.message);
      // 采集在后台线程，稍等后刷新
      setTimeout(() => void reload(), 6000);
    } catch (e) {
      toast(e instanceof Error ? e.message : "启动失败");
    } finally {
      setBusy(false);
    }
  };

  const pctTone = (pct: number) => (pct >= 70 ? "green" : pct >= 40 ? "amber" : "red") as "green" | "amber" | "red";

  return (
    <div className="space-y-4">
      <Card title="采集前端覆盖率"
        extra={<span className="text-[10px] text-ink-400">
          按已加载脚本统计（Vite dev server 下 /src/** 即源码）；懒加载路由未访问不计入 · 结论用于趋势对比
        </span>}>
        <div className="grid gap-3 md:grid-cols-[320px_minmax(0,1fr)_auto]">
          <label className="block">
            <div className="mb-1 text-[11px] text-ink-500">前端地址</div>
            <Input className="w-full font-mono text-[11px]" value={baseUrl} onChange={(e) => setBaseUrl(e.target.value)} />
            <div className="mt-1 text-[10px] text-ink-400">C 端 5174 · 管理端 5173</div>
          </label>
          <label className="block">
            <div className="mb-1 text-[11px] text-ink-500">页面路由（每行一条，最多 10 条）</div>
            <Textarea className="h-[58px] w-full font-mono text-[11px]" value={routes}
              onChange={(e) => setRoutes(e.target.value)} placeholder={"/cart\n/checkout"} />
            <div className="mt-1 text-[10px] text-ink-400">留空则自动取页面实体里同端口的 3 个代表性路由</div>
          </label>
          <div className="flex items-end">
            <Btn loading={busy} onClick={() => void start()}>开始采集</Btn>
          </div>
        </div>
      </Card>

      <Card title="采集历史" extra={<span className="text-[10px] text-ink-400">{data?.runs ?? 0} 次</span>}>
        {!data?.items?.length ? (
          <Empty text="尚无采集记录：填写路由后点「开始采集」" />
        ) : (
          <div className="space-y-2">
            {data.items.map((run: FeCoverageRun) => (
              <div key={run.id} className="rounded-lg border border-line">
                <button className="flex w-full items-center gap-3 px-3 py-2 text-left"
                  onClick={() => setExpanded(expanded === run.id ? "" : run.id)}>
                  <span className="font-mono text-[10px] text-ink-400">{run.id}</span>
                  <span className="text-[11px] text-ink-600">{run.at}</span>
                  <span className="font-mono text-[10px] text-ink-400">{run.baseUrl}</span>
                  {run.error
                    ? <Tag t="采集中断" c="red" dot={false} />
                    : <Tag t={`平均 ${run.summary.avgPct}%`} c={pctTone(run.summary.avgPct)} dot={false} />}
                  <span className="ml-auto text-[10px] text-ink-400">
                    {run.summary.pages} 页面 · {run.summary.files} 文件 · {run.summary.coveredFiles} 个有命中
                  </span>
                </button>
                {expanded === run.id && (
                  <div className="border-t border-ink-100 px-3 py-2">
                    {run.error && <div className="mb-2 text-[10px] text-rose-600">{run.error}</div>}
                    <div className="grid gap-3 md:grid-cols-2">
                      <div>
                        <div className="mb-1 text-[10px] font-medium text-ink-500">按页面</div>
                        {run.pages.map((p) => (
                          <div key={p.route} className="flex items-center gap-2 py-0.5 text-[11px]">
                            <span className="w-24 shrink-0 truncate font-mono text-[10px] text-ink-600">{p.route}</span>
                            <div className="h-1.5 flex-1 overflow-hidden rounded bg-ink-100">
                              <div className="h-full rounded bg-brand-500" style={{ width: `${p.pct}%` }} />
                            </div>
                            <span className="w-10 text-right tabular-nums text-[10px] text-ink-500">{p.pct}%</span>
                          </div>
                        ))}
                      </div>
                      <div>
                        <div className="mb-1 text-[10px] font-medium text-ink-500">按文件（低覆盖在前）</div>
                        <div className="max-h-40 overflow-auto">
                          {run.files.slice(0, 30).map((f) => (
                            <div key={f.file} className="flex items-center gap-2 py-0.5 text-[11px]">
                              <span className="min-w-0 flex-1 truncate font-mono text-[10px] text-ink-600" title={f.file}>{f.file}</span>
                              <div className="h-1.5 w-24 overflow-hidden rounded bg-ink-100">
                                <div className="h-full rounded bg-brand-500" style={{ width: `${f.pct}%` }} />
                              </div>
                              <span className="w-10 text-right tabular-nums text-[10px] text-ink-500">{f.pct}%</span>
                            </div>
                          ))}
                        </div>
                      </div>
                    </div>
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </Card>
    </div>
  );
}
