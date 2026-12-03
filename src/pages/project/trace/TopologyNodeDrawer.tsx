import { traceApi } from "@/api";
import type { TopologyNode } from "@/api/trace";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { Btn, Drawer, Empty, Tag } from "@/components/ui";

/** 拓扑节点详情 Drawer：属性 + 一跳上下游（reviewer 可直接确认/驳回待审边） */
export function TopologyNodeDrawer({
  node,
  onClose,
  onChanged,
}: {
  node: TopologyNode | null;
  onClose: () => void;
  onChanged: () => void;
}) {
  const { toast, projectRole, isAdmin } = useApp();
  const { data, reload } = useAsync(
    () => (node ? traceApi.topologyNeighbors(node.id) : Promise.resolve(null)),
    [node?.id], null);

  // 与后端 project_reviewer_scope 对齐：管理员 / 评审者可确认驳回
  const canReview = isAdmin || projectRole === "评审者" || projectRole === "管理员";

  const act = async (linkId: string, action: "confirm" | "reject") => {
    try {
      if (action === "confirm") await traceApi.confirmSystemLink(linkId);
      else await traceApi.rejectSystemLink(linkId, "拓扑图驳回");
      toast(action === "confirm" ? "已确认" : "已驳回");
      reload();
      onChanged();
    } catch (e) {
      toast(e instanceof Error ? e.message : "操作失败");
    }
  };

  const side = (title: string, items: NonNullable<typeof data>["upstream"]) => (
    <div>
      <div className="mb-1.5 text-[11px] font-medium text-ink-500">{title}（{items.length}）</div>
      {items.length === 0 && <Empty text="无" className="py-3" />}
      <div className="space-y-1.5">
        {items.map(({ link, node: other }) => (
          <div key={link.id} className="rounded-lg border border-line px-3 py-2">
            <div className="flex flex-wrap items-center gap-1.5">
              <Tag t={link.linkLabel} c="blue" dot={false} />
              <span className="text-[12px] font-medium text-ink-800">{other.name}</span>
              {link.status !== "confirmed" && <Tag t="待确认" c="amber" dot={false} />}
            </div>
            {(link.contract || link.topic) && (
              <div className="mt-1 font-mono text-[10px] text-ink-500">
                {link.contract}{link.topic ? ` · ${link.topic}` : ""}
              </div>
            )}
            {link.evidence && (
              <div className="mt-0.5 text-[10px] text-ink-400">证据：{link.evidence}</div>
            )}
            {link.note && <div className="mt-0.5 text-[10px] text-ink-400">{link.note}</div>}
            {canReview && link.status === "proposed" && (
              <div className="mt-1.5 flex gap-2">
                <Btn size="sm" onClick={() => void act(link.id, "confirm")}>确认</Btn>
                <Btn size="sm" v="danger" onClick={() => void act(link.id, "reject")}>驳回</Btn>
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );

  return (
    <Drawer open={!!node} title={node ? `${node.kindLabel} · ${node.name}` : ""} onClose={onClose}>
      {node && (
        <div className="space-y-4">
          <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-[12px]">
            <div><dt className="text-ink-400">负责人</dt><dd className="text-ink-800">{node.owner || "—"}</dd></div>
            <div><dt className="text-ink-400">来源</dt><dd className="text-ink-800">{node.source}</dd></div>
            <div><dt className="text-ink-400">仓库</dt><dd className="text-ink-800">{node.repo || "—"}</dd></div>
            <div><dt className="text-ink-400">模块</dt><dd className="font-mono text-[11px] text-ink-800">{node.module || "—"}</dd></div>
            <div><dt className="text-ink-400">接口数</dt><dd className="text-ink-800">{node.stats?.apiCount ?? 0}</dd></div>
            <div><dt className="text-ink-400">关联表数</dt><dd className="text-ink-800">{node.stats?.tableCount ?? 0}</dd></div>
          </dl>
          {node.description && (
            <div className="rounded-lg bg-ink-50 px-3 py-2 text-[11px] text-ink-600">{node.description}</div>
          )}
          {data && side("上游（谁依赖我）", data.upstream)}
          {data && side("下游（我依赖谁）", data.downstream)}
        </div>
      )}
    </Drawer>
  );
}
