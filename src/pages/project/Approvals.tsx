import { useState } from "react";
import { approvalsApi, type Approval } from "@/api/approvals";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { Btn, Card, Empty, Field, Modal, Select, Stat, Table, Tag, Textarea } from "@/components/ui";

const STATUSES = ["全部状态", "待审批", "已通过", "已驳回", "已消费"];
const TONE: Record<string, "amber" | "blue" | "gray" | "green"> = {
  待审批: "amber", 已通过: "blue", 已驳回: "gray", 已消费: "green",
};

/** 待审批（批次 5）：AI 写操作经人工通过后才执行 */
export function Approvals() {
  const [status, setStatus] = useState("全部状态");
  const { data, reload } = useAsync(
    () => approvalsApi.list(status === "全部状态" ? undefined : status),
    [status],
    [] as Approval[],
  );
  const { toast } = useApp();
  const [rejecting, setRejecting] = useState<Approval | null>(null);
  const [reason, setReason] = useState("");

  const act = async (fn: () => Promise<unknown>, okText: string) => {
    try {
      await fn();
      reload();
      toast(okText);
    } catch (e) {
      toast(e instanceof Error ? e.message : "操作失败");
    }
  };

  const pending = data.filter((d) => d.status === "待审批").length;

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-4 gap-4">
        <Stat label="待审批" value={pending} tip="口径：AI 写工具调用被拦截后生成的审批项数量；通过并执行后写操作才真正生效。" />
        <Stat label="已通过" value={data.filter((d) => d.status === "已通过").length} tip="口径：已人工通过、等待执行的审批项。" />
        <Stat label="已消费" value={data.filter((d) => d.status === "已消费").length} tip="口径：已执行完成并写入数据的审批项。" />
        <Stat label="已驳回" value={data.filter((d) => d.status === "已驳回").length} tip="口径：被人工驳回的审批项（驳回须填理由），不会执行。" />
      </div>

      <Card title="待审批队列" extra={<Select opts={STATUSES} value={status} onChange={(e) => setStatus(e.target.value)} />}>
        {data.length === 0 ? (
          <Empty
            title="暂无审批项"
            description="AI 助手调用写操作工具（如创建缺陷草稿、流转状态）时会先进入这里，人工通过后才真正执行。"
          />
        ) : (
          <Table
            cols={["时间", "操作类型", "参数摘要", "发起者", "状态", "处理人", "操作"]}
            rows={data.map((a) => [
              a.createdAt,
              <code key="t" className="text-[11px]">{a.toolName}</code>,
              <span key="s" className="text-[11px] text-ink-600" title={a.summary}>{a.summary}</span>,
              a.operator,
              <Tag key="st" t={a.status} c={TONE[a.status] ?? "gray"} dot={false} />,
              a.reviewedBy || "—",
            ])}
            actions={(i) => {
              const a = data[i];
              if (a.status === "待审批") {
                return (
                  <>
                    <Btn size="sm" onClick={() => void act(() => approvalsApi.approve(a.id), "已通过")}>通过</Btn>
                    <Btn v="ghost" size="sm" onClick={() => { setRejecting(a); setReason(""); }}>驳回</Btn>
                  </>
                );
              }
              if (a.status === "已通过") {
                return <Btn size="sm" onClick={() => void act(() => approvalsApi.execute(a.id), "已执行并消费")}>执行</Btn>;
              }
              return <span className="text-[11px] text-ink-400">{a.rejectReason || "—"}</span>;
            }}
          />
        )}
      </Card>

      <Modal open={!!rejecting} title={`驳回审批 · ${rejecting?.toolName ?? ""}`} onClose={() => setRejecting(null)}
        footer={<>
          <Btn v="ghost" onClick={() => setRejecting(null)}>取消</Btn>
          <Btn v="danger" onClick={() => {
            if (!reason.trim()) { toast("请填写驳回理由"); return; }
            if (rejecting) void act(() => approvalsApi.reject(rejecting.id, reason), "已驳回");
            setRejecting(null);
          }}>驳回</Btn>
        </>}>
        <Field label="驳回理由（必填）">
          <Textarea className="w-full h-24" value={reason} onChange={(e) => setReason(e.target.value)} autoFocus />
        </Field>
      </Modal>
    </div>
  );
}
