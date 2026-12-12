/** row37 请求性能监控：平台自身接口耗时聚合、慢请求、实时流水。
 *
 * 与「实时性能报告」的区别：那个看 k6 压测跑得怎么样，这个看平台自己慢在哪。
 */
import { useState } from "react";
import { metricsApi } from "@/api";
import type { RequestSlowItem, RequestSummary } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { Btn, Card, Empty, Select, Stat, Table, Tag, Toolbar } from "@/components/ui";

const WINDOWS = ["30m", "1h", "6h", "24h", "7d"];

export function RequestMonitor() {
  const { toast } = useApp();
  const [window, setWindow] = useState("1h");
  const [query, setQuery] = useState("");

  const { data, loading, reload } = useAsync<RequestSummary>(
    () => metricsApi.requestSummary(window), [window],
    {
      window: "1h", windowSeconds: 3600, total: 0, routes: [],
      overall: { p50: 0, p95: 0, p99: 0, avg: 0, errorRate: 0, slowCount: 0, slowThresholdMs: 800 },
    });

  const { data: slow, reload: reloadSlow } = useAsync<RequestSlowItem[]>(
    () => metricsApi.slowRequests(50), [], [] as RequestSlowItem[]);

  const routes = data.routes.filter((r) =>
    !query || r.route.includes(query) || r.method.includes(query));
  // 慢请求明细跟随同一搜索词过滤，避免两张表口径不一致
  const slowList = slow.filter((s) =>
    !query || s.route.includes(query) || s.method.includes(query));
  const overall = data.overall;

  const clear = async () => {
    try {
      const res = await metricsApi.clearRequestMetrics();
      reload();
      reloadSlow();
      toast(`已清空 ${res.cleared} 条采样`);
    } catch (e) { toast(`清空失败：${(e as Error).message}`); }
  };

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-5 gap-4">
        <Stat label="采样请求数" value={data.total} />
        <Stat label="P50" value={`${overall.p50}ms`} />
        <Stat label="P95" value={`${overall.p95}ms`} />
        <Stat label="P99" value={`${overall.p99}ms`} />
        <Stat label="错误率" value={`${overall.errorRate}%`} />
      </div>

      <Card
        title="接口耗时排行"
        extra={
          <div className="flex items-center gap-2">
            <span className="text-[11px] text-ink-400">
              慢请求阈值 {overall.slowThresholdMs}ms · 按 P95 倒序
            </span>
            <Btn v="ghost" size="sm" onClick={() => void clear()}>清空采样</Btn>
          </div>
        }
      >
        <Toolbar
          placeholder="搜索路由或方法"
          onSearch={setQuery}
          filters={
            <Select opts={WINDOWS} value={window}
              onChange={(e) => setWindow(e.target.value)} />
          }
        />
        {routes.length === 0 ? (
          <Empty text={loading ? "加载中…" : `最近 ${window} 内没有接口调用记录`} />
        ) : (
          <Table
            cols={["方法", "路由", "调用次数", "P50", "P95", "P99", "平均", "最慢", "错误率", "慢请求"]}
            rows={routes.map((r) => [
              <Tag key="m" t={r.method} c={r.method === "GET" ? "blue" : "gray"} dot={false} />,
              <code key="r" className="text-[11px]">{r.route}</code>,
              <span key="c" className="tabular-nums">{r.count}</span>,
              <span key="p50" className="tabular-nums">{r.p50}ms</span>,
              <span key="p95" className="tabular-nums font-medium">{r.p95}ms</span>,
              <span key="p99" className="tabular-nums">{r.p99}ms</span>,
              <span key="a" className="tabular-nums text-ink-500">{r.avg}ms</span>,
              <span key="mx" className="tabular-nums text-ink-500">{r.max}ms</span>,
              <span key="e" className="tabular-nums">
                <Tag t={`${r.errorRate}%`} c={r.errorRate > 5 ? "red" : r.errorRate > 0 ? "amber" : "green"} dot={false} />
              </span>,
              <span key="s" className="tabular-nums">{r.slowCount || "—"}</span>,
            ])}
          />
        )}
      </Card>

      <Card
        title="慢请求明细"
        extra={<Btn v="ghost" size="sm" onClick={() => reloadSlow()}>刷新</Btn>}
      >
        {slowList.length === 0 ? (
          <Empty text={query ? `没有匹配「${query}」的慢请求` : `暂无超过 ${overall.slowThresholdMs}ms 的请求`} />
        ) : (
          <Table
            cols={["时间", "方法", "路由", "状态码", "耗时"]}
            rows={slowList.map((s) => [
              <span key="t" className="tabular-nums text-ink-500">{s.at}</span>,
              s.method,
              <code key="r" className="text-[11px]">{s.route}</code>,
              <Tag key="st" t={String(s.status)} c={s.status >= 400 ? "red" : "green"} dot={false} />,
              <span key="ms" className="tabular-nums font-medium">{s.ms}ms</span>,
            ])}
          />
        )}
      </Card>

      <div className="rounded-md bg-ink-50 px-3 py-2 text-[11px] leading-5 text-ink-500">
        采集口径：只统计 <code>/api</code> 下的请求，按路由模板聚合（如
        <code>/api/v1/admin/audits/&#123;audit_id&#125;</code>），因此同一接口不同 ID 会合并成一行。
        探活与静态资源不计入。滚动保留最近 2000 条采样。
      </div>
    </div>
  );
}
