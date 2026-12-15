import { useMemo, useState } from "react";
import { useLocation, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { traceWorkspaceApi, type PanoramaFeature } from "@/api/trace";
import { useAsync } from "@/hooks/useAsync";
import { traceHref } from "@/lib/traceLinks";
import { Btn, Card, Empty, Select, Stat, Tag } from "@/components/ui";
import { PanoramaFeatureBar } from "./PanoramaFeatureBar";
import { PanoramaTreeNode } from "./PanoramaTree";

/** 全景追踪矩阵：需求 → 功能点/规则 → 页面 → 接口（契约字段）→ 代码 → 表（字段）→ 用例 */
export function PanoramaPage() {
  const { pid = "" } = useParams<{ pid: string }>();
  return <PanoramaWorkspace key={pid} pid={pid} />;
}

function PanoramaWorkspace({ pid }: { pid: string }) {
  const navigate = useNavigate(), location = useLocation();
  const [params, setParams] = useSearchParams();
  const [revision, setRevision] = useState(0);
  const api = useMemo(() => traceWorkspaceApi(pid), [pid]);
  const rid = params.get("requirementId") ?? "";
  const activeFeature = params.get("feature") ?? "";
  const requirements = useAsync(() => api.requirements(), [api, revision], []);
  const effectiveRid = rid || requirements.data[0]?.id || "";
  const result = useAsync(() => effectiveRid ? api.panorama(effectiveRid) : Promise.resolve(null), [api, effectiveRid, revision], null);
  const loading = requirements.loading || result.loading;
  const error = requirements.error || result.error;
  const panorama = !loading && !error && result.data?.requirement.id === effectiveRid ? result.data : null;
  const feature = panorama?.features.find(item => (item.id || item.name) === activeFeature);
  const highlight = useMemo(() => new Set(feature?.matchedApiIds ?? []), [feature]);
  const returnParams = new URLSearchParams(params);
  if (effectiveRid) returnParams.set("requirementId", effectiveRid);
  const returnTo = `${location.pathname}?${returnParams}`;
  const detailState = { requirementReturnTo: returnTo };
  const pickFeature = (item: PanoramaFeature | null) => setParams(current => {
    const next = new URLSearchParams(current);
    next.set("requirementId", effectiveRid);
    if (item) next.set("feature", item.id || item.name); else next.delete("feature");
    return next;
  }, { replace: true });
  const openEntity = (type: string, id: string) => navigate(traceHref(type, id, pid), { state: { traceReturnTo: returnTo } });

  return <div className="space-y-4">
    <header className="flex flex-wrap items-start justify-between gap-3">
      <div><h2 className="text-xl font-semibold">全景追踪矩阵</h2><p className="mt-1 text-xs text-ink-500">从需求查看功能点与规则，沿已确认关系展开页面、接口、代码、数据表及关联用例。</p></div>
      <div className="flex gap-2">
        <Btn v="secondary" size="sm" disabled={loading} onClick={() => setRevision(value => value + 1)}>刷新全景</Btn>
        {effectiveRid && <Btn v="secondary" size="sm" onClick={() => navigate(`/project/${pid}/requirements/${encodeURIComponent(effectiveRid)}`, { state: detailState })}>需求详情 / 人工评审</Btn>}
      </div>
    </header>
    <div className="flex flex-wrap items-center gap-3 rounded-card border border-line bg-white px-4 py-3">
      <span className="text-[12px] font-medium text-ink-700">需求</span>
      <Select aria-label="全景需求" opts={requirements.data.map(item => ({ value: item.id, label: `${item.id} · ${item.title}` }))}
        value={effectiveRid} disabled={requirements.loading} className="w-full sm:max-w-lg"
        onChange={event => setParams({ requirementId: event.target.value }, { replace: true })} />
      {panorama && <><Tag t={panorama.requirement.priority} dot={false} /><Tag t={panorama.requirement.status} dot={false} /></>}
    </div>
    {error && <Card><p role="alert" className="text-sm text-red-600">全景追踪加载失败：{error}</p><Btn v="secondary" size="sm" className="mt-3" onClick={() => setRevision(value => value + 1)}>重新加载全景</Btn></Card>}
    {loading && <Card><div className="py-8 text-center text-xs text-ink-400">正在加载全景追踪…</div></Card>}
    {!loading && !error && !effectiveRid && <Card><Empty text="当前项目还没有需求" action={<Btn onClick={() => navigate(`/project/${pid}/requirements`)}>新建或挖掘需求</Btn>} /></Card>}
    {panorama && <>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-6">
        <Stat label="页面" value={panorama.stats.pages} /><Stat label="接口" value={panorama.stats.apis} />
        <Stat label="代码" value={panorama.stats.codeArtifacts} /><Stat label="数据表" value={panorama.stats.tables} />
        <Stat label="关联用例" value={panorama.stats.cases} /><Stat label="无关联用例的接口" value={panorama.stats.uncoveredApis} />
      </div>
      <p className="text-xs text-ink-500">关联数量表示追踪覆盖；用例执行结果以测试报告为准。</p>
      {!panorama.hasPrd && <Card><p className="text-xs text-amber-700">该需求尚未生成产品文档，功能点和业务规则暂为空；已确认的实现链路仍可查看。</p></Card>}
      {panorama.pageGap === "infra" && panorama.stats.apis > 0 && <p className="text-xs text-ink-500">当前已确认链路中未发现页面调用这些接口。</p>}
      {panorama.pageGap === "missing" && <p className="text-xs text-amber-700">已有页面调用这些接口，但需求尚未关联页面，可在需求追踪中补齐关联。</p>}
      <PanoramaFeatureBar features={panorama.features} businessRules={panorama.businessRules} active={activeFeature} onPick={pickFeature} />
      {feature && <Card title={feature.name}>
        {feature.rules.length > 0 && <ul className="list-disc space-y-1 pl-4 text-xs">{feature.rules.map((rule, index) => <li key={index}>{rule}</li>)}</ul>}
        <div className="mt-2 flex flex-wrap gap-2">
          {feature.matchedApiIds.map((id, index) => <Btn key={id} v="secondary" size="sm" onClick={() => openEntity("api", id)}>查看关联接口 {index + 1}</Btn>)}
          {!feature.matchedApiIds.length && <p className="text-xs text-amber-700">该功能点尚未匹配已登记接口。</p>}
        </div>
        <p className="mt-2 text-xs text-ink-500">树中可达的关联接口已展开并高亮；文档中的接口匹配不代表追踪关系已确认。</p>
      </Card>}
      <Card title="追踪树" extra={<span className="text-[10px] text-ink-400">仅已确认关系 · 点击节点看实体详情</span>}>
        {!panorama.tree.children.length && !panorama.tree.cases?.length && <Empty text="该需求暂无已确认的追踪关系"
          action={<Btn v="secondary" onClick={() => navigate(`/project/${pid}/trace?tab=pending`)}>复核或补充关联</Btn>} />}
        <PanoramaTreeNode key={`${effectiveRid}:${activeFeature}`} node={panorama.tree} depth={0} highlight={highlight} onOpen={openEntity} />
      </Card>
    </>}
  </div>;
}
