import { useState } from "react";
import { traceApi } from "@/api";
import type { TopologyImportStats, TopologyNode } from "@/api/trace";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { downloadText } from "@/lib/download";
import { Btn, Card, Empty, Field, Modal, Stat, Table, Tag, Textarea } from "@/components/ui";
import { TopologyCanvas } from "./TopologyCanvas";
import { TopologyNodeDrawer } from "./TopologyNodeDrawer";
import { TopologyRegisterModal } from "./TopologyRegisterModal";

/** 系统拓扑：系统/微服务/前端应用/网关间的拓扑关系（知识图谱第二层） */
export function TopologyPage() {
  const { projectId, toast } = useApp();
  const [selected, setSelected] = useState<TopologyNode | null>(null);
  const [registerOpen, setRegisterOpen] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const [importOpen, setImportOpen] = useState(false);
  const [manifestText, setManifestText] = useState("");
  const [preview, setPreview] = useState<TopologyImportStats | null>(null);
  const [importing, setImporting] = useState(false);
  const { data: readiness } = useAsync(
    () => traceApi.topologyReadiness().catch(() => null), [projectId], null);

  const { data: graph, reload: reloadGraph, error: graphError, loading: graphLoading } = useAsync(
    () => traceApi.topology(), [projectId],
    { nodes: [], links: [], stats: { nodes: 0, links: 0, byKind: {}, byLinkType: {}, pendingLinks: 0 } });
  const { data: lineage } = useAsync(
    () => traceApi.dataLineage().catch(() => null), [projectId], null);

  const sync = async () => {
    setSyncing(true);
    try {
      const r = await traceApi.topologySync();
      toast(`同步完成：新增节点 ${r.nodes}、边 ${r.links}、跳过 ${r.skipped}（幂等，已有不重复）`);
      reloadGraph();
    } catch (e) {
      toast(e instanceof Error ? e.message : "同步失败");
    } finally {
      setSyncing(false);
    }
  };

  const stats = graph.stats;
  /** 读取失败时不能用 0 冒充真实统计。 */
  const value = (n: number) => (graphError ? "—" : n);

  const exportTopology = async () => {
    try {
      const manifest = await traceApi.topologyExport();
      downloadText(`${projectId}-topology.json`, JSON.stringify(manifest, null, 2), "application/json");
      toast(`已导出 ${manifest.nodes.length} 个节点、${manifest.links.length} 条边`);
    } catch (e) {
      toast(e instanceof Error ? e.message : "导出失败");
    }
  };

  const parseManifest = () => {
    try {
      return JSON.parse(manifestText);
    } catch {
      throw new Error("清单不是合法 JSON");
    }
  };

  const dryRunImport = async () => {
    setImporting(true);
    try {
      const manifest = parseManifest();
      const result = await traceApi.topologyImport({ manifest, dryRun: true });
      setPreview(result);
      toast(`预检通过：将新增 ${result.nodesCreated} 个节点、${result.linksCreated} 条边`);
    } catch (e) {
      toast(e instanceof Error ? e.message : "预检失败");
    } finally {
      setImporting(false);
    }
  };

  const confirmImport = async () => {
    setImporting(true);
    try {
      const manifest = parseManifest();
      const result = await traceApi.topologyImport({ manifest });
      toast(`导入完成：新增 ${result.nodesCreated} 个节点、${result.linksCreated} 条边（默认待确认）`);
      setImportOpen(false);
      setManifestText("");
      setPreview(null);
      reloadGraph();
    } catch (e) {
      toast(e instanceof Error ? e.message : "导入失败");
    } finally {
      setImporting(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
        <Stat label="拓扑节点" value={value(stats.nodes)} />
        <Stat label="微服务" value={value(stats.byKind["microservice"] ?? 0)} />
        <Stat label="前端应用" value={value(stats.byKind["frontend_app"] ?? 0)} />
        <Stat label="拓扑边" value={value(stats.links)} />
        <Stat label="待确认边" value={value(stats.pendingLinks)} up={stats.pendingLinks === 0} />
      </div>

      <Card title="系统拓扑图"
        extra={<div className="flex items-center gap-2">
          {readiness && !readiness.ready && <Tag t="Schema 未就绪" c="red" dot={false} />}
          <span className="text-[10px] text-ink-400">虚线 = 待确认 · 点击节点看上下游</span>
          <Btn v="secondary" size="sm" onClick={() => void exportTopology()}>导出拓扑</Btn>
          <Btn v="secondary" size="sm" onClick={() => setImportOpen(true)}>导入拓扑</Btn>
          <Btn v="secondary" size="sm" loading={syncing} onClick={() => void sync()}>从已扫描数据构建拓扑</Btn>
          <Btn size="sm" onClick={() => setRegisterOpen(true)}>登记边</Btn>
        </div>}>
        {graphError ? (
          <div role="alert" className="rounded-lg border border-rose-100 bg-rose-50/60 p-4 text-xs text-rose-700">
            <div className="font-medium">拓扑数据加载失败：{graphError}</div>
            <div className="mt-1 text-[11px] text-ink-500">
              常见原因：数据库缺少 trace_systems / trace_system_links 表（未执行 Alembic 迁移），或当前项目无权限。
            </div>
            <Btn v="secondary" size="sm" className="mt-3" onClick={() => reloadGraph()}>重试</Btn>
          </div>
        ) : graphLoading && graph.nodes.length === 0 ? (
          <div className="p-10 text-center text-xs text-ink-400">正在加载拓扑…</div>
        ) : graph.nodes.length === 0 ? (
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
            cols={["数据表", "库", "Schema", "读写服务", "范围"]}
            rows={lineage.items.map((i) => [
              <span key="t" className="font-mono text-[11px]">{i.table}</span>,
              i.database,
              i.schema || "-",
              i.services.map((s) => `${s.service}（${s.apiCount} 接口）`).join("、"),
              <Tag key="c" t={i.crossService ? "跨服务" : "单服务"} c={i.crossService ? "amber" : "gray"} dot={false} />,
            ])}
          />
        ) : (
          <Empty text="暂无读写数据表：代码扫描确认 READS_WRITES 关系后会出现在这里" />
        )}
        {lineage && (
          <div className="mt-2 text-[10px] text-ink-400">
            共 {lineage.stats.tables} 张表有读写记录，其中 {lineage.stats.crossServiceTables} 张被多个服务读写。
          </div>
        )}
      </Card>

      <TopologyNodeDrawer node={selected} onClose={() => setSelected(null)} onChanged={reloadGraph} />
      <TopologyRegisterModal open={registerOpen} nodes={graph.nodes}
        onClose={() => setRegisterOpen(false)} onRegistered={reloadGraph} />

      <Modal open={importOpen} title="导入拓扑清单" width="max-w-2xl"
        onClose={() => { setImportOpen(false); setPreview(null); }}
        footer={<>
          <Btn v="ghost" onClick={() => { setImportOpen(false); setPreview(null); }}>取消</Btn>
          <Btn v="secondary" loading={importing} onClick={() => void dryRunImport()}>预检</Btn>
          <Btn loading={importing} disabled={!preview} onClick={() => void confirmImport()}>确认导入</Btn>
        </>}>
        <div className="space-y-3">
          <Field label="清单 JSON" hint="version=1；导入的节点按 类型+名称 幂等合并，边默认进入待确认">
            <Textarea rows={12} className="w-full font-mono text-[11px]"
              placeholder={`{\n  "version": 1,\n  "nodes": [{"kind": "microservice", "name": "order-service"}],\n  "links": []\n}`}
              value={manifestText}
              onChange={(e) => { setManifestText(e.target.value); setPreview(null); }} />
          </Field>
          {preview && (
            <div className="rounded-lg border border-line bg-ink-50/60 px-3 py-2 text-[11px] text-ink-600">
              预检：新增节点 {preview.nodesCreated}（已存在 {preview.nodesSkipped}）、
              新增边 {preview.linksCreated}（已存在 {preview.linksSkipped}）
            </div>
          )}
        </div>
      </Modal>
    </div>
  );
}
