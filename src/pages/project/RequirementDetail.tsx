import { useState } from "react";
import { useParams } from "react-router-dom";
import { prdApi, requirementsApi, testcasesApi } from "@/api";
import type { PrdResponse } from "@/api/prd";
import type { Requirement, TestCase } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { downloadBlob } from "@/lib/download";
import { Btn, Card, Empty, Icon } from "@/components/ui";
import { PrdDocument } from "@/components/business";
import { RequirementSidebar } from "./requirement/RequirementSidebar";
import { CoverageSummaryCard } from "./requirement/CoverageSummaryCard";
import { ReviewCard } from "./requirement/ReviewCard";
import { RelatedCasesCard } from "./requirement/RelatedCasesCard";
import { RelatedDefectsCard } from "./requirement/RelatedDefectsCard";
import { PrototypeSection } from "./requirement/PrototypeSection";
import { ApiDesignSection } from "./requirement/ApiDesignSection";
import { CaseSectionLinks } from "./requirement/CaseSectionLinks";

/** 需求详情：需求是"业务-技术-测试"图谱的中心节点。
 * 左栏：需求信息 / 覆盖与执行 / 关联用例 / 关联缺陷；右栏：原型 → 接口设计 → 规范化 PRD。 */
export function RequirementDetail() {
  const { rid = "" } = useParams<{ rid: string }>();
  const { data: req, setData: setReq } = useAsync<Requirement | null>(
    () => requirementsApi.get(rid).then((r) => r ?? null), [rid], null);
  const { data: children } = useAsync(
    () => req ? requirementsApi.children(req.id) : Promise.resolve([]), [req?.id], [] as Requirement[]);
  const { data: prd, reload: reloadPrd } = useAsync<PrdResponse | null>(
    () => prdApi.get(rid).then((r) => r ?? null).catch(() => null), [rid], null);
  const { data: relatedCases, reload: reloadCases } = useAsync<TestCase[]>(
    () => testcasesApi.list(rid).catch(() => []), [rid], []);
  const { projectId, toast } = useApp();

  const [regenerating, setRegenerating] = useState(false);
  const [exporting, setExporting] = useState(false);

  if (!req) {
    return (
      <div className="grid gap-4 xl:grid-cols-[300px_minmax(0,1fr)]">
        <div className="h-96 animate-pulse rounded-card border border-line bg-white" />
        <div className="h-96 animate-pulse rounded-card border border-line bg-white" />
      </div>
    );
  }

  const regenerate = async () => {
    setRegenerating(true);
    try {
      await prdApi.regenerate();
      await reloadPrd();
      toast("PRD 已由产品文档 AGENT 重新还原（含规范化 v2 章节）");
    } catch (e) {
      toast(e instanceof Error ? e.message : "重新生成失败");
    } finally {
      setRegenerating(false);
    }
  };

  const exportMd = async () => {
    setExporting(true);
    try {
      downloadBlob(`${req.id}-prd.md`, await prdApi.exportMd(req.id));
    } catch (e) {
      toast(e instanceof Error ? e.message : "导出失败");
    } finally {
      setExporting(false);
    }
  };

  return (
    <div className="grid gap-4 xl:grid-cols-[300px_minmax(0,1fr)]">
      {/* 左：需求信息 + 覆盖与执行 + 关联用例 + 关联缺陷 */}
      <div className="flex h-fit flex-col gap-4">
        <RequirementSidebar req={req} children={children} onSaved={setReq} />
        <CoverageSummaryCard prd={prd} cases={relatedCases} requirementId={req.id} />
        <ReviewCard requirementId={req.id} title={req.title} onEnriched={() => { void reloadPrd(); }} />
        <RelatedCasesCard requirementId={req.id} cases={relatedCases} onGenerated={reloadCases} />
        <RelatedDefectsCard requirementId={req.id} />
      </div>

      {/* 右：用例分组入口 → 原型 → 接口设计 → 产品文档 AGENT 还原的 PRD */}
      <div className="space-y-3">
        <CaseSectionLinks prd={prd} cases={relatedCases} requirementId={req.id} />
        <PrototypeSection req={req} />
        <ApiDesignSection req={req} />

        <div className="flex items-center justify-between gap-3 rounded-card border border-line bg-white px-5 py-3">
          <div>
            <div className="text-[13px] font-semibold text-ink-900">需求文档（规范化 v2）</div>
            <div className="mt-0.5 text-[11px] text-ink-500">
              代码证据还原 + 规范化补齐
            </div>
          </div>
          <div className="flex shrink-0 items-center gap-2">
            {prd && (
              <Btn v="secondary" size="sm" loading={exporting} onClick={exportMd}>
                <Icon name="folder" size={13} />
                导出 MD
              </Btn>
            )}
            <Btn v="secondary" size="sm" loading={regenerating} onClick={regenerate}>
              <Icon name="spinner" size={13} className={regenerating ? "animate-spin" : "hidden"} />
              重新还原
            </Btn>
          </div>
        </div>

        {prd ? (
          <PrdDocument
            doc={prd.doc}
            domain={prd.domain}
            coverage={prd.coverage}
            generatedAt={prd.generatedAt || prd.doc.generatedAt}
            projectId={projectId}
            requirementId={req.id}
          />
        ) : (
          <Card>
            <Empty text="该需求尚未被产品文档 AGENT 还原，点击「重新还原」生成。" />
          </Card>
        )}
      </div>
    </div>
  );
}
