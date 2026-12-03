import { Link } from "react-router-dom";
import type { PrdResponse } from "@/api/prd";
import type { TestCase } from "@/api/types";
import { useApp } from "@/store/app";
import { Card, Icon, Progress, Tag } from "@/components/ui";

const LAYERS = [
  { key: "页面", aliases: ["页面", "page"] },
  { key: "接口", aliases: ["接口", "api"] },
  { key: "代码", aliases: ["代码", "code_artifact", "code"] },
  { key: "数据表", aliases: ["数据表", "table"] },
];

/** 覆盖摘要：四层追溯覆盖（PRD traceability）+ 用例执行统计（lastRun 聚合） */
export function CoverageSummaryCard({
  prd,
  cases,
  requirementId,
}: {
  prd: PrdResponse | null;
  cases: TestCase[];
  requirementId: string;
}) {
  const { projectId } = useApp();
  const trace = prd?.doc.sections.traceability;
  const coveredLayers = prd?.doc.sections.coverage?.coveredLayers ?? [];

  const layerState = LAYERS.map((layer) => {
    const row = trace?.rows.find((r) => layer.aliases.some((a) => r.layer.includes(a)));
    const covered = row
      ? row.count > 0 && !/缺|无/.test(row.status)
      : layer.aliases.some((a) => coveredLayers.some((c) => c.includes(a)));
    return { label: layer.key, covered, count: row?.count ?? 0 };
  });
  const coveredCount = layerState.filter((l) => l.covered).length;

  const executed = cases.filter((c) => c.lastRun?.verdict);
  const passed = executed.filter((c) => c.lastRun?.verdict === "通过" || c.lastRun?.verdict === "已执行");
  const failed = executed.filter((c) => !["通过", "已执行", "跳过"].includes(c.lastRun?.verdict ?? ""));
  const latest = executed.map((c) => c.lastRun?.at ?? "").sort().reverse()[0] ?? "";

  return (
    <Card className="h-fit" title="覆盖与执行"
      extra={<span className="text-[10px] text-ink-400">{coveredCount}/4 层</span>}>
      {/* 四层追溯覆盖 */}
      <div className="flex flex-wrap gap-1.5">
        {layerState.map((l) => (
          <span key={l.label}
            className={`inline-flex items-center gap-1 rounded-md px-2 py-1 text-[10px] font-medium ring-1 ring-inset ${
              l.covered
                ? "bg-emerald-50 text-emerald-700 ring-emerald-200"
                : "bg-ink-50 text-ink-400 ring-ink-200"
            }`}>
            <Icon name={l.covered ? "check" : "close"} size={10} />
            {l.label}{l.count > 0 ? ` ${l.count}` : ""}
          </span>
        ))}
      </div>

      {/* 用例执行统计 */}
      <div className="mt-3 border-t border-ink-100 pt-3">
        <div className="mb-1.5 flex items-center justify-between text-[11px]">
          <span className="text-ink-500">用例执行</span>
          <span className="text-ink-400">
            {cases.length > 0 ? `通过 ${passed.length} / ${cases.length}` : "暂无用例"}
          </span>
        </div>
        <Progress value={cases.length ? Math.round((passed.length / cases.length) * 100) : 0} />
        <div className="mt-2 flex flex-wrap items-center gap-1.5 text-[10px]">
          {failed.length > 0 && <Tag t={`失败 ${failed.length}`} c="red" dot={false} />}
          {cases.length - executed.length > 0 && (
            <Tag t={`未执行 ${cases.length - executed.length}`} c="gray" dot={false} />
          )}
          {latest && <span className="text-ink-400">最近执行 {latest}</span>}
        </div>
      </div>

      <Link to={`/project/${projectId}/trace/panorama?requirementId=${encodeURIComponent(requirementId)}`}
        className="mt-3 flex items-center justify-center gap-1 rounded-lg border border-line py-2 text-[11px] font-medium text-brand-600 hover:bg-brand-50">
        查看全景追踪矩阵 <Icon name="arrow-right" size={12} />
      </Link>
    </Card>
  );
}
