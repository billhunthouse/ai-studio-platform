import { useNavigate } from "react-router-dom";
import type { PrdResponse } from "@/api/prd";
import type { TestCase } from "@/api/types";
import { useApp } from "@/store/app";
import { Card, Icon } from "@/components/ui";

type SectionKey = "acceptance" | "nfr" | "exception";

const SECTIONS: Array<{ key: SectionKey; label: string; hint: string }> = [
  { key: "acceptance", label: "验收标准", hint: "Given-When-Then 验收点" },
  { key: "nfr", label: "非功能需求", hint: "性能 / 兼容 / 安全量化指标" },
  { key: "exception", label: "异常与边界", hint: "负面场景与边界约束" },
];

/** 需求详情右栏：三组章节入口单独成组，点击精准跳转「本需求 + 本章节」的用例列表。 */
export function CaseSectionLinks({ prd, cases, requirementId, requirementScope }: {
  prd: PrdResponse | null;
  cases: TestCase[];
  requirementId: string;
  requirementScope?: "current" | "descendants";
}) {
  const { projectId } = useApp();
  const navigate = useNavigate();
  const effectiveScope = requirementScope ?? "current";
  const s = prd?.doc.sections;

  const docCounts: Record<SectionKey, number> = {
    acceptance: s?.acceptance?.length ?? 0,
    nfr: s?.nfr?.length ?? 0,
    exception: s?.exceptions?.length ?? 0,
  };
  const caseCounts = SECTIONS.reduce((acc, item) => {
    acc[item.key] = cases.filter((c) => c.sourceSection === item.key).length;
    return acc;
  }, {} as Record<SectionKey, number>);

  return (
    <Card title="关联用例分组" extra={
      <span className="text-[10px] text-ink-400">本需求 · 按 PRD 章节精准筛选</span>
    }>
      <div className="space-y-1.5">
        {SECTIONS.map((item) => (
          <button key={item.key}
            onClick={() => navigate(`/project/${projectId}/testcases?requirement=${encodeURIComponent(requirementId)}&requirementScope=${effectiveScope}&section=${item.key}`)}
            className="flex w-full items-center gap-3 rounded-lg border border-line px-3 py-2 text-left transition-colors hover:border-brand-300 hover:bg-brand-50/40">
            <span className="min-w-0 flex-1">
              <span className="block text-[12px] font-medium text-ink-800">{item.label}</span>
              <span className="block text-[10px] text-ink-400">{item.hint}</span>
            </span>
            <span className="shrink-0 text-[11px] text-ink-500">
              {docCounts[item.key]} 项 · <b className="tabular-nums text-brand-600">{caseCounts[item.key]}</b> 条用例
            </span>
            <Icon name="arrow-right" size={13} className="shrink-0 text-ink-400" />
          </button>
        ))}
      </div>
      <p className="mt-2 text-[10px] leading-4 text-ink-400">
        未归组的存量用例可在用例列表「编辑」中手工补标；补充生成前会先预览去重结果。
      </p>
    </Card>
  );
}
