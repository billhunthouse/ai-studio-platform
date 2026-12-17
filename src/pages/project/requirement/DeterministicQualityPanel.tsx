import type { PrdDoc, PrdResponse } from "@/api/prd";
import { prdApi } from "@/api";
import { useAsync } from "@/hooks/useAsync";
import { Card, Icon, Tag } from "@/components/ui";

type Check = {
  key: string;
  label: string;
  present: boolean;
  count: number;
  detail: string;
  section: string;
};

function checksOf(doc: PrdDoc): Check[] {
  const s = doc.sections;
  const list = (value: unknown): unknown[] => (Array.isArray(value) ? value : []);
  const rows: Array<[string, string, unknown, string, string]> = [
    ["overview", "业务背景与目标", s.overview, "overview", "背景、目标、问题与业务价值"],
    ["features", "功能与用户故事", s.features, "features", "功能条目与用户故事"],
    ["businessRules", "业务规则", s.businessRules, "businessRules", "可执行、无歧义的业务约束"],
    ["acceptance", "验收标准", s.acceptance, "acceptance", "Given-When-Then 与断言锚点"],
    ["exceptions", "异常与边界", s.exceptions, "exceptions", "异常场景、回滚与重试"],
    ["apis", "接口契约", s.apis, "apis", "接口、鉴权、入参与响应"],
    ["dataModel", "数据模型", s.dataModel, "dataModel", "表、字段与关系"],
    ["nfr", "非功能需求", s.nfr, "nfr", "性能、安全、兼容性等指标"],
    ["dataDictionary", "字段级数据字典", s.dataDictionary, "dataDictionary", "字段范围、默认值、脱敏与不变式"],
    ["roles", "角色与权限", s.roles, "roles", "角色、入口、操作与数据范围"],
    ["scope", "范围与假设", s.scope, "scope", "In/Out of Scope 与假设"],
    ["glossary", "术语表", s.glossary, "glossary", "术语定义、别名与禁用词"],
    ["stateMachine", "状态机", s.stateMachine, "stateMachine", "状态、事件、非法迁移"],
    ["dependencies", "依赖与假设", s.dependencies, "dependencies", "外部依赖与降级"],
    ["openIssues", "开放问题", s.openIssues, "openIssues", "待确认问题与负责人"],
  ];
  return rows.map(([key, label, value, section, detail]) => {
    const count = list(value).length;
    const present = key === "overview"
      ? Boolean(s.overview?.goal || s.overview?.background || s.overview?.description)
      : count > 0;
    return { key, label, present, count, detail, section };
  });
}

function sourceSummary(doc: PrdDoc) {
  const rows = Object.values(doc.provenance ?? {});
  const kinds: Record<string, number> = {};
  for (const row of rows) kinds[row.sourceKind] = (kinds[row.sourceKind] ?? 0) + 1;
  return { total: rows.length, kinds };
}

/** 确定性质量：只基于已还原 PRD 的结构化事实，不调用 LLM，不补写缺失内容。 */
export function DeterministicQualityPanel({
  requirementId,
  onOpenPrd,
}: {
  requirementId: string;
  onOpenPrd?: (section?: string) => void;
}) {
  const { data: prd, loading } = useAsync<PrdResponse | null>(
    () => prdApi.get(requirementId).then((r) => r ?? null).catch(() => null),
    [requirementId],
    null,
  );

  if (loading) return <Card title="完整性评估"><div className="py-5 text-center text-[11px] text-ink-400">加载 PRD 证据…</div></Card>;
  if (!prd) {
    return (
      <Card title="完整性评估">
        <div className="rounded-lg border border-dashed border-line px-3 py-5 text-center text-[11px] leading-5 text-ink-500">
          该需求尚未由产品文档 AGENT 还原 PRD。没有结构化证据时不生成“完整性结论”，请先在「重新还原」生成后再评估。
        </div>
      </Card>
    );
  }

  const doc = prd.doc;
  const checks = checksOf(doc);
  const present = checks.filter((item) => item.present);
  const missing = checks.filter((item) => !item.present);
  const quality = doc.sections.quality;
  const sources = sourceSummary(doc);
  const acceptance = doc.sections.acceptance ?? [];
  const weakAc = acceptance.filter((item) => (item.anchors?.length ?? 0) < 2).length;
  const rules = doc.sections.businessRules ?? [];
  const issues = doc.sections.openIssues ?? [];
  const evidenceText = JSON.stringify({
    features: doc.sections.features,
    rules,
    apis: doc.sections.apis,
    codeEvidence: doc.sections.codeEvidence,
    overview: doc.sections.overview,
  }).toLowerCase();
  const mockDetected = /模拟支付|沙箱|sandbox|mock/.test(evidenceText);

  return (
    <Card
      title="完整性评估（确定性）"
      extra={<span className="text-[10px] text-ink-400">基于 PRD 结构，不调用模型</span>}
    >
      <div className="grid gap-3 sm:grid-cols-3">
        <div className="rounded-lg bg-ink-50 px-3 py-2.5">
          <div className="text-[11px] text-ink-500">章节完整性</div>
          <div className="mt-1 text-[20px] font-semibold tabular-nums text-ink-900">
            {present.length}<span className="text-[12px] font-normal text-ink-400"> / {checks.length}</span>
          </div>
          <div className="mt-0.5 text-[10px] text-ink-400">已有 {present.length} 项，缺失 {missing.length} 项</div>
        </div>
        <div className="rounded-lg bg-ink-50 px-3 py-2.5">
          <div className="text-[11px] text-ink-500">文档质量分</div>
          <div className="mt-1 text-[20px] font-semibold tabular-nums text-ink-900">
            {quality?.score ?? "—"}
            <span className="text-[12px] font-normal text-ink-400"> 分</span>
          </div>
          <div className="mt-0.5 text-[10px] text-ink-400">
            {quality ? `门禁 ${quality.gatesPassed}/${quality.gatesTotal} 通过` : "尚未生成质量门禁"}
          </div>
        </div>
        <div className="rounded-lg bg-ink-50 px-3 py-2.5">
          <div className="text-[11px] text-ink-500">字段来源覆盖</div>
          <div className="mt-1 text-[20px] font-semibold tabular-nums text-ink-900">{sources.total}</div>
          <div className="mt-0.5 text-[10px] text-ink-400">
            {Object.entries(sources.kinds).map(([k, n]) => `${k} ${n}`).join(" · ") || "旧文档无字段级来源"}
          </div>
        </div>
      </div>

      {mockDetected && (
        <div className="mt-3 rounded-lg border border-amber-200 bg-amber-50/60 px-3 py-2 text-[11px] leading-5 text-amber-800">
          <b>实现状态提示：</b>检测到“模拟支付/沙箱/mock”实现证据。
          可标注为<b>「沙箱模拟支付（仅演示，无真实资金流）」</b>；真实支付渠道、退款、对账、结算等能力未开发，需在完整性评分中扣减，不能把演示实现当成生产能力。
        </div>
      )}

      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <div>
          <div className="mb-2 flex items-center justify-between text-[11px]">
            <span className="font-semibold text-ink-700">已有内容（可跳到 PRD 查看）</span>
            <span className="text-ink-400">{present.length} 项</span>
          </div>
          <div className="space-y-1">
            {present.map((item) => (
              <button key={item.key} type="button" onClick={() => onOpenPrd?.(item.section)}
                className="flex w-full items-center gap-2 rounded px-2 py-1.5 text-left text-[11px] hover:bg-brand-50/60">
                <Icon name="check" size={12} className="shrink-0 text-emerald-600" />
                <span className="min-w-0 flex-1 truncate text-ink-700">{item.label}</span>
                <span className="shrink-0 text-[10px] text-ink-400">
                  {item.key === "overview" ? "已还原" : `${item.count} 条`}
                </span>
                <span className="shrink-0 text-brand-500">查看</span>
              </button>
            ))}
          </div>
        </div>

        <div>
          <div className="mb-2 flex items-center justify-between text-[11px]">
            <span className="font-semibold text-ink-700">缺失/待补充（不自动编造）</span>
            <span className="text-ink-400">{missing.length} 项</span>
          </div>
          {missing.length === 0 ? (
            <div className="rounded-lg border border-emerald-200 bg-emerald-50/50 px-3 py-2 text-[11px] text-emerald-700">
              结构化章节已齐全；仍建议人工核对内容质量与实现状态。
            </div>
          ) : (
            <div className="space-y-1">
              {missing.map((item) => (
                <div key={item.key} className="flex items-start gap-2 rounded px-2 py-1.5 text-[11px]">
                  <Icon name="close" size={12} className="mt-0.5 shrink-0 text-rose-500" />
                  <span className="min-w-0 flex-1">
                    <span className="block text-ink-700">{item.label}</span>
                    <span className="block text-[10px] text-ink-400">{item.detail}</span>
                  </span>
                  <Tag t="待补充" c="amber" dot={false} />
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      <div className="mt-4 grid gap-4 border-t border-ink-100 pt-3 lg:grid-cols-2">
        <div>
          <div className="mb-1.5 flex items-center justify-between text-[11px]">
            <span className="font-semibold text-ink-700">验收标准</span>
            <span className="text-ink-400">{acceptance.length} 条 · 弱锚点 {weakAc} 条</span>
          </div>
          {acceptance.length === 0 ? <div className="text-[11px] text-ink-400">尚无验收标准</div> : (
            <div className="max-h-40 space-y-1 overflow-auto">
              {acceptance.slice(0, 6).map((ac) => (
                <button key={ac.id} type="button" onClick={() => onOpenPrd?.("acceptance")}
                  className="flex w-full items-start gap-2 rounded px-2 py-1 text-left text-[10px] leading-4 hover:bg-brand-50/60">
                  <span className={`mt-1 h-1.5 w-1.5 shrink-0 rounded-full ${(ac.anchors?.length ?? 0) >= 2 ? "bg-emerald-500" : "bg-amber-400"}`} />
                  <span className="min-w-0 flex-1 text-ink-600">{ac.text}</span>
                  <span className="shrink-0 text-ink-400">{ac.anchors?.length ?? 0} 锚点</span>
                </button>
              ))}
            </div>
          )}
        </div>
        <div>
          <div className="mb-1.5 flex items-center justify-between text-[11px]">
            <span className="font-semibold text-ink-700">业务规则</span>
            <span className="text-ink-400">{rules.length} 条</span>
          </div>
          {rules.length === 0 ? <div className="text-[11px] text-ink-400">尚无业务规则，需补全后评审</div> : (
            <div className="max-h-40 space-y-1 overflow-auto">
              {rules.slice(0, 6).map((rule, index) => (
                <div key={index} className="rounded bg-ink-50/70 px-2 py-1 text-[10px] leading-4 text-ink-600">
                  {rule.text}
                </div>
              ))}
            </div>
          )}
          {issues.length > 0 && (
            <div className="mt-2 rounded-lg border border-amber-200 bg-amber-50/50 px-2.5 py-2">
              <div className="text-[10px] font-semibold text-amber-800">开放问题（{issues.length}）</div>
              {issues.slice(0, 3).map((issue, index) => (
                <div key={index} className="mt-0.5 text-[10px] leading-4 text-amber-800">
                  · {issue.issue}{issue.owner ? `（${issue.owner}）` : ""}
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {quality?.attributes?.some((item) => !item.pass) && (
        <div className="mt-3 border-t border-ink-100 pt-3">
          <div className="mb-1 text-[11px] font-semibold text-ink-700">未通过的质量属性</div>
          <div className="space-y-1">
            {quality.attributes.filter((item) => !item.pass).map((item) => (
              <div key={item.name} className="text-[10px] leading-4 text-rose-600">· {item.name}：{item.note || "未通过"}</div>
            ))}
          </div>
        </div>
      )}
    </Card>
  );
}
