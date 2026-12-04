import { Link } from "react-router-dom";
import type { RadarReport } from "@/api/types";
import { useApp } from "@/store/app";
import { Table, Tag } from "@/components/ui";

const STATUS_LABEL: Record<string, string> = { A: "新增", M: "修改", D: "删除" };
const STATUS_TONE: Record<string, "green" | "amber" | "red"> = { A: "green", M: "amber", D: "red" };

/** 雷达报告 · 受影响功能点：需求（含 PRD 功能点）与页面两层分组 */
export function RadarFeatureSection({ radar }: { radar: RadarReport }) {
  const { requirements, pages } = radar.affectedFeatures;
  if (requirements.length === 0 && pages.length === 0) {
    return (
      <div className="mb-4 rounded-lg bg-ink-50 px-3 py-2 text-[11px] text-ink-500">
        受影响接口未回溯到已确认的需求/页面关系——先在「字段列表 · 待确认」完成建链，功能点归因才可用。
      </div>
    );
  }
  return (
    <div className="mb-4">
      <div className="mb-1.5 text-xs font-medium">
        受影响功能点（需求 {requirements.length} · 页面 {pages.length}）
      </div>
      <Table
        cols={["层级", "名称", "负责人", "命中接口数", "涉及功能点"]}
        rows={[
          ...requirements.map((r) => [
            <Tag key="t" t="需求" c="blue" dot={false} />,
            `${r.id} ${r.title}`,
            r.owner || "—",
            r.apiIds.length,
            r.features.length
              ? r.features.map((f) => `${f.id} ${f.name}`).join("、")
              : <span className="text-ink-400">未在 PRD 功能点中标注</span>,
          ]),
          ...pages.map((p) => [
            <Tag key="t" t="页面" c="amber" dot={false} />,
            p.name,
            p.owner || "—",
            p.apiIds.length,
            "—",
          ]),
        ]}
      />
    </div>
  );
}

/** 雷达报告 · 技术变更清单：按 接口契约/DDL/代码/配置/前端/未匹配 分组 */
export function RadarChangeGroupSection({ radar }: { radar: RadarReport }) {
  if (radar.changeGroups.length === 0) return null;
  return (
    <div className="mb-4">
      <div className="mb-1.5 text-xs font-medium">技术变更清单（{radar.changeGroups.length} 组）</div>
      <div className="grid gap-3 md:grid-cols-2">
        {radar.changeGroups.map((g) => (
          <div key={g.kind} className="rounded-lg border border-line p-3">
            <div className="mb-1.5 flex items-center gap-2">
              <span className="text-[12px] font-medium text-ink-800">{g.label}</span>
              <span className="text-[10px] text-ink-400">{g.files.length} 个文件</span>
            </div>
            <div className="max-h-32 space-y-1 overflow-auto">
              {g.files.map((f) => (
                <div key={f.path} className="flex items-center gap-2 text-[11px]">
                  <Tag t={STATUS_LABEL[f.status] ?? f.status} c={STATUS_TONE[f.status] ?? "gray"} dot={false} />
                  <span className="min-w-0 flex-1 truncate font-mono text-[10px] text-ink-600" title={f.path}>
                    {f.path}
                  </span>
                  {!f.matched && <span className="shrink-0 text-[10px] text-ink-400">未登记</span>}
                </div>
              ))}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

/** 雷达报告 · 回归建议：P0/SMOKE/FULL 分层 + 补用例缺口 + 回归计划入口 */
export function RadarRegressionSection({ radar }: { radar: RadarReport }) {
  const { projectId } = useApp();
  const { tiers, gaps, planHint } = radar.regression;
  return (
    <div className="mb-4">
      <div className="mb-1.5 flex items-center justify-between">
        <span className="text-xs font-medium">回归测试建议</span>
        <Link to={`/project/${projectId}/requirements-regression`}
          className="text-[11px] font-medium text-brand-600 hover:text-brand-700">
          前往回归计划 →
        </Link>
      </div>
      <div className="grid gap-3 md:grid-cols-3">
        {tiers.map((t) => (
          <div key={t.tier} className="rounded-lg border border-line p-3">
            <div className="mb-1.5 flex items-center justify-between">
              <span className="text-[12px] font-medium text-ink-800">{t.tier}</span>
              <span className="text-[10px] text-ink-400">{t.cases.length} 条</span>
            </div>
            {t.cases.length === 0 ? (
              <div className="text-[10px] text-ink-400">本层无用例</div>
            ) : (
              <div className="max-h-28 space-y-1 overflow-auto">
                {t.cases.map((c) => (
                  <div key={c.caseId} className="text-[11px]" title={c.reason}>
                    <span className="font-mono text-[10px] text-ink-400">{c.caseId}</span>{" "}
                    <span className="text-ink-700">{c.title}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        ))}
      </div>
      {gaps.length > 0 && (
        <div className="mt-3 rounded-lg border border-amber-200 bg-amber-50/50 p-3">
          <div className="mb-1.5 text-xs font-medium text-amber-700">
            覆盖缺口（{gaps.length}）——建议先补用例再回归
          </div>
          {gaps.map((g) => (
            <div key={g.apiId} className="py-0.5 text-[11px] text-amber-800">
              <span className="font-mono">{g.api}</span> {g.summary} · {g.suggestion}
            </div>
          ))}
        </div>
      )}
      <div className="mt-2 text-[10px] text-ink-400">{planHint}</div>
    </div>
  );
}

/** 雷达报告 · 近期需求变更：轻量留痕（只读上下文，不自动触发分析） */
export function RadarRequirementChangesSection({ radar }: { radar: RadarReport }) {
  const changes = radar.requirementChanges ?? [];
  if (changes.length === 0) return null;
  const FIELD_LABEL: Record<string, string> = {
    title: "标题", priority: "优先级", status: "状态", owner_name: "负责人", description: "描述",
  };
  return (
    <div className="mb-4">
      <div className="mb-1.5 text-xs font-medium">
        近期需求变更（{changes.length}）
        <span className="ml-2 text-[10px] font-normal text-ink-400">轻量留痕，供影响评估参考</span>
      </div>
      <Table
        cols={["时间", "需求", "变更内容", "操作人"]}
        rows={changes.map((c) => [
          <span key="t" className="text-[11px] text-ink-400">{c.at}</span>,
          <span key="r" className="font-mono text-[11px]">{c.requirementId}</span>,
          <span key="f" className="text-[11px] text-ink-600">
            {Object.entries(c.fields).map(([f, d]) =>
              `${FIELD_LABEL[f] ?? f}：${d.before || "（空）"} → ${d.after || "（空）"}`).join("；")}
          </span>,
          c.by || "—",
        ])}
      />
    </div>
  );
}

/** 雷达报告 · 通知清单：需求负责人 / 页面业务方 / 跨系统调用方（报告内容，不自动发送） */
export function RadarNotifySection({ radar }: { radar: RadarReport }) {
  if (radar.notifications.length === 0) return null;
  return (
    <div className="mb-4">
      <div className="mb-1.5 text-xs font-medium">
        上下游通知清单（{radar.notifications.length}）
        <span className="ml-2 text-[10px] font-normal text-ink-400">报告建议，不自动发送</span>
      </div>
      <Table
        cols={["通知对象", "角色", "事项", "理由"]}
        rows={radar.notifications.map((n) => [n.target, n.role, n.matter, n.reason])}
      />
    </div>
  );
}
