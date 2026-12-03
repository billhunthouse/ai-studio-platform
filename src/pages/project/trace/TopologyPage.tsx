import { useState } from "react";
import { traceApi } from "@/api";
import type { TopologyNode } from "@/api/trace";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { Btn, Card, Empty, Stat, Table, Tag } from "@/components/ui";
import { TopologyCanvas } from "./TopologyCanvas";
import { TopologyNodeDrawer } from "./TopologyNodeDrawer";
import { TopologyRegisterModal } from "./TopologyRegisterModal";

/** 系统拓扑：系统/微服务/前端应用/网关间的拓扑关系（知识图谱第二层） */
export function TopologyPage() {
  const { projectId, toast } = useApp();
  const [selected, setSelected] = useState<TopologyNode | null>(null);
  const [registerOpen, setRegisterOpen] = useState(false);
  const [syncing, setSyncing] = useState(false);

  const { data: graph, reload: reloadGraph } = useAsync(
    () => traceApi.topology(), [projectId],
    { nodes: [], links: [], stats: { nodes: 0, links: 0, byKind: {}, byLinkType: {}, pendingLinks: 0 } });
  const { data: lineage } = useAsync(
    () => traceApi.dataLineage().catch(() => null), [projectId], null);

  const sync = async () => {
    setSyncing(true);
    try {
      const r = await traceApi.topologySync();
      toast(`同步完成：新增节点 ${r.nodes}、边 ${r.links}（幂等，已有不重复）`);
      reloadGraph();
    } catch (e) {
      toast(e instanceof Error ? e.message : "同步失败");
    } finally {
      setSyncing(false);
    }
  };

  const stats = graph.stats;

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
        <Stat label="拓扑节点" value={stats.nodes} />
        <Stat label="微服务" value={stats.byKind["microservice"] ?? 0} />
        <Stat label="前端应用" value={stats.byKind["frontend_app"] ?? 0} />
        <Stat label="拓扑边" value={stats.links} />
        <Stat label="待确认边" value={stats.pendingLinks} up={stats.pendingLinks === 0} />
      </div>

      <Card title="系统拓扑图"
        extra={<div className="flex items-center gap-2">
          <span className="text-[10px] text-ink-400">虚线 = 待确认 · 点击节点看上下游</span>
          <Btn v="secondary" size="sm" loading={syncing} onClick={() => void sync()}>从已扫描数据构建拓扑</Btn>
          <Btn size="sm" onClick={() => setRegisterOpen(true)}>登记边</Btn>
        </div>}>
        {graph.nodes.length === 0 ? (
          <Empty text="暂无拓扑节点：先在「仓库接入」克隆仓库并重跑代码扫描，或点「从已扫描数据构建拓扑」从现有数据推导"
            action={<Btn size="sm" loading={syncing} onClick={() => void sync()}>从已扫描数据构建拓扑</Btn>} />
        ) : (
          <TopologyCanvas graph={graph} selected={selected?.id ?? ""} onSelect={setSelected} />
        )}
        {/* 边类型图例 */}
        {graph.links.length > 0 && (
          <div className="mt-3 flex flex-wrap gap-2 border-t border-ink-100 pt-3">
            {Object.entries(stats.byLinkType).map(([t, n]) => (
              <Tag key={t} dot={false} t={`${{ http_call: "HTTP 调用", rpc: "RPC 契约", mq_pub: "MQ 发布", mq_sub: "MQ 订阅", event: "事件", gateway_route: "网关路由", config_key: "配置 Key", cross_db_read: "跨服务读表" }[t] ?? t} ${n}`} c="gray" />
            ))}
          </div>
        )}
      </Card>

      {/* 跨服务表血缘 */}
      <Card title="跨服务数据表血缘"
        extra={<span className="text-[10px] text-ink-400">同一张表被多个服务读写 = 跨服务血缘</span>}>
        {lineage && lineage.items.length > 0 ? (
          <Table
            cols={["数据表", "库", "读写服务", "跨服务"]}
            rows={lineage.items.filter((i) => i.crossService).map((i) => [
              <span key="t" className="font-mono text-[11px]">{i.table}</span>,
              i.database,
              i.services.map((s) => `${s.service}（${s.apiCount} 接口）`).join("、"),
              <Tag key="c" t="跨服务" c="amber" dot={false} />,
            ])}
          />
        ) : (
          <Empty text="暂无跨服务读写的数据表：同一张表被多个服务的接口读写时会出现在这里（单体归属清晰的项目为空属正常）" />
        )}
        {lineage && lineage.stats.crossServiceTables > 0 && (
          <div className="mt-2 text-[10px] text-ink-400">
            共 {lineage.stats.tables} 张表有读写记录，其中 {lineage.stats.crossServiceTables} 张跨服务。
          </div>
        )}
      </Card>

      <TopologyNodeDrawer node={selected} onClose={() => setSelected(null)} onChanged={reloadGraph} />
      <TopologyRegisterModal open={registerOpen} nodes={graph.nodes}
        onClose={() => setRegisterOpen(false)} onRegistered={reloadGraph} />
    </div>
  );
}
