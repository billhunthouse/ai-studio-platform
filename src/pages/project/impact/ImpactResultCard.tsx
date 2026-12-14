import type { ImpactResult } from "@/api/types";
import { Card, Stat, Table, Tag } from "@/components/ui";
import { ImpactCodeLinkedNote, ImpactLinkageSections, ImpactUntestedMethods } from "./ImpactSections";
import { CodeDiffViewer } from "./CodeDiffViewer";
import { ImpactAiSection } from "./ImpactAiSection";
import { RadarChangeGroupSection, RadarFeatureSection, RadarNotifySection, RadarRegressionSection, RadarRequirementChangesSection } from "./RadarSections";

const RISK_COLOR: Record<string, "green" | "gray" | "amber" | "red"> = {
  none: "gray", low: "green", medium: "amber", high: "red",
};
const RISK_LABEL: Record<string, string> = { none: "无影响", low: "低", medium: "中", high: "高" };

export { RISK_COLOR, RISK_LABEL };

/** 变更影响分析结果区：统计条 + 雷达报告（如有）+ 用例/接口/文件明细 + 边界声明 */
export function ImpactResultCard({ result }: { result: ImpactResult }) {
  return (
    <>
      <div className="grid grid-cols-4 gap-4">
        <Stat label="变更文件" value={result.changedTotal} />
        <Stat label="受影响接口" value={result.affectedApis.length + result.uncoveredApis.length} />
        <Stat label="推荐回归用例" value={result.recommendedCases.length} />
        <Stat label="风险等级" value={RISK_LABEL[result.risk.level]} />
      </div>

      <Card title={`分析结果 · ${result.runId}（${result.label}${result.analyzedRepo ? ` · ${result.analyzedRepo.system || result.analyzedRepo.name}` : ""}）`}
        extra={<div className="flex items-center gap-2">
          {result.methodLevel && <Tag t="方法级" c="blue" dot={false} />}
          {result.radar && <Tag t="雷达报告" c="green" dot={false} />}
          <Tag t={`风险 ${RISK_LABEL[result.risk.level]}`} c={RISK_COLOR[result.risk.level]} dot={false} />
        </div>}>
        <div className="mb-3 flex flex-wrap gap-1.5">
          {result.risk.reasons.map((r) => <Tag key={r} t={r} c="gray" dot={false} />)}
        </div>
        {result.methodLevelNote && (
          <div className="mb-3 rounded-lg bg-ink-50 px-3 py-2 text-[11px] text-ink-600">{result.methodLevelNote}</div>
        )}
        <ImpactAiSection result={result} />
        {result.codeDiff && <div className="mb-4"><CodeDiffViewer diff={result.codeDiff} /></div>}

        {/* 雷达报告四区块（老 analyze 结果无 radar 字段时不渲染，向后兼容） */}
        {result.radar && (
          <>
            <RadarFeatureSection radar={result.radar} />
            <RadarChangeGroupSection radar={result.radar} />
            <RadarRegressionSection radar={result.radar} />
            <RadarNotifySection radar={result.radar} />
            <RadarRequirementChangesSection radar={result.radar} />
          </>
        )}

        {(result.changedMethods ?? []).length > 0 && (
          <div className="mb-4">
            <div className="mb-1.5 text-xs font-medium">变更方法（{result.changedMethods!.length}）</div>
            <div className="flex flex-wrap gap-1.5">
              {result.changedMethods!.map((m) => (
                <Tag key={m.id} t={`${m.id}${m.change === "deleted" ? "（已删除）" : ""}`}
                  c={m.change === "deleted" ? "gray" : "blue"} dot={false} />
              ))}
            </div>
          </div>
        )}

        <div className="mb-4">
          <div className="mb-1.5 text-xs font-medium">应重跑用例（{result.recommendedCases.length}）</div>
          <Table
            cols={["用例", "标题", "关联接口", "入选理由"]}
            rows={result.recommendedCases.map((c) => [c.caseId, c.title, c.relatedApi, c.reason])}
          />
          {result.recommendedCases.length === 0 && (
            <div className="px-2 py-3 text-xs text-ink-400">没有可重跑的关联用例：受影响接口均未被用例覆盖，需人工确认回归范围。</div>
          )}
        </div>

        <ImpactCodeLinkedNote result={result} />
        <ImpactUntestedMethods result={result} />
        <ImpactLinkageSections result={result} />

        <div className="mb-4">
          <div className="mb-1.5 text-xs font-medium">有测试覆盖的受影响接口（{result.affectedApis.length}）</div>
          <Table
            cols={["接口", "摘要", "入口", "命中文件", "方法级路径"]}
            rows={result.affectedApis.map((a) => [
              `${a.method} ${a.path}`, a.summary, a.entryPoint || "—", a.files.join("、"),
              (a.methods ?? []).length
                ? `${a.methods!.map((m) => m.method).join("、")}（${a.methods![0].depth} 层）`
                : "—",
            ])}
          />
        </div>

        {result.uncoveredApis.length > 0 && (
          <div className="mb-4 rounded-lg border border-amber-200 bg-amber-50/50 p-3">
            <div className="mb-1.5 text-xs font-medium text-amber-700">
              未覆盖的受影响接口（{result.uncoveredApis.length}）——建议补用例，不计入回归推荐
            </div>
            <Table
              cols={["接口", "摘要", "入口", "方法级路径"]}
              rows={result.uncoveredApis.map((a) => [
                `${a.method} ${a.path}`, a.summary, a.entryPoint || "—",
                (a.methods ?? []).length ? a.methods!.map((m) => m.method).join("、") : "—",
              ])}
            />
          </div>
        )}

        {result.unmatchedFiles.length > 0 && (
          <div className="mb-4">
            <div className="mb-1.5 text-xs font-medium">未匹配到代码产物的变更文件（{result.unmatchedFiles.length}）</div>
            <pre className="max-h-40 overflow-auto rounded bg-ink-50 p-2 text-[11px] text-ink-600">{result.unmatchedFiles.join("\n")}</pre>
          </div>
        )}

        <div className="rounded-lg bg-ink-50 p-3 text-[11px] text-ink-500">
          <div className="mb-1 font-medium text-ink-600">分析边界（必读）</div>
          <ul className="list-disc pl-4 space-y-0.5">
            {result.boundaries.map((b) => <li key={b}>{b}</li>)}
          </ul>
        </div>
      </Card>
    </>
  );
}
