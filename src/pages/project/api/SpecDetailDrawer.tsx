import { useEffect, useMemo, useState } from "react";
import { apiTestApi } from "@/api";
import type { ApiSpec } from "@/api/types";
import { useApp } from "@/store/app";
import { Btn, Tag, Table } from "@/components/ui";
import { DetailDrawer } from "@/components/business";

/** 规范详情：端点清单 + 选择端点生成用例。 */
export function SpecDetailDrawer({ spec, open, onClose, onChanged }: {
  spec: ApiSpec | null;
  open: boolean;
  onClose: () => void;
  onChanged: () => void;
}) {
  const { toast } = useApp();
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");

  useEffect(() => {
    setSelected(new Set());
    setMessage("");
  }, [spec?.id, spec?.version]);

  const endpoints = spec?.endpoints ?? [];
  const keys = useMemo(
    () => endpoints.map((endpoint) => `${endpoint.method} ${endpoint.path}`),
    [endpoints],
  );

  const toggle = (key: string) => {
    const next = new Set(selected);
    if (next.has(key)) next.delete(key); else next.add(key);
    setSelected(next);
  };

  const toggleAll = () => {
    setSelected(selected.size === keys.length ? new Set() : new Set(keys));
  };

  const generate = async () => {
    if (!spec) return;
    setBusy(true);
    setMessage("");
    try {
      const result = await apiTestApi.generateFromSpec(spec.id, {
        endpointKeys: selected.size > 0 ? Array.from(selected) : undefined,
      });
      setMessage(result.message);
      toast(result.message);
      onChanged();
    } catch (e) {
      setMessage(e instanceof Error ? e.message : "生成失败");
    } finally {
      setBusy(false);
    }
  };

  return (
    <DetailDrawer
      open={open}
      title={spec ? `规范详情 · ${spec.name}` : "规范详情"}
      onClose={onClose}
      width="max-w-4xl"
      fields={spec ? [
        { label: "类型", value: spec.type },
        { label: "状态", value: <Tag t={spec.status} c={spec.status === "处理完成" ? "green" : spec.status === "处理失败" ? "red" : spec.status === "处理中" ? "blue" : "amber"} dot={false} /> },
        { label: "端点数量", value: `${spec.endpointCount} 个` },
        { label: "版本", value: `v${spec.version}` },
        { label: "解析时间", value: spec.parsedAt || "—" },
        ...(spec.createdCount !== undefined ? [{ label: "台账合并", value: `新增 ${spec.createdCount} / 合并 ${spec.mergedCount ?? 0}` }] : []),
      ] : []}
      footer={<>
        <Btn v="ghost" onClick={onClose}>关闭</Btn>
        <Btn loading={busy} disabled={!spec?.endpoints.length} onClick={() => void generate()}>
          {selected.size > 0 ? `为选中 ${selected.size} 个端点生成用例` : "为全部端点生成用例"}
        </Btn>
      </>}
    >
      {spec?.status === "处理失败" && (
        <div className="mb-3 rounded-lg bg-rose-50 px-3 py-2 text-[11px] text-rose-700">
          解析失败：{spec.error || "未知原因"}
        </div>
      )}
      {message && <div className="mb-3 rounded-lg bg-emerald-50 px-3 py-2 text-[11px] text-emerald-700">{message}</div>}
      <div className="mb-2 flex items-center gap-2 text-[11px] text-ink-500">
        <Btn v="ghost" size="sm" onClick={toggleAll}>{selected.size === keys.length && keys.length > 0 ? "取消全选" : "全选"}</Btn>
        <span>已选 {selected.size} / {endpoints.length} 个端点</span>
        <span className="text-ink-400">同名接口已存在时会合并来源，不会重复新增</span>
      </div>
      <Table
        cols={["选择", "方法", "路径", "名称", "鉴权"]}
        rows={endpoints.map((endpoint) => {
          const key = `${endpoint.method} ${endpoint.path}`;
          return [
            <input key="pick" type="checkbox" aria-label={`选择 ${key}`}
              checked={selected.has(key)} onChange={() => toggle(key)} />,
            <Tag key="m" t={endpoint.method} c={endpoint.method === "GET" ? "blue" : endpoint.method === "DELETE" ? "red" : "green"} dot={false} />,
            <code key="p" className="font-mono text-[11px]">{endpoint.path}</code>,
            endpoint.summary || "—",
            endpoint.authRequirement === "public" ? "公开" : "需鉴权",
          ];
        })}
        empty="规范中暂未解析出端点"
      />
    </DetailDrawer>
  );
}
