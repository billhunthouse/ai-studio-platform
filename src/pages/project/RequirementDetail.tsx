import { useState } from "react";
import { useLocation, useNavigate, useParams } from "react-router-dom";
import { prdApi, requirementsApi, testcasesApi } from "@/api";
import type { PrdResponse } from "@/api/prd";
import type { Requirement, RequirementReview, TestCase } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { downloadBlob } from "@/lib/download";
import { Btn, Card, Empty, Icon, Tag } from "@/components/ui";
import { PrdDocument } from "@/components/business";
import { RequirementSidebar } from "./requirement/RequirementSidebar";
import { CoverageSummaryCard } from "./requirement/CoverageSummaryCard";
import { ReviewCard } from "./requirement/ReviewCard";
import { RequirementApprovalCard } from "./requirement/RequirementApprovalCard";
import { DeterministicQualityPanel } from "./requirement/DeterministicQualityPanel";
import { RelatedCasesCard } from "./requirement/RelatedCasesCard";
import { RelatedDefectsCard } from "./requirement/RelatedDefectsCard";
import { PrototypeSection } from "./requirement/PrototypeSection";
import { ApiDesignSection } from "./requirement/ApiDesignSection";
import { cx } from "@/lib/cx";
import { requirementReturnTarget } from "./requirement/navigation";
import { useRequirementApproval } from "./requirement/useRequirementApproval";
import { approvalStatusLabel } from "./requirement/approvalState";

type DetailTab = "overview" | "review" | "testing" | "design" | "activity";

const TABS: Array<{ key: DetailTab; label: string }> = [
  { key: "overview", label: "概览" },
  { key: "review", label: "评审" },
  { key: "testing", label: "测试与追踪" },
  { key: "design", label: "设计与文档" },
  { key: "activity", label: "活动" },
];

/** 需求详情：先展示真实结论，再按工作上下文展开现有业务能力。 */
export function RequirementDetail() {
  const { pid = "", rid = "" } = useParams<{ pid: string; rid: string }>();
  return <RequirementDetailContent key={`${pid}:${rid}`} pid={pid} rid={rid} />;
}

function RequirementDetailContent({ pid, rid }: { pid: string; rid: string }) {
  const { toast } = useApp();
  const projectId = pid;
  const navigate = useNavigate();
  const location = useLocation();
  const back = requirementReturnTarget(location, pid);
  const returnButton = <Btn v="ghost" size="sm" onClick={() => navigate(back.href, { state: back.state, replace: true })}><Icon name="arrow-right" size={14} className="rotate-180" />{back.label}</Btn>;
  const approvalReview = useRequirementApproval(pid, rid);
  const { approval, loading: approvalLoading, loadError: approvalError } = approvalReview.state;
  const approvalStatus = approvalError ? "加载失败" : approvalLoading ? "加载中" : approval ? approvalStatusLabel(approval) : "状态未知";
  const [tab, setTab] = useState<DetailTab>("overview");
  const [regenerating, setRegenerating] = useState(false);
  const [exporting, setExporting] = useState(false);

  const { data: req, setData: setReq, loading: requirementLoading, error: requirementError, reload: reloadRequirement } = useAsync<Requirement | null>(
    () => requirementsApi.get(rid).then((r) => r ?? null), [rid], null);
  const { data: children } = useAsync(
    () => req ? requirementsApi.children(req.id) : Promise.resolve([]), [req?.id], [] as Requirement[]);
  const { data: prd, reload: reloadPrd } = useAsync<PrdResponse | null>(
    () => prdApi.get(rid).then((r) => r ?? null).catch(() => null), [rid], null);
  // 主需求查看自身及后代用例，子需求只查看当前需求，保持详情页与列表页口径一致。
  const requirementScope: "current" | "descendants" = req?.kind === "sub" ? "current" : "descendants";
  const { data: relatedCases, reload: reloadCases } = useAsync<TestCase[]>(
    () => testcasesApi.list(rid, undefined, requirementScope).catch(() => []), [rid, requirementScope], []);
  const { data: review, reload: reloadReview } = useAsync<RequirementReview | null>(
    () => requirementsApi.reviewDetail(rid).catch(() => null), [rid], null);
  const openDefects = 0;
  if (!req) {
    return <div className="space-y-4">{returnButton}{requirementLoading
      ? <div className="h-96 animate-pulse rounded-card border border-line bg-white" />
      : <Card><p role="alert" className="mb-3 text-sm text-amber-700">{requirementError || "需求不存在或无法访问"}</p><Btn v="secondary" onClick={() => reloadRequirement()}>重新加载需求</Btn></Card>}</div>;
  }

  const regenerate = async () => {
    setRegenerating(true);
    try {
      await prdApi.regenerate();
      await reloadPrd();
      toast("PRD 已由产品文档 AGENT 重新还原（含规范化 v2 章节）");
    } catch (error) {
      toast(error instanceof Error ? error.message : "重新生成失败");
    } finally {
      setRegenerating(false);
    }
  };

  const openPrd = () => setTab("design");

  const exportMd = async () => {
    setExporting(true);
    try {
      downloadBlob(`${req.id}-prd.md`, await prdApi.exportMd(req.id));
    } catch (error) {
      toast(error instanceof Error ? error.message : "导出失败");
    } finally {
      setExporting(false);
    }
  };

  return (
    <div className="space-y-5">
      <div>{returnButton}</div>
      <section className="rounded-card border border-line bg-white px-5 py-5 shadow-card md:px-6">
        <div className="flex flex-col justify-between gap-5 lg:flex-row lg:items-start">
          <div className="min-w-0">
            <div className="font-mono text-[11px] font-semibold tracking-wide text-brand-600">{req.id} · {req.kind === "sub" ? "子需求" : "功能需求"}</div>
            <h1 className="mt-2 text-[22px] font-semibold leading-8 tracking-[-0.025em] text-ink-900">{req.title}</h1>
          </div>
          <div className="flex shrink-0 flex-wrap gap-2">
            <Btn v="secondary" size="sm" onClick={() => setTab("overview")}>查看与编辑</Btn>
            <Btn size="sm" onClick={() => setTab("review")}>
              {approvalError ? "查看评审加载错误" : approvalLoading ? "正在加载评审" : approval?.status === "驳回" ? "重新提交评审" : approval?.status === "待评审" ? "处理评审" : approval?.status === "通过" ? "查看评审结论" : "提交评审"}
            </Btn>
          </div>
        </div>
        <div className="mt-5 flex flex-wrap gap-2 border-t border-ink-100 pt-4">
          <span className="inline-flex items-center gap-2 rounded-lg bg-ink-50 px-2.5 py-1.5 text-[11px] text-ink-500">需求状态 <Tag t={req.status} /></span>
          <span className="inline-flex items-center gap-2 rounded-lg bg-ink-50 px-2.5 py-1.5 text-[11px] text-ink-500">人工评审 <Tag t={approvalStatus} c={approval?.status === "通过" ? "green" : "amber"} /></span>
          <span className="inline-flex items-center gap-2 rounded-lg bg-ink-50 px-2.5 py-1.5 text-[11px] text-ink-500">优先级 <Tag t={req.priority} /></span>
          <span className="rounded-lg bg-ink-50 px-2.5 py-1.5 text-[11px] text-ink-500">负责人 <b className="ml-1 text-ink-800">{req.owner || "-"}</b></span>
          <span className="rounded-lg bg-ink-50 px-2.5 py-1.5 text-[11px] text-ink-500">版本 <b className="ml-1 font-mono text-ink-800">{req.version || "-"}</b></span>
          <span className="rounded-lg bg-ink-50 px-2.5 py-1.5 text-[11px] text-ink-500">更新 <b className="ml-1 text-ink-800">{req.updatedAt || "-"}</b></span>
        </div>
      </section>

      <section className="overflow-hidden rounded-card border border-line bg-white shadow-card">
        <nav className="flex overflow-x-auto border-b border-ink-100 bg-ink-50/50 p-2" aria-label="需求详情工作区">
          {TABS.map((item) => (
            <button key={item.key} onClick={() => setTab(item.key)}
              className={cx("shrink-0 rounded-lg px-4 py-2 text-[12px] transition-colors", tab === item.key ? "bg-white font-semibold text-ink-900 shadow-sm" : "text-ink-500 hover:text-ink-800")}>
              {item.label}
            </button>
          ))}
        </nav>

        <div className="bg-ink-50/20 p-3 md:p-5">
          {tab === "overview" && (
            <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(280px,0.7fr)]">
              <RequirementSidebar req={req} children={children} onSaved={setReq} />
              <Card title="当前阶段">
                <div className="space-y-2 text-[12px]">
                  <div className="flex items-center justify-between rounded-lg bg-ink-50 px-3 py-2.5"><span className="text-ink-500">人工评审</span><Tag t={approvalStatus} c={approvalError ? "amber" : undefined} /></div>
                  <div className="flex items-center justify-between rounded-lg bg-ink-50 px-3 py-2.5"><span className="text-ink-500">AI 质量评估</span><b className="text-ink-800">{review ? (review.result?.dimensions?.length && review.result.dimensions.every((d) => d.status === "failed") ? "待评估（AI 未执行）" : `${review.score} 分`) : "未评估"}</b></div>
                  <div className="flex items-center justify-between rounded-lg bg-ink-50 px-3 py-2.5"><span className="text-ink-500">测试用例</span><b className="text-ink-800">{relatedCases.length} 条</b></div>
                  <div className="flex items-center justify-between rounded-lg bg-ink-50 px-3 py-2.5"><span className="text-ink-500">未关闭缺陷</span><b className="text-ink-800">{openDefects} 个</b></div>
                </div>
              </Card>
            </div>
          )}

          {tab === "review" && (
            <div className="space-y-4">
              <div className="grid gap-4 xl:grid-cols-2">
                <RequirementApprovalCard pid={pid} review={approvalReview} />
                <ReviewCard requirementId={req.id} title={req.title} onEnriched={() => { void reloadPrd(); }} onReviewed={() => void reloadReview()} />
              </div>
              <DeterministicQualityPanel requirementId={req.id} onOpenPrd={openPrd} />
            </div>
          )}

          {tab === "testing" && (
            <div className="grid gap-4 xl:grid-cols-2">
              <CoverageSummaryCard prd={prd} cases={relatedCases} requirementId={req.id} />
              <RelatedCasesCard requirementId={req.id} cases={relatedCases} requirementScope={requirementScope} onGenerated={reloadCases} />
              <RelatedDefectsCard requirementId={req.id} />
            </div>
          )}

          {tab === "design" && (
            <div className="space-y-4">
              <div className="grid gap-4 xl:grid-cols-2"><PrototypeSection req={req} /><ApiDesignSection req={req} /></div>
              <div className="flex flex-col justify-between gap-3 rounded-card border border-line bg-white px-5 py-3 sm:flex-row sm:items-center">
                <div><div className="text-[13px] font-semibold text-ink-900">需求文档（规范化 v2）</div><div className="mt-0.5 text-[11px] text-ink-500">代码证据还原 + 规范化补齐</div></div>
                <div className="flex gap-2">{prd && <Btn v="secondary" size="sm" loading={exporting} onClick={exportMd}>导出 MD</Btn>}<Btn v="secondary" size="sm" loading={regenerating} onClick={regenerate}>重新还原</Btn></div>
              </div>
              {prd ? <PrdDocument doc={prd.doc} domain={prd.domain} coverage={prd.coverage} generatedAt={prd.generatedAt || prd.doc.generatedAt} projectId={projectId} requirementId={req.id} /> : <Card><Empty text="该需求尚未被产品文档 AGENT 还原，点击「重新还原」生成。" /></Card>}
            </div>
          )}

          {tab === "activity" && (
            <Card title="人工评审活动" extra={<span className="text-[10px] text-ink-400">{approval?.events.length ?? 0} 条记录</span>}>
              {approvalError ? <p role="alert" className="text-sm text-amber-700">{approvalError}</p> : approvalLoading ? <p className="text-sm text-ink-500">正在加载评审活动…</p> : !approval?.events.length ? <Empty text="暂无人工评审活动" /> : <div className="space-y-3">{[...approval.events].reverse().map((event) => <div key={event.id} className="border-l-2 border-brand-200 pl-3"><div className="flex flex-wrap items-center justify-between gap-2"><span className="text-[11px] font-medium text-ink-800">{event.action} · {event.actor}</span><span className="text-[10px] text-ink-400">{event.createdAt}</span></div><div className="mt-1 text-[10px] text-ink-500">第 {event.round} 轮 · {event.fromStatus} → {event.toStatus}</div>{event.content && <div className="mt-1 text-[11px] leading-5 text-ink-600">{event.content}</div>}</div>)}</div>}
            </Card>
          )}
        </div>
      </section>
    </div>
  );
}
