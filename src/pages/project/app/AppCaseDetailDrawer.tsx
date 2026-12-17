import { useEffect, useState } from "react";
import { appAutoApi } from "@/api";
import type { AppCase, AppRun } from "@/api/app-types";
import { useApp } from "@/store/app";
import { Btn, Tag, Textarea } from "@/components/ui";
import { DetailDrawer } from "@/components/business";
import { AppCaseRunHistory } from "./AppCaseRunHistory";

/** 用例详情抽屉：IR 步骤、Appium 脚本、数据集（数据驱动），以及该用例的执行历史。 */
export function AppCaseDetailDrawer({ detail, runs, onClose, onOpenRun, onRerun, onViewAll, onSaved, busy }: {
  detail: AppCase | null;
  runs: AppRun[];
  onClose: () => void;
  onOpenRun: (run: AppRun) => void;
  onRerun: (run: AppRun) => void;
  onViewAll: () => void;
  onSaved?: () => void;
  busy?: boolean;
}) {
  const { toast } = useApp();
  const [dsText, setDsText] = useState("[]");
  const [dsBusy, setDsBusy] = useState(false);
  useEffect(() => {
    setDsText(JSON.stringify(detail?.datasets ?? [], null, 2));
  }, [detail?.id]);

  if (!detail) return null;

  const saveDatasets = async () => {
    let parsed: unknown;
    try {
      parsed = JSON.parse(dsText || "[]");
      if (!Array.isArray(parsed)) throw new Error("需要 JSON 数组");
    } catch (e) {
      toast(`数据集 JSON 非法：${e instanceof Error ? e.message : "解析失败"}`);
      return;
    }
    setDsBusy(true);
    try {
      await appAutoApi.saveDatasets(detail.id, parsed as { name?: string; values: Record<string, string> }[]);
      toast("数据集已保存：批量执行时会按数据集逐行跑");
      onSaved?.();
    } catch (e) {
      toast(e instanceof Error ? e.message : "保存数据集失败");
    } finally { setDsBusy(false); }
  };

  return (
    <DetailDrawer open title={detail.title} onClose={onClose}
      fields={[
        { label: "用例 ID", value: detail.id },
        { label: "状态", value: detail.status },
        { label: "框架", value: detail.framework },
        { label: "安全扫描", value: detail.scan?.verdict || "-" },
        { label: "步骤数", value: detail.irSteps?.length ?? 0 },
        { label: "数据集", value: `${detail.datasets?.length ?? 0} 组` },
      ]}>
      <div className="space-y-2">
        <div className="text-[11px] font-medium text-ink-600">App IR 步骤</div>
        {detail.irSteps?.map((s) => (
          <div key={s.index} className="flex flex-col gap-1 border-b border-line/60 py-1.5 last:border-0">
            <div className="flex items-center gap-2 text-[11px] text-ink-600">
              <span className="font-mono text-ink-400">{s.index}</span>
              <Tag t={s.keyword.replace(/^design_/, "")} c={s.keyword === "assert" ? "green" : "blue"} dot={false} />
              <span className="min-w-0 flex-1 break-words">{s.raw}</span>
              {s.confidence === "low" && <span className="shrink-0 text-rose-600">需核对</span>}
            </div>
            {s.keyword === "assert" && s.args?.expected && (
              <div className="pl-7 text-[10px] text-ink-500">断言：{String(s.args.expected)}</div>
            )}
          </div>
        ))}
        <div className="pt-2 text-[11px] font-medium text-ink-600">数据集（数据驱动 · 步骤里用 {'{{变量名}}'} 引用）</div>
        <Textarea className="w-full font-mono text-[10px]" rows={6} value={dsText} onChange={(e) => setDsText(e.target.value)}
          placeholder='[{"name": "分类 A", "values": {"分类": "The Brit"}}]' />
        <div className="flex justify-end">
          <Btn v="secondary" size="sm" loading={dsBusy} onClick={() => void saveDatasets()}>保存数据集</Btn>
        </div>
        <div className="pt-2 text-[11px] font-medium text-ink-600">Appium 脚本草稿（图像步骤需人工替换）</div>
        <pre className="max-h-80 overflow-auto rounded-lg bg-ink-900 p-3 font-mono text-[10px] leading-4 text-emerald-300">
          {detail.script}
        </pre>
      </div>
      <AppCaseRunHistory item={detail} runs={runs} onOpenRun={onOpenRun} onRerun={onRerun} onViewAll={onViewAll} busy={busy} />
    </DetailDrawer>
  );
}
