import { useEffect, useMemo, useState } from "react";
import { apiVersionsApi } from "@/api";
import type { ApiVersionDiffResponse, ApiVersionImpactResponse, ApiVersionRecord } from "@/api/types";
import { useApp } from "@/store/app";
import { Btn, Field, Select, Tag } from "@/components/ui";
import { ApiVersionDiffTable } from "./ApiVersionDiffTable";
import { ApiVersionImpactCard } from "./ApiVersionImpactCard";

const TRIGGER_LABEL: Record<string, string> = {
  initial: "初始版本", manual_edit: "人工编辑", spec_import: "规范导入",
  code_sync: "代码同步", merge: "接口合并", delete: "删除归档", update: "更新",
};

/** 接口工作台「版本」页签：版本时间线 + 任意两版对比 + 影响分析。 */
export function ApiVersionPanel({ apiId }: { apiId: string }) {
  const { toast } = useApp();
  const [versions, setVersions] = useState<ApiVersionRecord[]>([]);
  const [fromId, setFromId] = useState("");
  const [toId, setToId] = useState("");
  const [diff, setDiff] = useState<ApiVersionDiffResponse | null>(null);
  const [impact, setImpact] = useState<ApiVersionImpactResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [diffBusy, setDiffBusy] = useState(false);
  const [impactBusy, setImpactBusy] = useState(false);

  useEffect(() => {
    if (!apiId) return;
    setLoading(true);
    apiVersionsApi.byApi(apiId).then((data) => {
      const list = data.versions;
      setVersions(list);
      const latest = list[0];
      const previous = list[1];
      setToId(latest?.id ?? "");
      setFromId((previous ?? latest)?.id ?? "");
      setDiff(null);
      setImpact(null);
      if (previous && latest) {
        void apiVersionsApi.diff(apiId, previous.id, latest.id).then(setDiff).catch(() => undefined);
      }
    }).catch((e) => toast(e instanceof Error ? e.message : "加载版本失败"))
      .finally(() => setLoading(false));
  }, [apiId]); // eslint-disable-line react-hooks/exhaustive-deps

  const ordered = useMemo(() => [...versions].sort((a, b) => b.version - a.version), [versions]);
  const opts = ordered.map((item) => ({
    label: `v${item.version} · ${TRIGGER_LABEL[item.trigger ?? ""] ?? item.trigger ?? ""} · ${item.capturedAt}`,
    value: item.id,
  }));

  const compare = async () => {
    if (!fromId || !toId) return;
    setDiffBusy(true);
    try {
      setDiff(await apiVersionsApi.diff(apiId, fromId, toId));
      setImpact(null);
    } catch (e) { toast(e instanceof Error ? e.message : "版本对比失败"); }
    finally { setDiffBusy(false); }
  };
  const analyze = async () => {
    if (!fromId || !toId) return;
    setImpactBusy(true);
    try {
      if (!diff) setDiff(await apiVersionsApi.diff(apiId, fromId, toId));
      setImpact(await apiVersionsApi.impact(apiId, { fromVersionId: fromId, toVersionId: toId, withAi: true }));
    } catch (e) { toast(e instanceof Error ? e.message : "影响分析失败"); }
    finally { setImpactBusy(false); }
  };

  if (loading) return <div className="py-6 text-center text-[11px] text-ink-400">加载接口版本…</div>;
  return (
    <div className="space-y-3">
      <div className="rounded-lg border border-line p-3">
        <div className="mb-2 flex items-center justify-between">
          <div className="text-[12px] font-medium text-ink-800">版本时间线（{ordered.length}）</div>
          {ordered[0] && <Tag t={`当前 v${ordered[0].version}`} c="blue" dot={false} />}
        </div>
        <div className="max-h-40 space-y-1 overflow-auto">
          {ordered.map((item) => (
            <div key={item.id} className="flex flex-wrap items-center gap-2 rounded-md border border-ink-100 px-2 py-1.5 text-[11px]">
              <span className="font-mono font-semibold text-ink-800">v{item.version}</span>
              <Tag t={TRIGGER_LABEL[item.trigger ?? ""] ?? item.trigger ?? "更新"} c="gray" dot={false} />
              <span className="text-ink-500">{item.capturedAt} · {item.actor || "系统"}</span>
              <span className="min-w-0 flex-1 text-ink-500">{item.changeSummary}</span>
              {(item.diffCounts?.breaking ?? 0) > 0 && <Tag t={`破坏性 ${item.diffCounts!.breaking}`} c="red" dot={false} />}
            </div>
          ))}
        </div>
      </div>

      <div className="rounded-lg border border-line p-3">
        <div className="grid gap-3 md:grid-cols-[1fr_1fr_auto_auto] md:items-end">
          <Field label="基准版本"><Select className="w-full" opts={opts} value={fromId} onChange={(e) => setFromId(e.target.value)} /></Field>
          <Field label="目标版本"><Select className="w-full" opts={opts} value={toId} onChange={(e) => setToId(e.target.value)} /></Field>
          <Btn v="secondary" loading={diffBusy} disabled={!fromId || !toId} onClick={() => void compare()}>对比</Btn>
          <Btn loading={impactBusy} disabled={!fromId || !toId} onClick={() => void analyze()}>分析影响</Btn>
        </div>
        <div className="mt-2 text-[10px] text-ink-400">版本记录接口契约字段变化；目录/来源标签等元数据变更不单独产生版本。</div>
      </div>

      {diff && (
        <div className="rounded-lg border border-line p-3">
          <div className="mb-2 text-[12px] font-medium text-ink-800">
            v{diff.from.version} → v{diff.to.version} 契约差异（{diff.counts.total}）
          </div>
          <ApiVersionDiffTable items={diff.diff} />
        </div>
      )}
      {impact && (
        <ApiVersionImpactCard impact={impact.impact} ai={impact.ai} />
      )}
    </div>
  );
}
