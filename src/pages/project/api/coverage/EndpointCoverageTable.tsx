import { useMemo, useState } from "react";
import type { CoverageEndpoint } from "@/api/types";
import { Btn, Card, Input, Select, Table, Tag } from "@/components/ui";

const STATUS_COLOR = (status: string) => /已覆盖/.test(status) ? "green" : /部分/.test(status) ? "blue" : /未覆盖/.test(status) ? "red" : /未采集|未绑定|尚未/.test(status) ? "amber" : "gray";

/** 接口维度覆盖率：服务筛选、只看未覆盖、调用链入口。 */
export function EndpointCoverageTable({ endpoints, onChain }: {
  endpoints: CoverageEndpoint[];
  onChain: (endpoint: CoverageEndpoint) => void;
}) {
  const [service, setService] = useState("全部服务");
  const [uncovered, setUncovered] = useState(false);
  const [expanded, setExpanded] = useState<string>("");
  const services = Array.from(new Set(endpoints.map((item) => item.service).filter(Boolean)));
  const list = useMemo(() => endpoints.filter((item) => {
    if (service !== "全部服务" && item.service !== service) return false;
    if (!uncovered) return true;
    return item.status === "未覆盖" || item.status === "部分覆盖" || item.status === "未采集";
  }), [endpoints, service, uncovered]);
  const current = endpoints.find((item) => item.apiId === expanded);
  return (
    <Card title="接口覆盖率" extra={
      <div className="flex items-center gap-2">
        <Select className="h-8 text-[11px]" opts={["全部服务", ...services]} value={service} onChange={(e) => setService(e.target.value)} />
        <label className="flex items-center gap-1 text-[11px] text-ink-500">
          <input type="checkbox" checked={uncovered} onChange={(e) => setUncovered(e.target.checked)} />只看未覆盖
        </label>
      </div>
    }>
      <Table
        cols={["接口", "服务", "实现入口", "入口", "链路覆盖", "状态"]}
        rows={list.map((item) => [
          <span key="api" className="font-mono text-[11px]">{item.method} {item.path}</span>,
          <span key="service" className="text-[11px]">{item.service || "—"}</span>,
          <span key="entry" className="block max-w-56 truncate font-mono text-[10px]" title={item.entryMethod}>{item.entryMethod || item.missingReason || "—"}</span>,
          <Tag key="entryStatus"
            t={!item.entryMethod ? "无入口" : item.entryStatus === "partial" ? "部分覆盖" : item.entryStatus === "covered" || item.entryCovered ? "已覆盖" : "未覆盖"}
            c={!item.entryMethod ? "amber" : item.entryStatus === "partial" ? "amber" : item.entryStatus === "covered" || item.entryCovered ? "green" : "red"} dot={false} />,
          <span key="chain" className="text-[11px]">{item.chainTotal
            ? `${item.chainCovered}/${item.chainTotal}${item.chainPartial ? ` · 部分 ${item.chainPartial}` : ""} · ${Math.round(item.chainRatio * 1000) / 10}%`
            : "—"}{item.chainTruncated ? "（截断）" : ""}</span>,
          <Tag key="status" t={item.status} c={STATUS_COLOR(item.status)} dot={false} />,
        ])}
        actions={(index) => (
          <>
            <Btn v="ghost" size="sm" disabled={!list[index].entryMethod} onClick={() => onChain(list[index])}>查看调用链</Btn>
            {list[index].uncoveredMethods.length > 0 && (
              <Btn v="ghost" size="sm" onClick={() => setExpanded(expanded === list[index].apiId ? "" : list[index].apiId)}>
                未覆盖 {list[index].uncoveredMethods.length}
              </Btn>
            )}
          </>
        )}
      />
      {current && (
        <div className="mt-3 rounded-lg border border-line bg-ink-50/60 p-3">
          <div className="mb-2 flex items-center justify-between text-[11px] text-ink-600">
            <span>未覆盖方法 · {current.method} {current.path}</span>
            <Btn v="ghost" size="sm" onClick={() => setExpanded("")}>收起</Btn>
          </div>
          <div className="grid gap-1 sm:grid-cols-2">
            {current.uncoveredMethods.map((method) => (
              <div key={method.id} className="flex items-center gap-2 font-mono text-[10px] text-ink-500">
                <span className="truncate" title={method.id}>{method.name || method.id}</span>
                <span className="text-ink-400">{method.file}:{method.line}</span>
              </div>
            ))}
          </div>
        </div>
      )}
      <div className="mt-2 text-[10px] text-ink-400">
        链路拓扑为静态调用图，命中为本次隔离运行的真实覆盖；“未采集/未绑定入口/尚未生成调用图”不是 0% 覆盖。
      </div>
    </Card>
  );
}
