import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { apiTestApi, requirementsApi } from "@/api";
import type { ApiEndpoint, ApiSourceType, ApiSpec } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { confirmDelete } from "@/lib/confirm";
import { Btn, Card, Stat, Table, Tag } from "@/components/ui";
import { SpecDetailDrawer } from "./api/SpecDetailDrawer";
import { SpecUploadModal } from "./api/SpecUploadModal";
import { SyncPreviewModal } from "./api/SyncPreviewModal";
import { OpenApiImportModal } from "./api/OpenApiImportModal";

const STATUS_TONE: Record<string, "green" | "red" | "blue" | "amber" | "gray"> = {
  处理完成: "green", 处理失败: "red", 处理中: "blue", 待处理: "amber",
};

const SOURCE_CARDS: Array<{
  key: ApiSourceType;
  code: string;
  title: string;
  desc: string;
  tone: string;
}> = [
  { key: "SPEC", code: "DOC", title: "接口文档", desc: "上传 OpenAPI / Swagger，解析端点与契约后自动合并到接口台账。", tone: "bg-brand-50 text-brand-700" },
  { key: "CODE_SCAN", code: "SCAN", title: "代码扫描", desc: "从源码扫描 Controller / RPC 入口，补充真实路径、参数与调用关系。", tone: "bg-emerald-50 text-emerald-700" },
  { key: "DOC_PARSE", code: "REQ", title: "需求设计", desc: "从需求文档中挖掘业务能力，生成接口设计并导入接口台账。", tone: "bg-amber-50 text-amber-700" },
  { key: "AI_INFER", code: "AI", title: "AI 生成", desc: "基于需求描述与业务上下文推理接口，生成后进入待确认清单。", tone: "bg-violet-50 text-violet-700" },
  { key: "HUMAN", code: "MAN", title: "手工维护", desc: "直接新建或修正接口定义，适合内部接口、第三方接口和临时联调。", tone: "bg-slate-100 text-slate-600" },
  { key: "OTEL_RUNTIME", code: "OTEL", title: "运行时流量", desc: "从真实调用链和网关注入流量中提取端点，作为接口事实来源。", tone: "bg-sky-50 text-sky-700" },
];

function fallbackSource(endpoint: ApiEndpoint): ApiSourceType {
  const text = String(endpoint.source || "");
  if (text.includes("代码")) return "CODE_SCAN";
  if (text.includes("需求")) return "DOC_PARSE";
  if (text.includes("AI")) return "AI_INFER";
  if (text.includes("运行时") || text.includes("OTEL")) return "OTEL_RUNTIME";
  if (text.includes("手工") || text.includes("人工")) return "HUMAN";
  return "SPEC";
}

function sourceTypes(endpoint: ApiEndpoint): Set<ApiSourceType> {
  const declared = (endpoint.sources ?? []).map((item) => item.type);
  return declared.length ? new Set(declared) : new Set([fallbackSource(endpoint)]);
}

function sizeLabel(bytes: number): string {
  if (!bytes) return "—";
  return bytes >= 1024 * 1024 ? `${(bytes / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

/** API 测试 → 接口来源：从文档、代码、需求、手工与运行时生成接口的入口。 */
export function ApiSources() {
  const navigate = useNavigate();
  const { projectId, toast } = useApp();
  const { data: endpoints, reload: reloadEndpoints } = useAsync(
    () => apiTestApi.definitions().catch(() => []), [], [] as ApiEndpoint[]);
  const { data: specs, reload: reloadSpecs } = useAsync(
    () => apiTestApi.specs().catch(() => []), [], [] as ApiSpec[]);
  const { data: requirements } = useAsync(
    () => requirementsApi.list().catch(() => []), [], [] as Awaited<ReturnType<typeof requirementsApi.list>>);
  const [uploadOpen, setUploadOpen] = useState(false);
  const [importOpen, setImportOpen] = useState(false);
  const [syncOpen, setSyncOpen] = useState(false);
  const [detailId, setDetailId] = useState("");
  const [busyId, setBusyId] = useState("");

  const counts = useMemo(() => {
    const result: Record<string, number> = {};
    for (const endpoint of endpoints) {
      for (const type of sourceTypes(endpoint)) result[type] = (result[type] ?? 0) + 1;
    }
    return result;
  }, [endpoints]);
  const designedRequirements = requirements.filter((item) => item.apiYaml?.trim()).length;
  const parsedSpecs = specs.filter((spec) => spec.status === "处理完成");
  const detail = specs.find((spec) => spec.id === detailId) ?? null;

  const refreshAll = () => {
    reloadSpecs();
    reloadEndpoints();
  };
  const reparse = async (spec: ApiSpec) => {
    setBusyId(spec.id);
    try {
      await apiTestApi.reparseSpec(spec.id);
      toast("已重新提交解析");
      refreshAll();
    } catch (error) {
      toast(error instanceof Error ? error.message : "重新解析失败");
    } finally {
      setBusyId("");
    }
  };
  const removeSpec = async (spec: ApiSpec) => {
    if (!confirmDelete(spec.name)) return;
    try {
      await apiTestApi.deleteSpec(spec.id);
      toast("规范已删除");
      refreshAll();
    } catch (error) {
      toast(error instanceof Error ? error.message : "删除失败");
    }
  };

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="接口总数" value={endpoints.length} tip="当前项目接口台账中的端点总数。" />
        <Stat label="接口文档" value={counts.SPEC ?? 0} tip="来自 OpenAPI / Swagger 文档的接口数。" />
        <Stat label="代码扫描" value={counts.CODE_SCAN ?? 0} tip="来自源码扫描的接口数。" />
        <Stat label="需求/手工" value={(counts.DOC_PARSE ?? 0) + (counts.HUMAN ?? 0)}
          tip="来自需求设计或手工维护的接口数。" />
      </div>

      <Card title="可生成接口的来源"
        extra={<span className="text-[10px] text-ink-400">同一接口可由多个来源共同确认，按证据合并</span>}>
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
          {SOURCE_CARDS.map((source) => {
            const count = counts[source.key] ?? 0;
            const isRuntime = source.key === "OTEL_RUNTIME";
            return (
              <div key={source.key} className="flex flex-col rounded-xl border border-line bg-white p-4 shadow-card">
                <div className="flex items-start gap-3">
                  <span className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-lg text-[10px] font-semibold ${source.tone}`}>
                    {source.code}
                  </span>
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2">
                      <span className="text-[13px] font-semibold text-ink-900">{source.title}</span>
                      {source.key === "SPEC" && <Tag t={`${specs.length} 份文档`} c="gray" dot={false} />}
                      {source.key === "DOC_PARSE" && <Tag t={`${designedRequirements} 份已设计`} c="gray" dot={false} />}
                      {isRuntime && <Tag t="待接入" c="amber" dot={false} />}
                    </div>
                    <div className="mt-0.5 text-[11px] text-ink-400">{count} 个接口来自此来源</div>
                  </div>
                </div>
                <p className="mt-3 min-h-10 text-[11px] leading-5 text-ink-500">{source.desc}</p>
                <div className="mt-3 flex items-center gap-1.5 border-t border-ink-100 pt-2">
                  {source.key === "SPEC" && (
                    <>
                      <Btn v="secondary" size="sm" onClick={() => setImportOpen(true)}>导入 OpenAPI</Btn>
                      <Btn v="secondary" size="sm" onClick={() => setUploadOpen(true)}>上传 Swagger</Btn>
                    </>
                  )}
                  {source.key === "CODE_SCAN" && <Btn v="secondary" size="sm" onClick={() => setSyncOpen(true)}>同步扫描接口</Btn>}
                  {(source.key === "DOC_PARSE" || source.key === "AI_INFER") && (
                    <Btn v="secondary" size="sm" onClick={() => navigate(`/project/${projectId}/requirements`)}>去需求设计</Btn>
                  )}
                  {source.key === "HUMAN" && (
                    <Btn v="secondary" size="sm" onClick={() => navigate(`/project/${projectId}/api`)}>去接口管理</Btn>
                  )}
                  {isRuntime && <span className="text-[10px] text-ink-400">接入 OTel / 网关流量后启用</span>}
                  <span className="flex-1" />
                  <Btn v="ghost" size="sm" onClick={() => navigate(`/project/${projectId}/api`)}>查看接口</Btn>
                </div>
              </div>
            );
          })}
        </div>
      </Card>

      <Card title="接口文档来源"
        extra={
          <div className="flex items-center gap-2">
            <Tag t={`${parsedSpecs.length} 份已解析`} c="green" dot={false} />
            <Btn v="secondary" size="sm" onClick={() => setImportOpen(true)}>导入 OpenAPI</Btn>
            <Btn size="sm" onClick={() => setUploadOpen(true)}>上传 Swagger API 文档</Btn>
          </div>
        }>
        <Table
          cols={["文档", "类型", "状态", "端点", "大小", "更新时间"]}
          rows={specs.map((spec) => [
            <span key="name" className="flex min-w-0 flex-col gap-0.5">
              <span className="truncate font-medium text-ink-800" title={spec.name}>{spec.name}</span>
              <code className="truncate text-[10px] text-ink-400" title={spec.fileName}>{spec.fileName}</code>
            </span>,
            <span key="type" className="text-[11px] text-ink-600">{spec.type}</span>,
            <Tag key="status" t={spec.status} c={STATUS_TONE[spec.status] ?? "gray"} dot={false} />,
            <span key="count" className="tabular-nums text-[11px] text-ink-600">{spec.endpointCount}</span>,
            <span key="size" className="text-[11px] text-ink-500">{sizeLabel(spec.size)}</span>,
            <span key="time" className="text-[11px] text-ink-400">{spec.parsedAt || spec.createdAt}</span>,
          ])}
          actions={(index) => (
            <>
              <Btn v="ghost" size="sm" onClick={() => setDetailId(specs[index].id)}>查看详情</Btn>
              <Btn v="ghost" size="sm" loading={busyId === specs[index].id}
                onClick={() => void reparse(specs[index])}>重新解析</Btn>
              <Btn v="danger" size="sm" onClick={() => void removeSpec(specs[index])}>删除</Btn>
            </>
          )}
          empty="还没有接口文档，上传 Swagger 后会自动解析并合并到接口台账"
        />
      </Card>

      <OpenApiImportModal open={importOpen} onClose={() => setImportOpen(false)} onImported={refreshAll} />
      <SpecUploadModal open={uploadOpen} onClose={() => setUploadOpen(false)}
        onUploaded={() => { refreshAll(); }} />
      <SpecDetailDrawer spec={detail} open={!!detail} onClose={() => setDetailId("")}
        onChanged={refreshAll} />
      <SyncPreviewModal open={syncOpen} onClose={() => setSyncOpen(false)} onApplied={refreshAll} />
    </div>
  );
}
