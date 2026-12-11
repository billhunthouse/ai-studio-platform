import { useEffect, useMemo, useState } from "react";
import { apiTestApi } from "@/api";
import type { ApiSpec } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { confirmDelete } from "@/lib/confirm";
import { Btn, Card, Input, Stat, Tag } from "@/components/ui";
import { cx } from "@/lib/cx";
import { SpecUploadModal } from "./api/SpecUploadModal";
import { SpecDetailDrawer } from "./api/SpecDetailDrawer";

const STATUS_TONE: Record<string, "green" | "red" | "blue" | "amber" | "gray"> = {
  处理完成: "green", 处理失败: "red", 处理中: "blue", 待处理: "amber",
};

function sizeLabel(bytes: number): string {
  if (!bytes) return "—";
  return bytes >= 1024 * 1024 ? `${(bytes / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

export function ApiSpecs() {
  const { data, setData, loading, reload } = useAsync(() => apiTestApi.specs(), [], [] as ApiSpec[]);
  const { toast } = useApp();
  const [query, setQuery] = useState("");
  const [uploadOpen, setUploadOpen] = useState(false);
  const [detailId, setDetailId] = useState("");
  const [busyId, setBusyId] = useState("");

  const parsing = data.some((spec) => spec.status === "待处理" || spec.status === "处理中");
  useEffect(() => {
    if (!parsing) return;
    const timer = window.setInterval(reload, 2000);
    return () => window.clearInterval(timer);
  }, [parsing, reload]);

  const list = useMemo(() => {
    const keyword = query.trim().toLowerCase();
    if (!keyword) return data;
    return data.filter((spec) =>
      spec.name.toLowerCase().includes(keyword) || spec.fileName.toLowerCase().includes(keyword));
  }, [data, query]);

  const detail = data.find((spec) => spec.id === detailId) ?? null;
  const parsed = data.filter((spec) => spec.status === "处理完成");
  const endpointTotal = parsed.reduce((sum, spec) => sum + spec.endpointCount, 0);
  const failed = data.filter((spec) => spec.status === "处理失败").length;

  const reparse = async (spec: ApiSpec) => {
    setBusyId(spec.id);
    try {
      await apiTestApi.reparseSpec(spec.id);
      setData(data.map((item) => item.id === spec.id ? { ...item, status: "待处理", error: "" } : item));
      toast("已重新提交解析");
    } catch (e) {
      toast(e instanceof Error ? e.message : "重新解析失败");
    } finally {
      setBusyId("");
    }
  };

  const remove = async (spec: ApiSpec) => {
    if (!confirmDelete(spec.name)) return;
    try {
      await apiTestApi.deleteSpec(spec.id);
      setData(data.filter((item) => item.id !== spec.id));
      toast("规范已删除");
    } catch (e) {
      toast(e instanceof Error ? e.message : "删除失败");
    }
  };

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="规范资产" value={data.length} tip="口径：当前项目登记的规范文件总数（含处理中与失败）。" />
        <Stat label="已解析" value={parsed.length} tip="口径：状态为「处理完成」的规范数量。" />
        <Stat label="解析端点" value={endpointTotal} tip="口径：已解析规范中的端点总数，已按方法+路径归并到接口台账。" />
        <Stat label="解析失败" value={failed} tip="口径：状态为「处理失败」的规范数量，可在卡片查看原因。" />
      </div>

      <Card
        title="接口规范列表"
        extra={
          <div className="flex items-center gap-2">
            <Input className="h-8 w-56 text-[11px]" placeholder="搜索规范名称/文件名" value={query}
              onChange={(e) => setQuery(e.target.value)} />
            <Btn v="secondary" size="sm" onClick={reload}>刷新</Btn>
            <Btn size="sm" onClick={() => setUploadOpen(true)}>上传 Swagger API 文档</Btn>
          </div>
        }
      >
        {loading && data.length === 0 ? (
          <div className="py-12 text-center text-[12px] text-ink-400">加载规范资产…</div>
        ) : list.length === 0 ? (
          <button onClick={() => setUploadOpen(true)}
            className="flex w-full flex-col items-center justify-center gap-2 rounded-xl border border-dashed border-ink-300 bg-ink-50/50 py-14 hover:border-brand-300 hover:bg-brand-50/30">
            <span className="text-[13px] font-medium text-ink-700">上传 Swagger API 文档</span>
            <span className="text-[11px] text-ink-400">支持 .json / .yaml / .yml，上传后自动解析端点</span>
          </button>
        ) : (
          <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
            {list.map((spec) => (
              <div key={spec.id} className={cx("flex flex-col rounded-xl border border-line bg-white p-4 shadow-card",
                spec.status === "处理失败" && "border-rose-200")}>
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="truncate text-[13px] font-semibold text-ink-900" title={spec.name}>{spec.name}</div>
                    <div className="mt-0.5 truncate font-mono text-[10px] text-ink-400" title={spec.fileName}>{spec.fileName}</div>
                  </div>
                  <Tag t={spec.status} c={STATUS_TONE[spec.status] ?? "gray"} dot={false} />
                </div>
                {spec.description && <div className="mt-2 line-clamp-2 text-[11px] text-ink-500">{spec.description}</div>}
                <div className="mt-3 grid grid-cols-3 gap-2 text-[10px] text-ink-500">
                  <div><div className="text-ink-400">类型</div><div className="truncate text-ink-700">{spec.type}</div></div>
                  <div><div className="text-ink-400">端点</div><div className="tabular-nums text-ink-700">{spec.endpointCount}</div></div>
                  <div><div className="text-ink-400">大小</div><div className="text-ink-700">{sizeLabel(spec.size)}</div></div>
                </div>
                <div className="mt-2 text-[10px] text-ink-400">
                  v{spec.version} · {spec.parsedAt || spec.createdAt}
                  {spec.createdCount !== undefined && ` · 合并 新增 ${spec.createdCount} / 合并 ${spec.mergedCount ?? 0}`}
                </div>
                {spec.status === "处理失败" && (
                  <div className="mt-2 rounded-lg bg-rose-50 px-2.5 py-1.5 text-[10px] text-rose-700" title={spec.error}>
                    {spec.error || "解析失败"}
                  </div>
                )}
                <div className="mt-3 flex flex-wrap items-center gap-1 border-t border-ink-100 pt-2">
                  <Btn v="ghost" size="sm" onClick={() => setDetailId(spec.id)}>查看详情</Btn>
                  <Btn v="ghost" size="sm" loading={busyId === spec.id} onClick={() => void reparse(spec)}>重新解析</Btn>
                  <span className="flex-1" />
                  <Btn v="danger" size="sm" onClick={() => void remove(spec)}>删除</Btn>
                </div>
              </div>
            ))}
            <button onClick={() => setUploadOpen(true)}
              className="flex min-h-44 flex-col items-center justify-center gap-2 rounded-xl border border-dashed border-ink-300 bg-ink-50/40 text-ink-500 hover:border-brand-300 hover:bg-brand-50/30">
              <span className="text-[13px] font-medium text-ink-700">上传 Swagger API 文档</span>
              <span className="text-[11px] text-ink-400">支持 .json / .yaml / .yml</span>
            </button>
          </div>
        )}
      </Card>

      <SpecUploadModal open={uploadOpen} onClose={() => setUploadOpen(false)} onUploaded={reload} />
      <SpecDetailDrawer spec={detail} open={!!detail} onClose={() => setDetailId("")} onChanged={reload} />
    </div>
  );
}
