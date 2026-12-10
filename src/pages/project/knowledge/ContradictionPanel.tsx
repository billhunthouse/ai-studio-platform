import { useState } from "react";
import { knowledgeApi } from "@/api";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { Btn, Card, Empty, Field, Select, Stat, Table, Tag } from "@/components/ui";

interface Conflict {
  id: string;
  kind: string;
  reason: string;
  status: "待确认" | "已确认" | "已忽略";
  similarity: number;
  handledBy?: string;
  left: { doc: string; chunkIndex: number; content: string };
  right: { doc: string; chunkIndex: number; content: string };
}

const KIND_TONE: Record<string, "red" | "amber" | "gray"> = {
  数值冲突: "red", 结论对立: "amber", 疑似重复: "gray",
};

/** 矛盾检测（批次 6）：规则检测找出知识库内互相冲突的片段对 */
export function ContradictionPanel({ kbs }: { kbs: { id: string; name: string }[] }) {
  const [kbId, setKbId] = useState(kbs[0]?.id ?? "");
  const [status, setStatus] = useState("待确认");
  const { data, reload } = useAsync(
    () => knowledgeApi.contradictions({ kbId, status: status === "全部" ? undefined : status }),
    [kbId, status],
    [] as Conflict[],
  );
  const { toast } = useApp();
  const [running, setRunning] = useState(false);

  const detect = async () => {
    if (!kbId) { toast("请先选择知识库"); return; }
    setRunning(true);
    try {
      await knowledgeApi.runContradiction(kbId);
      toast("检测任务已提交，进度见右下角任务悬浮窗");
      // 后台任务：稍后刷新
      window.setTimeout(() => reload(), 3000);
    } catch (e) {
      toast(e instanceof Error ? e.message : "提交失败");
    } finally {
      setRunning(false);
    }
  };

  const handle = async (id: string, action: "confirm" | "ignore") => {
    await knowledgeApi.handleConflict(id, action);
    reload();
    toast(action === "confirm" ? "已标记为真矛盾（请修订文档）" : "已忽略，后续检测不再提示");
  };

  const pending = data.filter((d) => d.status === "待确认").length;

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-4 gap-4">
        <Stat label="待确认" value={pending} tip="口径：检测出且尚未处理的冲突片段对数量。" />
        <Stat label="数值冲突" value={data.filter((d) => d.kind === "数值冲突").length} tip="口径：同一主题出现不同上下限数值的片段对（如「最多 3 张」vs「最多 5 张」）。" />
        <Stat label="结论对立" value={data.filter((d) => d.kind === "结论对立").length} tip="口径：同一主题出现相反表述的片段对（如 允许/禁止、支持/不支持）。" />
        <Stat label="疑似重复" value={data.filter((d) => d.kind === "疑似重复").length} tip="口径：内容高度相似的两段（重复而非矛盾，同样建议清理）。" />
      </div>

      <Card
        title="矛盾检测"
        extra={
          <div className="flex items-center gap-2">
            <Select opts={kbs.map((k) => ({ label: k.name, value: k.id }))} value={kbId} onChange={(e) => setKbId(e.target.value)} aria-label="选择知识库" />
            <Select opts={["待确认", "已确认", "已忽略", "全部"]} value={status} onChange={(e) => setStatus(e.target.value)} aria-label="状态筛选" />
            <Btn size="sm" loading={running} onClick={() => void detect()}>开始检测</Btn>
          </div>
        }
      >
        <div className="mb-3 text-[11px] text-ink-500">
          规则检测：数值上下限冲突、结论对立、高相似重复；不修改文档，只提醒人工确认。
        </div>
        {data.length === 0 ? (
          <Empty
            title={status === "待确认" ? "没有待确认的冲突" : "没有符合条件的冲突"}
            description="点「开始检测」扫描所选知识库的切片；检测在后台执行，进度见右下角任务悬浮窗。"
          />
        ) : (
          <Table
            cols={["类型", "文档 A", "文档 B", "冲突说明", "状态", "操作"]}
            rows={data.map((c) => [
              <Tag key="k" t={c.kind} c={KIND_TONE[c.kind] ?? "gray"} dot={false} />,
              <span key="l" className="text-[11px] text-ink-600" title={c.left.content}>{c.left.doc} · 段 {c.left.chunkIndex}</span>,
              <span key="r" className="text-[11px] text-ink-600" title={c.right.content}>{c.right.doc} · 段 {c.right.chunkIndex}</span>,
              <span key="s" className="text-[11px] text-ink-500">{c.reason || `相似度 ${c.similarity}`}</span>,
              c.status,
              c.handledBy ? `${c.handledBy}` : "",
            ])}
            actions={(i) => data[i].status === "待确认" ? (
              <>
                <Btn size="sm" onClick={() => void handle(data[i].id, "confirm")}>真矛盾</Btn>
                <Btn v="ghost" size="sm" onClick={() => void handle(data[i].id, "ignore")}>忽略</Btn>
              </>
            ) : <span className="text-[11px] text-ink-400">已处理</span>}
          />
        )}
      </Card>

      {data.filter((c) => c.status === "待确认").slice(0, 3).map((c) => (
        <Card key={c.id} title={`冲突详情 · ${c.kind}`}>
          <div className="grid grid-cols-2 gap-3 text-[11px]">
            <div className="rounded-lg border border-rose-100 bg-rose-50/40 p-2">
              <div className="mb-1 font-medium text-ink-700">{c.left.doc} · 段 {c.left.chunkIndex}</div>
              <div className="leading-5 text-ink-600">{c.left.content}</div>
            </div>
            <div className="rounded-lg border border-sky-100 bg-sky-50/40 p-2">
              <div className="mb-1 font-medium text-ink-700">{c.right.doc} · 段 {c.right.chunkIndex}</div>
              <div className="leading-5 text-ink-600">{c.right.content}</div>
            </div>
          </div>
        </Card>
      ))}
    </div>
  );
}
