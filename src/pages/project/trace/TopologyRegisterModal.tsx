import { useState } from "react";
import { traceApi } from "@/api";
import type { TopologyNode } from "@/api/trace";
import { useApp } from "@/store/app";
import { Btn, Field, Input, Modal, Select } from "@/components/ui";

const LINK_TYPES = [
  { value: "http_call", label: "HTTP 调用" },
  { value: "rpc", label: "RPC 契约（Dubbo/Feign）" },
  { value: "mq_pub", label: "MQ 发布" },
  { value: "mq_sub", label: "MQ 订阅" },
  { value: "event", label: "事件总线" },
  { value: "gateway_route", label: "网关路由" },
  { value: "config_key", label: "配置中心 Key" },
  { value: "cross_db_read", label: "跨服务读表" },
];

/** 登记拓扑边（进 proposed，待审核确认后进入拓扑图） */
export function TopologyRegisterModal({
  open,
  nodes,
  onClose,
  onRegistered,
}: {
  open: boolean;
  nodes: TopologyNode[];
  onClose: () => void;
  onRegistered: () => void;
}) {
  const { toast } = useApp();
  const [srcId, setSrcId] = useState("");
  const [dstId, setDstId] = useState("");
  const [linkType, setLinkType] = useState("http_call");
  const [contract, setContract] = useState("");
  const [topic, setTopic] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);

  const names = nodes.map((n) => `${n.kindLabel} · ${n.name}`);
  const pick = (label: string) => nodes[names.indexOf(label)]?.id ?? "";

  const submit = async () => {
    if (!srcId || !dstId) { toast("请选择上下游节点"); return; }
    if (srcId === dstId) { toast("不允许自环边"); return; }
    setBusy(true);
    try {
      const r = await traceApi.registerSystemLink({
        srcId, dstId, linkType,
        contract: contract.trim(), topic: topic.trim(), note: note.trim(),
      });
      toast(r.message || "已登记，待审核确认");
      onRegistered();
      onClose();
      setContract(""); setTopic(""); setNote("");
    } catch (e) {
      toast(e instanceof Error ? e.message : "登记失败");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal open={open} title="登记拓扑边（RPC / MQ / 网关 / 配置 Key）" onClose={onClose}
      footer={<><Btn v="ghost" onClick={onClose}>取消</Btn><Btn loading={busy} onClick={() => void submit()}>提交审核</Btn></>}>
      <div className="space-y-3">
        <div className="rounded-lg bg-ink-50 px-3 py-2 text-[11px] leading-5 text-ink-500">
          扫描器只能提取代码内的硬证据；RPC 契约、消息队列 Topic、网关路由、配置中心 Key
          等运行时协议请在此登记，确认后进入拓扑图与变更影响分析。
        </div>
        <div className="grid grid-cols-2 gap-3">
          <Field label="上游节点（调用方/发布方）">
            <Select className="w-full" opts={["", ...names]} value={names[nodes.findIndex((n) => n.id === srcId)] ?? ""}
              onChange={(e) => setSrcId(pick(e.target.value))} />
          </Field>
          <Field label="下游节点（被调方/订阅方）">
            <Select className="w-full" opts={["", ...names]} value={names[nodes.findIndex((n) => n.id === dstId)] ?? ""}
              onChange={(e) => setDstId(pick(e.target.value))} />
          </Field>
        </div>
        <Field label="关联类型">
          <Select className="w-full" opts={LINK_TYPES.map((t) => t.label)}
            value={LINK_TYPES.find((t) => t.value === linkType)?.label ?? ""}
            onChange={(e) => setLinkType(LINK_TYPES.find((t) => t.label === e.target.value)?.value ?? "http_call")} />
        </Field>
        <Field label="契约摘要" hint="如 POST /api/orders、com.xxx.OrderApi、maven:shang-commerce-api">
          <Input className="w-full font-mono" value={contract} onChange={(e) => setContract(e.target.value)} />
        </Field>
        {(linkType.startsWith("mq") || linkType === "event" || linkType === "config_key") && (
          <Field label={linkType === "config_key" ? "配置 Key" : "Topic / 事件名"}>
            <Input className="w-full font-mono" value={topic} onChange={(e) => setTopic(e.target.value)}
              placeholder={linkType === "config_key" ? "order.timeout.minutes" : "order.created"} />
          </Field>
        )}
        <Field label="备注">
          <Input className="w-full" value={note} onChange={(e) => setNote(e.target.value)} />
        </Field>
      </div>
    </Modal>
  );
}
