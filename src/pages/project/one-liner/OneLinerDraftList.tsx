import { useEffect, useState } from "react";
import { oneLinerApi } from "@/api";
import type { OneLinerDraft } from "@/api";
import { Btn, Empty, Tag } from "@/components/ui";
import { useApp } from "@/store/app";

const tone = (v: string) => v === "passed" ? "green" : v === "warned" ? "amber" : "red";

/** 草稿箱：统一状态机，人工确认后按端发布为正式资产。 */
export function OneLinerDraftList({ refreshKey, onPublished }: {
  refreshKey: number;
  onPublished: (target: string) => void;
}) {
  const { toast } = useApp();
  const [items, setItems] = useState<OneLinerDraft[]>([]);
  const [busy, setBusy] = useState("");

  const load = () => oneLinerApi.drafts().then(setItems).catch((e) =>
    toast(e instanceof Error ? e.message : "加载草稿失败"));
  useEffect(() => { void load(); }, [refreshKey]);

  const publish = async (d: OneLinerDraft) => {
    setBusy(d.id);
    try {
      const r = await oneLinerApi.publish(d.id);
      toast(`已发布到 ${r.collection}（${r.assetId}），可在对应页面执行`);
      await load();
      onPublished(d.target);
    } catch (e) {
      toast(e instanceof Error ? e.message : "发布失败");
    } finally { setBusy(""); }
  };

  const remove = async (d: OneLinerDraft) => {
    setBusy(d.id);
    try {
      await oneLinerApi.remove(d.id);
      toast("草稿已删除");
      await load();
    } catch (e) {
      toast(e instanceof Error ? e.message : "删除失败");
    } finally { setBusy(""); }
  };

  if (!items.length) return <Empty text="暂无草稿；先在「生成」页输入一句话并保存" />;

  return <div className="max-h-[52vh] space-y-2 overflow-y-auto pr-1">
    {items.map((d) => <div key={d.id} className="rounded-lg border border-line p-3">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="truncate text-[12px] font-medium text-ink-800" title={d.title}>{d.title}</div>
          <div className="mt-1 flex flex-wrap items-center gap-1.5 text-[10px] text-ink-400">
            <Tag t={d.targetLabel} c="blue" dot={false} />
            <Tag t={d.status} c={d.status === "已发布" ? "green" : "amber"} dot={false} />
            <Tag t={d.scan?.verdict || "passed"} c={tone(d.scan?.verdict || "passed")} dot={false} />
            <span>{d.irSteps?.length ?? 0} 步 · {d.priority}</span>
            {d.needsReview && <span className="text-rose-600">需人工核对</span>}
          </div>
          {d.status === "已发布" && d.assetId &&
            <div className="mt-1 font-mono text-[10px] text-ink-500">资产 {d.assetId}</div>}
        </div>
        <div className="flex shrink-0 gap-1">
          {d.status === "草稿" && <>
            <Btn v="secondary" size="sm" loading={busy === d.id} onClick={() => void publish(d)}>确认发布</Btn>
            <Btn v="danger" size="sm" disabled={busy === d.id} onClick={() => void remove(d)}>删除</Btn>
          </>}
        </div>
      </div>
      {d.warnings?.length > 0 &&
        <div className="mt-2 text-[10px] leading-4 text-amber-700">{d.warnings.join("；")}</div>}
    </div>)}
  </div>;
}
