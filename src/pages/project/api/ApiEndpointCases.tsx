import { useEffect, useRef } from "react";
import type { ApiEndpoint, TestCase } from "@/api/types";
import { Btn, Tag } from "@/components/ui";
import { splitEndpoint } from "./endpoint";

const TYPE_TONE: Record<string, "green" | "red" | "amber" | "blue" | "gray"> = {
  正向: "green", 反向: "red", 边界: "amber", 安全: "blue",
};
const STATUS_TONE: Record<string, "green" | "amber" | "red" | "gray" | "blue"> = {
  通过: "green", 草稿: "gray", 待评审: "amber", 失败: "red", 驳回: "red",
};

/** 接口级用例列表：AITS 式“左侧接口、右侧该接口全部用例”。 */
export function ApiEndpointCases({ endpoint, cases, api, checked, onToggleCheck, onSetChecked, onEdit, onCreate, onDelete, onRefresh, onGenerate, onDetail, onCoverage, onRun, onHistory, runningId, generating,
  selectable = true, highlightIds }: {
  endpoint: string;
  cases: TestCase[];
  api?: ApiEndpoint;
  checked: Set<string>;
  onToggleCheck: (id: string) => void;
  onSetChecked?: (ids: Set<string>) => void;
  onEdit: (item: TestCase) => void;
  onCreate: () => void;
  onDelete: (item: TestCase) => void;
  onRefresh: () => void;
  onGenerate: () => void;
  onDetail: () => void;
  onCoverage?: () => void;
  onRun: (item: TestCase) => void;
  onHistory: (item: TestCase) => void;
  runningId: string;
  generating: boolean;
  selectable?: boolean;
  highlightIds?: Set<string>;
}) {
  const { method, path } = splitEndpoint(endpoint);
  const unlinked = !method;
  const selectAllRef = useRef<HTMLInputElement | null>(null);
  const allSelected = selectable && cases.length > 0 && cases.every((item) => checked.has(item.id));
  const selectedCount = selectable ? cases.filter((item) => checked.has(item.id)).length : 0;
  const partiallySelected = selectedCount > 0 && !allSelected;

  useEffect(() => {
    if (selectAllRef.current) selectAllRef.current.indeterminate = partiallySelected;
  }, [partiallySelected]);

  const toggleAll = () => {
    if (!onSetChecked) return;
    onSetChecked(allSelected ? new Set() : new Set(cases.map((item) => item.id)));
  };

  return (
    <div className="flex min-w-0 flex-1 flex-col pl-4">
      <div className="flex flex-wrap items-start gap-2">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            {method ? <Tag t={method} c={method === "GET" ? "blue" : method === "DELETE" ? "red" : "green"} dot={false} /> : null}
            <code className="font-mono text-[13px] font-semibold text-ink-900">{path || endpoint}</code>
            <span className="text-[13px] font-medium text-ink-800">{api?.summary || cases[0]?.module || ""}</span>
          </div>
          <div className="mt-1 flex flex-wrap items-center gap-3 text-[10px] text-ink-400">
            <span>服务 {api?.service || api?.module || cases[0]?.module || "—"}</span>
            <span>用例 {cases.length} 条</span>
            {api?.contractSource && <span>契约 {api.contractSource}</span>}
            {api?.stale && <Tag t="可能已删除" c="amber" dot={false} />}
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <Btn v="secondary" size="sm" disabled={unlinked} onClick={onDetail}>接口概览</Btn>
          {onCoverage && <Btn v="secondary" size="sm" disabled={unlinked} onClick={onCoverage}>代码覆盖率</Btn>}
          <Btn v="secondary" size="sm" loading={generating} disabled={unlinked} onClick={onGenerate}>AI 生成测试用例</Btn>
          <Btn size="sm" disabled={unlinked} onClick={onCreate}>+ 新增用例</Btn>
        </div>
      </div>

      <div className="mt-4 flex items-center justify-between">
        <div className="flex items-center gap-2">
          {selectable && cases.length > 0 && (
            <label className="flex cursor-pointer select-none items-center gap-1.5 text-[11px] text-ink-600">
              <input ref={selectAllRef} type="checkbox" aria-label="全选当前接口用例"
                checked={allSelected} onChange={toggleAll} />
              {allSelected ? "取消全选" : "全选"}
            </label>
          )}
          <div className="text-[12px] font-medium text-ink-800">测试用例（{cases.length}）</div>
          {selectable && selectedCount > 0 && (
            <span className="text-[10px] text-ink-400">已选 {selectedCount}/{cases.length}</span>
          )}
        </div>
        <Btn v="ghost" size="sm" onClick={onRefresh}>刷新</Btn>
      </div>

      <div className="mt-2 flex-1 space-y-2 overflow-y-auto pr-1">
        {cases.length === 0 && (
          <div className="rounded-xl border border-dashed border-ink-300 bg-ink-50/40 py-14 text-center">
            <div className="text-[12px] font-medium text-ink-700">该接口还没有测试用例</div>
            <div className="mt-1 text-[11px] text-ink-400">点击右上角「AI 生成测试用例」，或手动新增一条</div>
          </div>
        )}
        {cases.map((item) => (
          <div key={item.id}
            className={`group flex items-start gap-2 rounded-xl border bg-white px-3 py-3 shadow-card transition-colors hover:border-brand-200 ${highlightIds?.has(item.id) ? "border-brand-300 ring-2 ring-brand-200" : "border-line"}`}>
            {selectable && (
              <input type="checkbox" className="mt-1" aria-label={`选择 ${item.title}`}
                checked={checked.has(item.id)} onChange={() => onToggleCheck(item.id)} />
            )}
            <button className="min-w-0 flex-1 text-left" onClick={() => onEdit(item)}>
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-[12px] font-medium text-ink-800">{item.title}</span>
                {item.protocol && item.protocol !== "http" && (
                  <Tag t={item.protocol === "websocket" ? "WS" : item.protocol === "grpc" ? "gRPC"
                    : item.protocol === "thrift" ? "Thrift" : item.protocol === "dubbo" ? "Dubbo"
                      : item.protocol.toUpperCase()} c="blue" dot={false} />
                )}
                <Tag t={item.type} c={TYPE_TONE[item.type] ?? "gray"} dot={false} />
                <span className="text-[10px] text-ink-400">优先级 {item.priority}</span>
                <Tag t={item.status} c={STATUS_TONE[item.status] ?? "gray"} dot={false} />
                {!(item.assertions?.length) && <Tag t="未配置断言" c="amber" dot={false} />}
                {(() => {
                  const count = (item.dbCheck ? 1 : 0)
                    + (item.middlewareChecks ?? []).filter((check) => check.enabled).length;
                  return count > 0 ? <Tag t={`中间件校验 ${count}`} c="blue" dot={false} /> : null;
                })()}
              </div>
              {item.expected && <div className="mt-1 line-clamp-2 text-[11px] text-ink-500">{item.expected}</div>}
              <div className="mt-1.5 flex flex-wrap items-center gap-2 text-[10px] text-ink-400">
                <span className="font-mono">{item.id}</span>
                {item.origin && <span>来源 {item.origin === "api_spec" ? "接口文档" : item.origin === "endpoint_contract" ? "接口契约" : item.origin}</span>}
                <span>{item.updatedAt || ""}</span>
              </div>
            </button>
            <div className="flex shrink-0 items-center gap-1 opacity-70 group-hover:opacity-100">
              <Btn v="ghost" size="sm" loading={runningId === item.id} onClick={() => onRun(item)}>运行</Btn>
              <Btn v="ghost" size="sm" onClick={() => onHistory(item)}>记录</Btn>
              <Btn v="ghost" size="sm" onClick={() => onEdit(item)}>编辑</Btn>
              <Btn v="danger" size="sm" onClick={() => onDelete(item)}>删除</Btn>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
