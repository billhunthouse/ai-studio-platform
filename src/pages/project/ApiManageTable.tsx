import type { ApiEndpoint } from "@/api/types";
import { Btn, Table, Tag } from "@/components/ui";
import { SourceBadges } from "./api/SourceBadges";

interface Obligation {
  gap: number;
  covered: number;
  obligations: Array<{ status: string; label: string; reason: string }>;
}

/** 接口管理右侧接口表：接口、来源、用例数、必测项覆盖、状态与操作。 */
export function ApiManageTable({ list, loading, caseCount, obligationByApi, genBusy,
  onGap, onGen, onDebug, onRemove, onImport, onRequirements, onSource }: {
  list: ApiEndpoint[];
  loading: boolean;
  caseCount: Map<string, number>;
  obligationByApi: Map<string, Obligation>;
  genBusy: string;
  onGap: (item: ApiEndpoint) => void;
  onGen: (item: ApiEndpoint) => void;
  onDebug: (item: ApiEndpoint) => void;
  onRemove: (id: string) => void;
  onImport: () => void;
  onRequirements: () => void;
  onSource: (item: ApiEndpoint) => void;
}) {
  return (
    <Table
      cols={["接口名称", "来源", "用例", "必测项覆盖", "状态", "创建人"]}
      rows={list.map((item) => {
        const obligation = obligationByApi.get(`${item.method} ${item.path}`);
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
              {obligation.gap > 0 && <span className="text-[10px] text-amber-600">缺 {obligation.gap}</span>}
            </span>
          ) : <span key="ob" className="text-[10px] text-ink-300">—</span>,
          item.status,
          item.creator,
        ];
      })}
      loading={loading}
      empty="还没有接口定义"
      emptyGuide={{
        title: "还没有接口定义",
        description: "这里是接口目录，接口用例与调试都基于接口定义。第一步：导入 OpenAPI 文档，或到「需求管理 → 需求详情 → 接口设计」一键导入。",
        actionText: "导入 OpenAPI",
        onAction: onImport,
        linkText: "去需求管理导入",
        onLink: onRequirements,
      }}
      actionsAlign="center"
      actions={(index) => {
        const item = list[index];
        const obligation = obligationByApi.get(`${item.method} ${item.path}`);
        return (
          <>
            {obligation?.gap ? (
              <Btn v="secondary" size="sm" loading={genBusy === item.id}
                title="按未覆盖的必测项定向生成用例（试点：金额精度）"
                onClick={() => onGap(item)}>补缺口</Btn>
            ) : null}
            <Btn v="secondary" size="sm" loading={genBusy === item.id}
              title="按接口契约生成校验点用例（草稿待评审）并立即自检执行"
              onClick={() => onGen(item)}>生成用例</Btn>
            <Btn v="secondary" size="sm" onClick={() => onDebug(item)}>调试</Btn>
            <Btn v="danger" size="sm" onClick={() => onRemove(item.id)}>删除</Btn>
          </>
        );
      }}
    />
  );
}
