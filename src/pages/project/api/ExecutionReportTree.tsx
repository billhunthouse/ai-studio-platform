import { useEffect, useMemo, useState } from "react";
import type { ApiReport, ApiReportDetail } from "@/api/types";
import { Btn, Input, Tag } from "@/components/ui";
import { cx } from "@/lib/cx";
import { JsonViewerModal } from "./JsonViewerModal";
import { CaseAttachments, Chevron, StatusMark } from "./ExecutionTreeParts";

type Kind = "pass" | "fail" | "skip";
type Filter = "all" | Kind;
interface Checkpoint {
  id: string; status: Kind; layer: string; title: string;
  expected?: string; actual?: string; note?: string;
}
interface CaseNode {
  key: string; detail: ApiReportDetail; title: string; status: Kind;
  checkpoints: Checkpoint[]; failureIndex: number;
}
interface GroupNode {
  key: string; method: string; path: string; summary: string;
  cases: CaseNode[]; counts: Record<Kind, number>;
}

const METHOD_TONE = { GET: "blue", POST: "green", PUT: "amber", DELETE: "red", SCENE: "gray" } as const;
const STATUS_TONE: Record<Kind, "green" | "red" | "gray"> = { pass: "green", fail: "red", skip: "gray" };

function statusOf(verdict?: string): Kind {
  if (verdict === "通过" || verdict === "已执行") return "pass";
  if (verdict === "跳过" || verdict === "不支持") return "skip";
  return "fail";
}

function layerOf(type: string): string {
  if (["状态码", "响应头包含", "响应时间", "gRPC状态", "Thrift状态", "Dubbo状态"].includes(type)) return "协议层";
  if (type.includes("落库") || type === "落库回查") return "落库";
  if (type.includes("数据库") || type.includes("一致") || type === "数量一致性") return "数据库";
  if (type === "消息数量") return "消息";
  return "断言";
}

function checkpointsOf(detail: ApiReportDetail): Checkpoint[] {
  if (detail.stepResults?.length) {
    return detail.stepResults.map((step, index) => ({
      id: `${step.stepId || index}`,
      status: statusOf(step.verdict),
      layer: `步骤 ${index + 1}`,
      title: step.name || step.endpoint || step.caseId,
      note: [step.endpoint, step.http != null ? `HTTP ${step.http}` : "", step.detail].filter(Boolean).join(" · "),
    }));
  }
  const items: Checkpoint[] = (detail.assertions ?? []).map((item, index) => ({
    id: `a-${index}`, status: item.pass ? "pass" : "fail", layer: layerOf(item.type),
    title: [item.type, item.expression && item.expression !== "-" ? item.expression : ""].filter(Boolean).join(" "),
    expected: item.expected, actual: item.actual,
  }));
  if (!items.length && detail.review?.checkpoints?.length) {
    detail.review.checkpoints.forEach((item, index) => items.push({
      id: `r-${index}`, status: item.status === "未执行" ? "skip" : item.status === "通过" ? "pass" : "fail",
      layer: item.layer, title: item.note,
    }));
  }
  if (!items.some((item) => item.layer === "数据库" || item.layer === "落库") && detail.dbResult) {
    const assertion = detail.dbResult.assertion;
    items.push({
      id: "db", status: assertion?.pass === false || !detail.dbResult.ok ? "fail" : "pass", layer: "数据库",
      title: assertion?.type || "数据库校验", expected: assertion?.expected, actual: assertion?.actual,
      note: detail.dbResult.error || `返回 ${detail.dbResult.rowCount} 行`,
    });
  }
  (detail.middlewareResults ?? []).forEach((item, index) => items.push({
    id: `m-${index}`, status: item.status === "通过" ? "pass" : item.status === "未执行" ? "skip" : "fail",
    layer: item.type === "redis" ? "Redis" : "MQ",
    title: `${item.target || ""} ${item.command || ""}`.trim(),
    expected: item.expected, actual: item.actual, note: item.note,
  }));
  if (!items.length) {
    items.push({
      id: "none", status: statusOf(detail.verdict), layer: "执行",
      title: detail.detail || (statusOf(detail.verdict) === "skip" ? "未执行" : "无校验点"),
    });
  }
  return items;
}

function endpointOf(detail: ApiReportDetail): { method: string; path: string; summary: string } {
  const raw = detail.endpoint || (detail.request ? `${detail.request.method} ${detail.request.path}` : "");
  if (!raw) return { method: "—", path: "未关联接口", summary: "" };
  const [method, ...rest] = raw.trim().split(" ");
  const path = (rest.join(" ") || raw).replace(/\/\d+(?=\/|$)/g, "/{id}");
  return { method: method.toUpperCase(), path, summary: "" };
}

function buildTree(report: ApiReport): GroupNode[] {
  const details = report.details ?? [];
  if (!details.length) {
    if (!report.failures.length) return [];
    const cases: CaseNode[] = report.failures.map((failure, index) => ({
      key: `failure-${index}`, detail: { caseId: failure.caseId, title: failure.case, verdict: "不符",
        detail: failure.error } as ApiReportDetail,
      title: failure.case || failure.caseId || "未命名用例", status: "fail", failureIndex: index,
      checkpoints: [{ id: `f-${index}`, status: "fail", layer: "执行", title: failure.error || "执行失败" }],
    }));
    return [{
      key: "unlinked", method: "—", path: "未关联接口", summary: "",
      cases, counts: { pass: 0, fail: cases.length, skip: 0 },
    }];
  }
  if (report.executionType === "场景" || report.scenarioId) {
    const checkpoints = details.map((detail, index) => ({
      id: `s-${index}`, status: statusOf(detail.verdict), layer: `步骤 ${index + 1}`,
      title: detail.name || detail.endpoint || detail.caseId,
      note: [detail.endpoint, detail.http != null ? `HTTP ${detail.http}` : "", detail.detail].filter(Boolean).join(" · "),
    }));
    const status = statusOf(report.status ?? report.result);
    return [{
      key: "scene", method: "SCENE", path: report.targetName || report.name, summary: "场景用例",
      counts: { pass: status === "pass" ? 1 : 0, fail: status === "fail" ? 1 : 0, skip: status === "skip" ? 1 : 0 },
      cases: [{ key: "scene-case", detail: details[0], title: report.name, status, checkpoints, failureIndex: 0 }],
    }];
  }
  const groups = new Map<string, GroupNode>();
  for (const detail of details) {
    const scene = detail.scenarioId || detail.protocol === "scene";
    const endpoint = scene
      ? { method: "SCENE", path: detail.title?.replace(/^场景 · /, "") || "场景用例", summary: "" }
      : endpointOf(detail);
    const key = `${endpoint.method} ${endpoint.path}`;
    const group = groups.get(key) ?? {
      key, method: endpoint.method, path: endpoint.path, summary: endpoint.summary,
      cases: [], counts: { pass: 0, fail: 0, skip: 0 },
    };
    const status = statusOf(detail.verdict);
    const failureIndex = report.failures.findIndex((item) =>
      (item.caseId && item.caseId === detail.caseId) || item.case === detail.title);
    group.cases.push({
      key: `${key}:${detail.caseId}`, detail, title: detail.title || detail.caseId,
      status, checkpoints: checkpointsOf(detail), failureIndex,
    });
    group.counts[status] += 1;
    groups.set(key, group);
  }
  return [...groups.values()];
}

export function ExecutionReportTree({ report, readOnly = false, onRetriage, onFileDraft }: {
  report: ApiReport;
  readOnly?: boolean;
  onRetriage?: (report: ApiReport, index: number, triage: string) => void;
  onFileDraft?: (report: ApiReport, caseName: string, error: string) => void;
}) {
  const groups = useMemo(() => buildTree(report), [report]);
  const [filter, setFilter] = useState<Filter>("all");
  const [query, setQuery] = useState("");
  const [openGroups, setOpenGroups] = useState<Set<string>>(new Set());
  const [openCases, setOpenCases] = useState<Set<string>>(new Set());
  const [viewerBody, setViewerBody] = useState("");

  useEffect(() => {
    setOpenGroups(new Set(groups.map((group) => group.key)));
    setOpenCases(new Set(groups.flatMap((group) => group.cases.filter((item) => item.status === "fail").map((item) => item.key))));
  }, [report.id]);

  const keyword = query.trim().toLowerCase();
  const visibleGroups = groups.map((group) => ({
    ...group,
    cases: group.cases.filter((item) => {
      const text = [item.title, group.path, ...item.checkpoints.map((cp) => `${cp.title} ${cp.expected ?? ""} ${cp.actual ?? ""}`)].join(" ").toLowerCase();
      return (filter === "all" || item.status === filter) && (!keyword || text.includes(keyword));
    }),
  })).filter((group) => group.cases.length > 0);
  const counts = groups.reduce((acc, group) => {
    (["pass", "fail", "skip"] as Kind[]).forEach((kind) => { acc[kind] += group.counts[kind]; });
    return acc;
  }, { pass: 0, fail: 0, skip: 0 });
  const toggle = (setter: typeof setOpenGroups, value: string) => {
    setter((current) => {
      const next = new Set(current);
      if (next.has(value)) next.delete(value); else next.add(value);
      return next;
    });
  };
  const searching = Boolean(keyword) || filter !== "all";

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <Input className="h-8 w-52 text-[11px]" value={query} placeholder="搜索接口 / 用例 / 校验点"
          onChange={(event) => setQuery(event.target.value)} />
        {([
          ["all", `全部 ${counts.pass + counts.fail + counts.skip}`],
          ["fail", `失败 ${counts.fail}`],
          ["pass", `通过 ${counts.pass}`],
          ["skip", `跳过 ${counts.skip}`],
        ] as Array<[Filter, string]>).map(([value, label]) => (
          <button key={value} type="button" onClick={() => setFilter(value)}
            className={cx("rounded-full border px-2.5 py-1 text-[10px]",
              filter === value ? "border-brand-300 bg-brand-50 text-brand-700" : "border-line text-ink-500")}>
            {label}
          </button>
        ))}
        <span className="flex-1" />
        <Btn v="ghost" size="sm" onClick={() => {
          setOpenGroups(new Set(groups.map((group) => group.key)));
          setOpenCases(new Set(groups.flatMap((group) => group.cases.map((item) => item.key))));
        }}>全部展开</Btn>
        <Btn v="ghost" size="sm" onClick={() => { setOpenGroups(new Set()); setOpenCases(new Set()); }}>全部收起</Btn>
      </div>

      <div className="space-y-1">
        {visibleGroups.map((group) => {
          const groupOpen = openGroups.has(group.key) || searching;
          return (
            <div key={group.key} className="rounded-lg">
              <button type="button" aria-expanded={groupOpen} onClick={() => toggle(setOpenGroups, group.key)}
                className="flex w-full items-center gap-2 rounded-lg px-2 py-2 text-left hover:bg-ink-50">
                <Chevron open={groupOpen} />
                <Tag t={group.method} c={METHOD_TONE[group.method as keyof typeof METHOD_TONE] ?? "gray"} dot={false} />
                <code className="min-w-0 max-w-[46%] truncate font-mono text-[11px] font-semibold text-ink-800">{group.path}</code>
                <span className="flex-1" />
                {(["pass", "fail", "skip"] as Kind[]).map((kind) => group.counts[kind] > 0 && (
                  <Tag key={kind} t={`${group.counts[kind]} ${kind === "pass" ? "通过" : kind === "fail" ? "失败" : "跳过"}`}
                    c={STATUS_TONE[kind]} dot={false} />
                ))}
              </button>
              {groupOpen && (
                <div className="ml-5 border-l border-line pl-3">
                  {group.cases.map((item) => {
                    const caseOpen = openCases.has(item.key) || searching;
                    const failure = item.failureIndex >= 0 ? report.failures[item.failureIndex] : null;
                    return (
                      <div key={item.key} className="rounded-lg">
                        <button type="button" aria-expanded={caseOpen} onClick={() => toggle(setOpenCases, item.key)}
                          className="flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left hover:bg-ink-50">
                          <Chevron open={caseOpen} />
                          <StatusMark status={item.status} />
                          <code className="shrink-0 font-mono text-[10px] text-ink-400">{item.detail.caseId}</code>
                          <span className="min-w-0 flex-1 truncate text-[11px] font-medium text-ink-700">{item.title}</span>
                          {item.status === "fail" && <Tag t={`${item.checkpoints.filter((cp) => cp.status === "fail").length} 未通过`} c="red" dot={false} />}
                          <span className="shrink-0 text-[10px] text-ink-400">{item.checkpoints.length} 校验点</span>
                          {item.detail.elapsedMs ? <span className="shrink-0 text-[10px] text-ink-400">{item.detail.elapsedMs}ms</span> : null}
                        </button>
                        {caseOpen && (
                          <div className="ml-6 border-l border-line pb-2 pl-3">
                            {failure && !readOnly && (
                              <div className="mb-2 flex flex-wrap items-center gap-2 rounded-md bg-rose-50/60 px-2 py-1.5">
                                <span className="text-[10px] text-rose-700">业务归因</span>
                                <select className="h-6 rounded border border-line bg-white px-1 text-[10px] text-ink-600"
                                  value={failure.triage || "缺陷候选"} onChange={(event) => onRetriage?.(report, item.failureIndex, event.target.value)}>
                                  {["缺陷候选", "测试数据问题", "环境问题"].map((value) => <option key={value} value={value}>{value}</option>)}
                                </select>
                                {(failure.triage || "缺陷候选") === "缺陷候选" && (
                                  <Btn v="ghost" size="sm" onClick={() => onFileDraft?.(report, failure.case, failure.error)}>提缺陷草稿</Btn>
                                )}
                              </div>
                            )}
                            {item.checkpoints.map((cp) => (
                              <div key={cp.id} className={cx("grid grid-cols-[16px_52px_minmax(0,1fr)] items-start gap-2 rounded-md px-2 py-1.5",
                                cp.status === "fail" && "bg-rose-50/60")}>
                                <StatusMark status={cp.status} />
                                <span className="pt-0.5 text-[10px] text-ink-400">{cp.layer}</span>
                                <div className="min-w-0">
                                  <div className="break-words text-[11px] text-ink-700">{cp.title}</div>
                                  {(cp.expected || cp.actual || cp.note) && (
                                    <div className="mt-1 flex flex-wrap gap-x-3 gap-y-1 text-[10px] text-ink-500">
                                      {cp.expected && <span>期望 <code className="break-all rounded bg-ink-50 px-1">{cp.expected}</code></span>}
                                      {cp.actual && <span className={cp.status === "fail" ? "text-rose-600" : ""}>实际 <code className="break-all rounded bg-ink-50 px-1">{cp.actual}</code></span>}
                                      {cp.note && <span className="break-words text-ink-400">{cp.note}</span>}
                                    </div>
                                  )}
                                </div>
                              </div>
                            ))}
                            <CaseAttachments detail={item.detail} onViewBody={setViewerBody} />
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          );
        })}
        {visibleGroups.length === 0 && <div className="py-8 text-center text-[11px] text-ink-400">没有匹配的执行明细</div>}
      </div>
      <JsonViewerModal open={!!viewerBody} onClose={() => setViewerBody("")} title="接口返回结果（格式化）" body={viewerBody} />
    </div>
  );
}
