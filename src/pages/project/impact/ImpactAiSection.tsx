import { useEffect, useState } from "react";
import { impactApi } from "@/api";
import type { ImpactAiSummary, ImpactResult } from "@/api/types";
import { useApp } from "@/store/app";
import { Btn, Tag } from "@/components/ui";

/** AI 影响解读区：确定性分析为主，AI 只做归纳与测试建议，可随时刷新。 */
export function ImpactAiSection({ result }: { result: ImpactResult }) {
  const { toast } = useApp();
  const [ai, setAi] = useState<ImpactAiSummary | null>(result.aiSummary ?? null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { setAi(result.aiSummary ?? null); }, [result.runId, result.aiSummary]);
  const generate = async () => {
    if (!result.runId) { toast("请先完成一次分析并保存记录"); return; }
    setBusy(true);
    try {
      const value = await impactApi.aiSummary(result.runId, true);
      setAi(value);
      toast(value.status === "ok" ? "AI 影响解读已生成" : "AI 不可用，已展示规则摘要");
    } catch (e) {
      toast(e instanceof Error ? e.message : "AI 解读生成失败");
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="mb-4 rounded-lg border border-violet-200 bg-violet-50/40 p-3">
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <span className="text-xs font-medium text-ink-800">AI 影响解读</span>
        {ai && <Tag t={ai.status === "ok" ? "AI 生成" : "规则降级"} c={ai.status === "ok" ? "green" : "amber"} dot={false} />}
        <span className="flex-1" />
        <Btn v="secondary" size="sm" loading={busy} onClick={() => void generate()}>{ai ? "重新生成" : "生成 AI 解读"}</Btn>
      </div>
      {!ai ? (
        <div className="text-[11px] text-ink-500">基于当前结构化影响结果生成通俗解读与测试重点；不会改变确定性影响清单。</div>
      ) : (
        <div className="space-y-2 text-[11px]">
          <div className="text-ink-700">{ai.summary}</div>
          {ai.points.length > 0 && (
            <div>
              <div className="mb-1 font-medium text-ink-600">影响解读</div>
              <ul className="list-disc space-y-0.5 pl-4 text-ink-600">
                {ai.points.map((point, index) => (
                  <li key={index}>
                    {point.text}
                    {(point.evidence ?? []).length > 0 && <span className="ml-1 font-mono text-[10px] text-ink-400">[{point.evidence!.join("; ")}]</span>}
                  </li>
                ))}
              </ul>
            </div>
          )}
          {ai.testFocus.length > 0 && (
            <div><span className="font-medium text-ink-600">测试关注点：</span>{ai.testFocus.join("；")}</div>
          )}
          {ai.riskExplanation.length > 0 && (
            <div><span className="font-medium text-ink-600">风险说明：</span>{ai.riskExplanation.join("；")}</div>
          )}
          {ai.reason && <div className="text-[10px] text-ink-400">降级原因：{ai.reason}</div>}
        </div>
      )}
    </div>
  );
}
