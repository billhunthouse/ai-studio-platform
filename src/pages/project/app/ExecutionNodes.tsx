import { useState } from "react";
import { appAutoApi } from "@/api";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { confirmDelete } from "@/lib/confirm";
import { Btn, Card, Empty, Input, Table, Tag } from "@/components/ui";

type Node = Awaited<ReturnType<typeof appAutoApi.nodes>>[number];

/** 执行节点（批次 5）：拉模式节点列表、能力、优先级（负数=兜底）与删除 */
export function ExecutionNodes() {
  const { data: nodes, reload } = useAsync(() => appAutoApi.nodes(), [], [] as Node[]);
  const { toast } = useApp();
  const [editing, setEditing] = useState<string | null>(null);
  const [draft, setDraft] = useState("");

  const savePriority = async (id: string) => {
    const value = Number(draft);
    if (!Number.isInteger(value)) { toast("优先级需为整数"); return; }
    await appAutoApi.setNodePriority(id, value);
    setEditing(null);
    reload();
    toast("优先级已更新");
  };

  return (
    <Card
      title="执行节点"
      extra={<span className="text-[11px] text-ink-400">节点主动外连平台，内网可用；优先级大的先接单，负数=兜底（仅无其他在线节点时接手）</span>}
    >
      {nodes.length === 0 ? (
        <Empty
          title="暂无执行节点"
          description="在你的电脑上运行本地助手并用接入码配对，节点会出现在这里；设备挂在节点下自动可见。"
          actionText="生成接入码"
          onAction={() => document.getElementById("pair-assistant-btn")?.click()}
        />
      ) : (
        <Table
          cols={["节点", "平台 / 系统", "能力", "状态", "优先级", "关联设备", "最近心跳", "操作"]}
          rows={nodes.map((n) => [
            n.name,
            `${n.platform} · ${n.os || "—"}`,
            n.capabilities.length ? n.capabilities.join("、") : "—",
            <Tag key="s" t={n.status} c={n.status === "在线" ? "green" : "gray"} dot={false} />,
            editing === n.id ? (
              <span key="p" className="flex items-center gap-1">
                <Input className="h-7 w-20 text-[12px]" value={draft} onChange={(e) => setDraft(e.target.value)} />
                <Btn size="sm" onClick={() => void savePriority(n.id)}>保存</Btn>
              </span>
            ) : (
              <span key="p" className="inline-flex items-center gap-1">
                {n.priority}
                {n.priority < 0 && <Tag t="兜底" c="amber" dot={false} />}
                <Btn v="ghost" size="sm" onClick={() => { setEditing(n.id); setDraft(String(n.priority)); }}>改</Btn>
              </span>
            ),
            String(n.deviceCount),
            n.lastHeartbeat || "—",
          ])}
          actions={(i) => (
            <Btn v="danger" size="sm" onClick={async () => {
              if (!confirmDelete(nodes[i].name)) return;
              await appAutoApi.deleteNode(nodes[i].id);
              reload();
              toast("节点已删除，其关联设备一并移除");
            }}>删除</Btn>
          )}
        />
      )}
    </Card>
  );
}
