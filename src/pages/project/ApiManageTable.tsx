import type { ApiEndpoint, CoverageEndpointSummary } from "@/api/types";
import { Btn, Table, Tag } from "@/components/ui";
import { SourceBadges } from "./api/SourceBadges";

/** 已实现定向模板的义务类型；其余缺口只能通过「生成用例」全量生成。 */
export const SUPPORTED_GAP_TYPES = new Set(["money_precision", "page_boundary", "no_side_effect"]);

interface Obligation {
  gap: number;
  covered: number;
  obligations: Array<{ status: string; label: string; reason: string; type?: string }>;
}

/** 接口管理右侧接口表：接口、来源、用例数、必测项覆盖、状态与操作。 */
export function ApiManageTable({ list, loading, caseCount, obligationByApi, genBusy,
  onGap, onGen, onDebug, onRemove, onSources, onSource, onWorkspace, coverageByApi }: {
  list: ApiEndpoint[];
  loading: boolean;
  caseCount: Map<string, number>;
  obligationByApi: Map<string, Obligation>;
  genBusy: string;
  onGap: (item: ApiEndpoint) => void;
  onGen: (item: ApiEndpoint) => void;
  onDebug: (item: ApiEndpoint) => void;
  onRemove: (id: string) => void;
  onSources: () => void;
  onSource: (item: ApiEndpoint) => void;
  onWorkspace: (item: ApiEndpoint, tab?: "overview" | "coverage") => void;
  coverageByApi: Map<string, CoverageEndpointSummary>;
}) {
  return (
    <Table
      cols={["接口名称", "来源", "用例", "必测项覆盖", "覆盖率", "状态", "创建人"]}
      rows={list.map((item) => {
        const obligation = obligationByApi.get(`${item.method} ${item.path}`);
        const gapHint = (obligation?.obligations ?? [])
          .filter((row) => row.status === "gap")
          .map((row) => `${row.label}${row.reason ? `：${row.reason}` : ""}`)
          .join("\n");
        const coverage = coverageByApi.get(item.id);
        return [
          <span key="api" className="flex min-w-0 flex-col gap-0.5">
            <span className="flex min-w-0 items-center gap-2">
              <Tag t={item.method} />
              <code className="truncate text-ink-700" title={item.path}>{item.path}</code>
            </span>
            {item.summary && <span className="truncate pl-1 text-[11px] font-normal text-ink-400" title={item.summary}>{item.summary}</span>}
          </span>,
          <SourceBadges key="src" sources={item.sources} stale={item.stale} onOpen={() => onSource(item)} />,
          <span key="c" className="tabular-nums text-[11px] text-ink-500">{caseCount.get(`${item.method} ${item.path}`) ?? 0} 条</span>,
          obligation ? (
            <span key="ob" className="flex items-center gap-1"
              title={obligation.obligations.filter((row) => row.status === "gap")
                .map((row) => `未覆盖：${row.label}（${row.reason}）`).join("\n") || "必测项全部覆盖"}>
              <Tag t={`${obligation.covered}/${obligation.obligations.length}`}
                c={obligation.gap === 0 ? "green" : "amber"} dot={false} />
              {obligation.gap > 0 && (
                <span className="cursor-help text-[10px] text-amber-600" title={gapHint} aria-label={gapHint}>
                  缺 {obligation.gap}
                </span>
              )}
            </span>
          ) : <span key="ob" className="text-[10px] text-ink-300">—</span>,
          <button key="cov" type="button" onClick={() => onWorkspace(item, "coverage")}
            className="flex items-center gap-1 text-left text-[10px] text-ink-500 hover:text-brand-700"
            title={coverage?.missingReason || "点击查看接口覆盖率工作台"}>
            {coverage ? (
              <>
                <Tag t={coverage.status} c={coverage.status === "已覆盖" ? "green" : coverage.status === "部分覆盖" ? "amber" : coverage.status === "未覆盖" ? "red" : "gray"} dot={false} />
                {coverage.chainTotal > 0 && <span>{coverage.chainCovered}/{coverage.chainTotal}</span>}
              </>
            ) : <Tag t="未采集" c="gray" dot={false} />}
          </button>,
          item.status,
          item.creator,
        ];
      })}
      loading={loading}
      empty="还没有接口定义"
      emptyGuide={{
        title: "还没有接口定义",
        description: "这里是接口目录，接口用例与调试都基于接口定义。如需导入接口，请到「接口来源」导入 OpenAPI / 上传 Swagger、同步扫描接口，或从需求接口设计导入。",
        linkText: "去接口来源导入",
        onLink: onSources,
      }}
      actionsAlign="center"
      actions={(index) => {
        const item = list[index];
        const obligation = obligationByApi.get(`${item.method} ${item.path}`);
        return (
          <>
            <Btn v="ghost" size="sm" onClick={() => onWorkspace(item)}>工作台</Btn>
            {obligation?.obligations.some((row) => row.status === "gap" && Boolean(row.type && SUPPORTED_GAP_TYPES.has(row.type))) ? (
              <Btn v="secondary" size="sm" loading={genBusy === item.id}
                title="按未覆盖的必测项定向生成用例（支持金额精度、分页边界、负向无副作用）"
                onClick={() => onGap(item)}>补缺口</Btn>
            ) : null}
            <Btn v="secondary" size="sm" loading={genBusy === item.id}
              title="按接口契约生成全部校验点用例（含读取一致性等暂未支持定向补缺口的义务）"
              onClick={() => onGen(item)}>生成用例</Btn>
            <Btn v="secondary" size="sm" onClick={() => onDebug(item)}>调试</Btn>
            <Btn v="danger" size="sm" onClick={() => onRemove(item.id)}>删除</Btn>
          </>
        );
      }}
    />
  );
}
