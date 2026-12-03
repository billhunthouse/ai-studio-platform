import { useMemo, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { requirementsApi, traceApi } from "@/api";
import type { PanoramaFeature } from "@/api/trace";
import type { Requirement } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { traceHref } from "@/lib/traceLinks";
import { useApp } from "@/store/app";
import { Card, Empty, Select, Stat, Tag } from "@/components/ui";
import { PanoramaFeatureBar } from "./PanoramaFeatureBar";
import { PanoramaTreeNode } from "./PanoramaTree";

/** 全景追踪矩阵：需求 → 功能点/规则 → 页面 → 接口（契约字段）→ 代码 → 表（字段）→ 用例 */
export function PanoramaPage() {
  const { projectId } = useApp();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const rid = params.get("requirementId") ?? "";
  const [activeFeature, setActiveFeature] = useState("");

  const { data: reqList } = useAsync(() => requirementsApi.list(), [projectId], [] as Requirement[]);
  const effectiveRid = rid || reqList[0]?.id || "";
  const { data: panorama, loading } = useAsync(
    () => (effectiveRid ? traceApi.panorama(effectiveRid).catch(() => null) : Promise.resolve(null)),
    [projectId, effectiveRid], null);

  const highlight = useMemo(() => {
    if (!activeFeature || !panorama) return new Set<string>();
    const f = panorama.features.find((x) => (x.id || x.name) === activeFeature);
    return new Set(f?.matchedApiIds ?? []);
  }, [activeFeature, panorama]);

  const pickFeature = (f: PanoramaFeature | null) => {
    setActiveFeature(f ? (f.id || f.name) : "");
    const first = f?.matchedApiIds[0];
    if (first) {
      // 等下一轮渲染完成后再滚动
      setTimeout(() => document.getElementById(`pano-api-${first}`)?.scrollIntoView({ behavior: "smooth", block: "center" }), 50);
    }
  };

  const openEntity = (type: string, id: string) => navigate(traceHref(type, id, projectId));

  return (
    <div className="space-y-4">
      {/* 需求选择 + 统计 */}
      <div className="flex flex-wrap items-center gap-3 rounded-card border border-line bg-white px-4 py-3">
        <span className="text-[12px] font-medium text-ink-700">需求</span>
        <Select
          opts={reqList.map((r) => r.id)}
          value={effectiveRid}
          onChange={(e) => { setParams({ requirementId: e.target.value }); setActiveFeature(""); }}
          className="w-56"
        />
        {panorama && (
          <>
            <Tag t={panorama.requirement.priority} dot={false} />
            <Tag t={panorama.requirement.status} dot={false} />
            <span className="text-[12px] text-ink-600">{panorama.requirement.title}</span>
            {!panorama.hasPrd && (
              <span className="text-[11px] text-amber-600">该需求尚未还原文档，功能点/规则为空</span>
            )}
            {panorama.pageGap === "infra" && (
              <span className="text-[11px] text-ink-400">接口型模块：无前端页面调用其接口，无页面属正常</span>
            )}
            {panorama.pageGap === "missing" && (
              <span className="text-[11px] text-amber-600">缺页面建链：有前端页面调用其接口，但尚未关联页面</span>
            )}
          </>
        )}
      </div>

      {panorama && (
        <div className="grid grid-cols-2 gap-3 md:grid-cols-6">
          <Stat label="页面" value={panorama.stats.pages} />
          <Stat label="接口" value={panorama.stats.apis} />
          <Stat label="代码" value={panorama.stats.codeArtifacts} />
          <Stat label="数据表" value={panorama.stats.tables} />
          <Stat label="用例" value={panorama.stats.cases} />
          <Stat label="未覆盖接口" value={panorama.stats.uncoveredApis}
            up={panorama.stats.uncoveredApis === 0} />
        </div>
      )}

      {panorama && (
        <PanoramaFeatureBar
          features={panorama.features}
          businessRules={panorama.businessRules}
          active={activeFeature}
          onPick={pickFeature}
        />
      )}

      <Card title="追踪树" extra={<span className="text-[10px] text-ink-400">仅已确认关系 · 点击节点看实体详情</span>}>
        {loading && <div className="py-8 text-center text-[12px] text-ink-400">加载中…</div>}
        {!loading && !panorama && <Empty text="选择需求后展示全景追踪树" />}
        {panorama && panorama.tree.children.length === 0 && !(panorama.tree.cases?.length) && (
          <Empty text="该需求暂无已确认的追溯关系，请先在「字段列表 · 待确认」完成建链" />
        )}
        {panorama && (
          <PanoramaTreeNode node={panorama.tree} depth={0} highlight={highlight} onOpen={openEntity} />
        )}
      </Card>
    </div>
  );
}
