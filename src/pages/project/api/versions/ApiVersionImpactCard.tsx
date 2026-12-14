import type { ImpactAiSummary, ApiVersionImpact } from "@/api/types";
import { Table, Tag } from "@/components/ui";

const RISK_TONE: Record<string, "green" | "amber" | "red"> = { low: "green", medium: "amber", high: "red" };
const RISK_LABEL: Record<string, string> = { low: "低风险", medium: "中风险", high: "高风险" };
const ACTION_LABEL: Record<string, string> = { update: "更新用例", review: "人工核对", regression: "回归验证" };

/** 接口版本影响分析结果：风险、调用方、用例、缺口与 AI 解读。 */
export function ApiVersionImpactCard({ impact, ai }: { impact: ApiVersionImpact; ai?: ImpactAiSummary }) {
  const { consumers } = impact;
  return (
    <div className="space-y-3">
      <div className="rounded-lg border border-line p-3">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-[12px] font-medium text-ink-800">变更影响</span>
          <Tag t={RISK_LABEL[impact.risk.level] ?? impact.risk.level} c={RISK_TONE[impact.risk.level] ?? "gray"} dot={false} />
          <span className="text-[10px] text-ink-400">
            破坏性 {impact.diffCounts.breaking} · 需确认 {impact.diffCounts.review} · 兼容 {impact.diffCounts.compatible} · 关联用例 {impact.caseCount}
          </span>
        </div>
        <div className="mt-2 flex flex-wrap gap-1.5">
          {impact.risk.reasons.map((reason) => <Tag key={reason} t={reason} c="gray" dot={false} />)}
        </div>
      </div>

      {(consumers.requirements.length > 0 || consumers.pages.length > 0 || consumers.frontend.length > 0 || consumers.callers.length > 0 || consumers.scenarios.length > 0) && (
        <div className="rounded-lg border border-line p-3">
          <div className="mb-2 text-[12px] font-medium text-ink-800">受影响调用方与业务</div>
          <div className="space-y-1.5 text-[11px] text-ink-600">
            {consumers.requirements.map((req) => (
              <div key={req.id}>需求：{req.id} {req.title}{req.features.length ? `（功能点：${req.features.map((f) => f.name).join("、")}）` : ""}</div>
            ))}
            {consumers.pages.map((page) => <div key={page.id}>页面：{page.name}{page.owner ? ` · 负责人 ${page.owner}` : ""}</div>)}
            {consumers.scenarios.map((item) => <div key={item.id}>场景：{item.id} {item.name}</div>)}
            {consumers.frontend.map((link, index) => (
              <div key={`fe-${index}`}>前端：{link.fromSystem || link.fromRepo} · <span className="font-mono text-[10px]">{link.fromFile}</span></div>
            ))}
            {consumers.callers.map((link, index) => (
              <div key={`be-${index}`}>跨服务：{link.fromSystem || link.fromRepo} · <span className="font-mono text-[10px]">{link.fromFile}</span></div>
            ))}
          </div>
        </div>
      )}

      <div className="rounded-lg border border-line p-3">
        <div className="mb-2 text-[12px] font-medium text-ink-800">受影响用例（{impact.cases.length}）</div>
        {impact.cases.length === 0 ? (
          <div className="text-[11px] text-ink-400">该接口暂无关联系例</div>
        ) : (
          <Table
            cols={["用例", "标题", "优先级", "建议动作", "影响原因"]}
            rows={impact.cases.map((item) => [
              <span key="id" className="font-mono text-[10px]">{item.caseId}</span>,
              item.title,
              item.priority,
              <Tag key="a" t={ACTION_LABEL[item.action] ?? item.action} c={item.action === "update" ? "amber" : "blue"} dot={false} />,
              <span key="r" className="text-[11px] text-ink-600">{item.reasons.join("；")}</span>,
            ])}
          />
        )}
      </div>

      {impact.gaps.length > 0 && (
        <div className="rounded-lg border border-amber-200 bg-amber-50/50 p-3">
          <div className="mb-1.5 text-[12px] font-medium text-amber-700">测试缺口（{impact.gaps.length}）</div>
          {impact.gaps.map((gap, index) => (
            <div key={`${gap.field}-${index}`} className="text-[11px] text-amber-800">
              <span className="font-mono text-[10px]">{gap.field}</span>：{gap.suggestion}
            </div>
          ))}
        </div>
      )}

      {ai && (
        <div className="rounded-lg border border-violet-200 bg-violet-50/40 p-3">
          <div className="mb-1.5 flex items-center gap-2">
            <span className="text-[12px] font-medium text-ink-800">AI 影响解读</span>
            <Tag t={ai.status === "ok" ? "AI 生成" : "规则降级"} c={ai.status === "ok" ? "green" : "amber"} dot={false} />
          </div>
          <div className="text-[11px] text-ink-700">{ai.summary}</div>
          {ai.points.length > 0 && (
            <ul className="mt-1.5 list-disc space-y-0.5 pl-4 text-[11px] text-ink-600">
              {ai.points.map((point, index) => (
                <li key={index}>{point.text}{(point.evidence ?? []).length > 0 && <span className="ml-1 font-mono text-[10px] text-ink-400">[{point.evidence!.join("; ")}]</span>}</li>
              ))}
            </ul>
          )}
          {ai.testFocus.length > 0 && <div className="mt-1.5 text-[11px] text-ink-600"><span className="font-medium">测试关注点：</span>{ai.testFocus.join("；")}</div>}
          {ai.riskExplanation.length > 0 && <div className="mt-1 text-[11px] text-ink-600"><span className="font-medium">风险说明：</span>{ai.riskExplanation.join("；")}</div>}
          {ai.reason && <div className="mt-1 text-[10px] text-ink-400">降级原因：{ai.reason}</div>}
        </div>
      )}
    </div>
  );
}
