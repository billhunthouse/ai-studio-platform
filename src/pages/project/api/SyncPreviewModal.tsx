import { useEffect, useState } from "react";
import { apiTestApi } from "@/api";
import type { ApiSyncPreview } from "@/api/types";
import { useApp } from "@/store/app";
import { Btn, Modal, Select, Tag } from "@/components/ui";

const STATUS_TONE: Record<string, "green" | "blue" | "red" | "amber" | "gray"> = {
  created: "green", updated: "blue", stale: "amber", conflict: "red", unchanged: "gray",
};
const STATUS_LABEL: Record<string, string> = {
  created: "新增", updated: "更新", stale: "即将失效", conflict: "冲突", unchanged: "未变化",
};
const POLICIES = [
  { value: "add_only", label: "仅补新增（不覆盖已有）" },
  { value: "merge_contract", label: "同步服务与契约（保留人工锁定）" },
  { value: "apply_all", label: "全部应用（含冲突，保留锁定字段）" },
];

function changeText(change: { field: string; from: unknown; to: unknown }): string {
  const format = (value: unknown) => {
    if (value === null || value === undefined || value === "") return "空";
    if (typeof value === "object") return JSON.stringify(value).slice(0, 60);
    return String(value).slice(0, 60);
  };
  return `${change.field}：${format(change.from)} → ${format(change.to)}`;
}

/** 扫描同步预览：先看差异，再选择策略应用。 */
export function SyncPreviewModal({ open, onClose, onApplied }: {
  open: boolean;
  onClose: () => void;
  onApplied: () => void;
}) {
  const { toast } = useApp();
  const [preview, setPreview] = useState<ApiSyncPreview | null>(null);
  const [policy, setPolicy] = useState("merge_contract");
  const [loading, setLoading] = useState(false);
  const [applying, setApplying] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!open) return;
    setPreview(null);
    setError("");
    setLoading(true);
    apiTestApi.syncPreview()
      .then(setPreview)
      .catch((e: unknown) => setError(e instanceof Error ? e.message : "预览失败"))
      .finally(() => setLoading(false));
  }, [open]);

  const apply = async () => {
    setApplying(true);
    setError("");
    try {
      const result = await apiTestApi.syncApply(policy as "add_only" | "merge_contract" | "apply_all");
      toast(`同步完成：新增 ${result.created}，更新 ${result.updated}，失效 ${result.stale}，跳过 ${result.skipped}`);
      onApplied();
      onClose();
    } catch (e) {
      setError(e instanceof Error ? e.message : "同步失败");
    } finally {
      setApplying(false);
    }
  };

  const counts = preview?.counts ?? {};
  const items = (preview?.items ?? []).filter((item) => item.status !== "unchanged");

  return (
    <Modal open={open} title="同步扫描接口" onClose={onClose} width="max-w-4xl"
      footer={<>
        <Btn v="ghost" onClick={onClose}>取消</Btn>
        <Btn loading={applying} disabled={!preview || items.length === 0} onClick={() => void apply()}>应用同步</Btn>
      </>}>
      <div className="space-y-3">
        {loading && <div className="py-8 text-center text-[12px] text-ink-400">正在计算差异…</div>}
        {error && <div className="rounded-lg bg-rose-50 px-3 py-2 text-[11px] text-rose-700">{error}</div>}
        {preview && (
          <>
            <div className="flex flex-wrap items-center gap-2">
              {(["created", "updated", "stale", "conflict", "unchanged"] as const).map((key) => (
                <Tag key={key} t={`${STATUS_LABEL[key]} ${counts[key] ?? 0}`}
                  c={STATUS_TONE[key]} dot={false} />
              ))}
              <span className="text-[10px] text-ink-400">共扫描 {preview.total} 个接口</span>
            </div>
            <div className="flex items-center gap-2">
              <span className="text-[11px] text-ink-500">合并策略</span>
              <Select className="w-64" opts={POLICIES.map((item) => item.label)} value={POLICIES.find((item) => item.value === policy)?.label}
                onChange={(e) => setPolicy(POLICIES.find((item) => item.label === e.target.value)?.value ?? "merge_contract")} />
              <span className="text-[10px] text-ink-400">人工锁定字段与已评审用例不会被覆盖</span>
            </div>
            <div className="max-h-[52vh] space-y-1.5 overflow-auto">
              {items.length === 0 && <div className="py-8 text-center text-[12px] text-ink-400">扫描结果与台账一致，无需同步</div>}
              {items.map((item) => (
                <div key={item.key} className="rounded-lg border border-line px-3 py-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <Tag t={STATUS_LABEL[item.status] ?? item.status} c={STATUS_TONE[item.status] ?? "gray"} dot={false} />
                    <code className="font-mono text-[11px] text-ink-800">{item.key}</code>
                    <span className="text-[11px] text-ink-500">{item.summary}</span>
                    {item.service && <span className="text-[10px] text-ink-400">服务 {item.service}</span>}
                  </div>
                  {item.changes.length > 0 && (
                    <ul className="mt-1.5 space-y-0.5 pl-2 text-[10px] text-ink-500">
                      {item.changes.slice(0, 6).map((change, index) => (
                        <li key={index} className="truncate" title={changeText(change)}>· {changeText(change)}</li>
                      ))}
                      {item.changes.length > 6 && <li>· 其余 {item.changes.length - 6} 项差异…</li>}
                    </ul>
                  )}
                </div>
              ))}
            </div>
          </>
        )}
      </div>
    </Modal>
  );
}
