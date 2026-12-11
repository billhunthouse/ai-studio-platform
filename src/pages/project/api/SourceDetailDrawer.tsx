import type { ApiEndpoint, ApiSourceType } from "@/api/types";
import { Tag } from "@/components/ui";
import { DetailDrawer } from "@/components/business";
import { SourceBadges } from "./SourceBadges";

const SOURCE_LABEL: Record<ApiSourceType, string> = {
  SPEC: "接口规范", CODE_SCAN: "代码扫描", DOC_PARSE: "需求设计", HUMAN: "手工维护", AI_INFER: "AI 推断", OTEL_RUNTIME: "运行时",
};

/** 接口来源与契约详情：证据、版本、契约来源与失效状态。 */
export function SourceDetailDrawer({ endpoint, open, onClose }: {
  endpoint: ApiEndpoint | null;
  open: boolean;
  onClose: () => void;
}) {
  const sources = endpoint?.sources ?? [];
  const bodyFields = endpoint?.requestSchema?.bodyFields ?? [];
  const params = endpoint?.requestSchema?.params ?? [];
  const responseFields = endpoint?.responseSchema?.fields ?? [];
  return (
    <DetailDrawer
      open={open}
      title={endpoint ? `来源详情 · ${endpoint.method} ${endpoint.path}` : "来源详情"}
      onClose={onClose}
      width="max-w-3xl"
      fields={endpoint ? [
        { label: "名称", value: endpoint.summary || "—" },
        { label: "服务归属", value: (endpoint.services ?? []).join("、") || endpoint.service || "—" },
        { label: "契约来源", value: endpoint.contractSource ? SOURCE_LABEL[endpoint.contractSource] : "—" },
        { label: "契约更新时间", value: endpoint.contractUpdatedAt || "—" },
        { label: "首次发现", value: endpoint.firstSeenAt || "—" },
        { label: "最近发现", value: endpoint.lastSeenAt || "—" },
        { label: "状态", value: <span className="flex items-center gap-1"><SourceBadges sources={sources} stale={endpoint.stale} /></span> },
      ] : []}
    >
      {endpoint && (
        <div className="space-y-4">
          <div>
            <div className="mb-2 text-xs font-medium text-ink-800">来源证据（{sources.length}）</div>
            <div className="space-y-1.5">
              {sources.map((ref) => (
                <div key={`${ref.type}-${ref.refId}`} className="rounded-lg border border-line px-3 py-2 text-[11px]">
                  <div className="flex flex-wrap items-center gap-2">
                    <Tag t={SOURCE_LABEL[ref.type] ?? ref.type} c={ref.status === "stale" ? "amber" : "blue"} dot={false} />
                    <span className="text-ink-700">{ref.label || ref.refId}</span>
                    {ref.status === "stale" && <span className="text-[10px] text-amber-600">已失效</span>}
                  </div>
                  <div className="mt-1 flex flex-wrap gap-3 text-[10px] text-ink-400">
                    <span className="font-mono">{ref.refId || "—"}</span>
                    {ref.version && <span>版本 {ref.version}</span>}
                    {ref.at && <span>更新 {ref.at}</span>}
                  </div>
                </div>
              ))}
              {sources.length === 0 && <div className="text-[11px] text-ink-400">暂无来源证据</div>}
            </div>
          </div>
          <div>
            <div className="mb-2 text-xs font-medium text-ink-800">契约摘要</div>
            <div className="grid grid-cols-3 gap-2 text-[11px]">
              <div className="rounded-lg bg-ink-50 px-3 py-2"><div className="text-ink-400">路径/查询参数</div><div className="text-ink-800">{params.length}</div></div>
              <div className="rounded-lg bg-ink-50 px-3 py-2"><div className="text-ink-400">请求体字段</div><div className="text-ink-800">{bodyFields.length}</div></div>
              <div className="rounded-lg bg-ink-50 px-3 py-2"><div className="text-ink-400">响应字段</div><div className="text-ink-800">{responseFields.length}</div></div>
            </div>
            <div className="mt-2 text-[10px] text-ink-400">鉴权：{endpoint.authRequirement || "—"}；契约字段以规范/代码中优先级更高的一方为准。</div>
          </div>
        </div>
      )}
    </DetailDrawer>
  );
}
