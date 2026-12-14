import { useState } from "react";
import type { Assertion, CaseRunReport, DbCheckResult, MiddlewareCheck, MiddlewareResult, TestCase } from "@/api/types";
import { Btn, Input, Select, Table, Tag, Textarea } from "@/components/ui";
import { JsonViewerModal } from "./JsonViewerModal";
import { BackendLogModal } from "./BackendLogModal";

const ASSERT_TYPES = ["状态码", "gRPC状态", "Thrift状态", "Dubbo状态", "消息数量", "JSONPath", "响应包含", "响应时间", "响应头包含", "响应字段存在"];
const REDIS_COMMANDS = ["GET", "HGET", "TTL", "EXISTS"];
const MQ_COMMANDS = ["消费一条", "断言存在", "断言数量"];
type Tone = "green" | "red" | "amber" | "gray" | "blue";
const tone = (status: string): Tone => status === "通过" ? "green" : status === "未执行" ? "amber" : status === "错误" ? "red" : "red";

export interface LastResult {
  verdict: string;
  http?: number;
  elapsed?: number;
  detail?: string;
  assertions: Array<{ type: string; expression: string; expected: string; actual: string; pass: boolean }>;
  db?: DbCheckResult | null;
  middleware: MiddlewareResult[];
  responseBody?: string;
  execLog: string[];
}

export function toLastResult(run: CaseRunReport | null | undefined, last: TestCase["lastRun"] | undefined): LastResult | null {
  if (run) {
    return {
      verdict: run.verdict ?? "—", http: run.actual?.http, elapsed: run.elapsedMs, detail: run.detail,
      assertions: run.assertionResults ?? [], db: run.dbResult,
      middleware: run.middlewareResults ?? [], responseBody: run.response?.body,
      execLog: run.execLog ?? [],
    };
  }
  if (!last) return null;
  return {
    verdict: last.verdict, http: last.http, elapsed: last.elapsedMs, detail: last.detail,
    assertions: last.assertions ?? [], db: last.dbResult,
    middleware: last.middlewareResults ?? [], responseBody: last.response?.body,
    execLog: last.execLog ?? [],
  };
}

/** 用例编辑 · 校验点：请求结果 + 数据库 + Redis/MQ，并展示最近一次实际结果。 */
export function CaseChecksSection({ assertions, onAssertions, dbCheck, onDbCheck, verifyDbMode, middlewareChecks, onMiddlewareChecks, last, onFillAssertions, onRefreshDbCheck }: {
  assertions: Assertion[];
  onAssertions: (value: Assertion[]) => void;
  dbCheck: string;
  onDbCheck: (value: string) => void;
  verifyDbMode?: string;
  middlewareChecks: MiddlewareCheck[];
  onMiddlewareChecks: (value: MiddlewareCheck[]) => void;
  last: LastResult | null;
  onFillAssertions: () => void;
  onRefreshDbCheck?: () => void;
}) {
  const [viewerOpen, setViewerOpen] = useState(false);
  const [logOpen, setLogOpen] = useState(false);
  const [showMiddleware, setShowMiddleware] = useState(false);
  const hasDb = dbCheck.trim().length > 0;
  const hasRedis = middlewareChecks.some((check) => check.type === "redis");
  const hasMq = middlewareChecks.some((check) => check.type === "mq");
  const showMiddlewareBlock = hasRedis || hasMq || showMiddleware;
  const patchCheck = (id: string, patch: Partial<MiddlewareCheck>) => {
    onMiddlewareChecks(middlewareChecks.map((check) => check.id === id ? { ...check, ...patch } : check));
  };
  const addCheck = (type: "redis" | "mq") => {
    onMiddlewareChecks([...middlewareChecks, {
      id: `${type}-${Date.now()}`, type,
      target: type === "redis" ? "cache:key" : "topic.name",
      command: type === "redis" ? "GET" : "断言存在",
      expectation: "", enabled: true, required: false,
    }]);
  };
  const renderChecks = (type: "redis" | "mq") => {
    const list = middlewareChecks.filter((check) => check.type === type);
    const results = (last?.middleware ?? []).filter((item) => item.type === type);
    return (
      <div className="space-y-1.5">
        <div className="flex items-center justify-between">
          <span className="text-[11px] text-ink-600">{type === "redis" ? "Redis 校验" : "MQ 校验"}</span>
          <Btn v="ghost" size="sm" onClick={() => addCheck(type)}>+ 添加</Btn>
        </div>
        {list.map((check) => {
          const result = results.find((item) => item.target === check.target && item.command === check.command);
          return (
            <div key={check.id} className="rounded-lg border border-line px-3 py-2">
              <div className="flex flex-wrap items-center gap-1.5">
                <Input className="w-52 font-mono text-[11px]" value={check.target}
                  placeholder={type === "redis" ? "Key 表达式" : "Topic / Queue"}
                  onChange={(e) => patchCheck(check.id, { target: e.target.value })} />
                <Select className="w-28" opts={type === "redis" ? REDIS_COMMANDS : MQ_COMMANDS}
                  value={check.command} onChange={(e) => patchCheck(check.id, { command: e.target.value })} />
                {type === "redis" && check.command === "HGET" && (
                  <Input className="w-28 font-mono text-[11px]" value={check.field ?? ""} placeholder="field"
                    onChange={(e) => patchCheck(check.id, { field: e.target.value })} />
                )}
                <Input className="flex-1 font-mono text-[11px]" value={check.expectation}
                  placeholder={type === "redis" ? "期望值，如 1" : "期望消息/数量"}
                  onChange={(e) => patchCheck(check.id, { expectation: e.target.value })} />
                <label className="flex items-center gap-1 text-[10px] text-ink-500">
                  <input type="checkbox" checked={check.enabled}
                    onChange={(e) => patchCheck(check.id, { enabled: e.target.checked })} />启用
                </label>
                <label className="flex items-center gap-1 text-[10px] text-ink-500">
                  <input type="checkbox" checked={!!check.required}
                    onChange={(e) => patchCheck(check.id, { required: e.target.checked })} />必检
                </label>
                <Btn v="ghost" size="sm" onClick={() => onMiddlewareChecks(middlewareChecks.filter((item) => item.id !== check.id))}>删除</Btn>
              </div>
              {result && (
                <div className="mt-1 flex flex-wrap items-center gap-2 text-[10px]">
                  <Tag t={result.status} c={tone(result.status)} dot={false} />
                  <span className="text-ink-500">实际 {result.actual || "—"}</span>
                  {result.note && <span className="text-amber-600">{result.note}</span>}
                </div>
              )}
            </div>
          );
        })}
        {list.length === 0 && <div className="rounded-lg border border-dashed border-ink-200 px-3 py-3 text-center text-[10px] text-ink-400">
          未配置 {type === "redis" ? "Redis" : "MQ"} 检查点
        </div>}
      </div>
    );
  };

  const db = last?.db;
  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-[12px] font-semibold text-ink-800">校验点</span>
        {!hasDb && onRefreshDbCheck && (
          <Btn v="ghost" size="sm" onClick={onRefreshDbCheck}>启用数据库校验</Btn>
        )}
        {!hasRedis && !hasMq && (
          <Btn v="ghost" size="sm" onClick={() => setShowMiddleware(true)}>添加中间件校验</Btn>
        )}
      </div>

      <div className="rounded-xl border border-line p-3">
        <div className="mb-2 flex items-center justify-between">
          <span className="text-[11px] font-medium text-ink-700">请求结果</span>
          <Btn v="secondary" size="sm" onClick={onFillAssertions}>按接口契约补齐</Btn>
        </div>
        {assertions.length === 0 && (
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2 rounded-lg bg-amber-50 px-3 py-2 text-[10px] text-amber-700">
            <span>还没有断言；运行只能按描述人工判断，建议至少配置状态码与业务码。</span>
            <Btn v="secondary" size="sm" onClick={onFillAssertions}>按接口契约补齐</Btn>
          </div>
        )}
        <div className="space-y-1.5">
          {assertions.map((assertion, index) => {
            const result = last?.assertions[index];
            return (
              <div key={index} className="flex flex-wrap items-center gap-1.5">
                <Select className="w-32" opts={ASSERT_TYPES} value={assertion.type}
                  onChange={(e) => onAssertions(assertions.map((a, i) => i === index ? { ...a, type: e.target.value } : a))} />
                <Input className="w-48 font-mono text-[11px]" placeholder="表达式/路径" value={assertion.expression}
                  onChange={(e) => onAssertions(assertions.map((a, i) => i === index ? { ...a, expression: e.target.value } : a))} />
                <Input className="flex-1 font-mono text-[11px]" placeholder="期望值" value={assertion.expected}
                  onChange={(e) => onAssertions(assertions.map((a, i) => i === index ? { ...a, expected: e.target.value } : a))} />
                {result && (
                  <Tag t={result.pass ? "通过" : `实际 ${result.actual}`} c={result.pass ? "green" : "red"} dot={false} />
                )}
                <Btn v="ghost" size="sm" onClick={() => onAssertions(assertions.filter((_, i) => i !== index))}>删除</Btn>
              </div>
            );
          })}
          <Btn v="secondary" size="sm"
            onClick={() => onAssertions([...assertions, { type: "JSONPath", expression: "$.code", expected: "0" }])}>
            + 添加断言
          </Btn>
        </div>
        {last && (
          <div className="mt-2 flex flex-wrap items-center gap-2 rounded-lg bg-ink-50 px-3 py-2 text-[10px]">
            <Tag t={last.verdict} c={last.verdict === "通过" ? "green" : "red"} dot={false} />
            {last.http != null && <span className="text-ink-600">HTTP {last.http}</span>}
            {last.elapsed != null && <span className="text-ink-500">{last.elapsed}ms</span>}
            {last.detail && <span className="text-rose-600">{last.detail}</span>}
          </div>
        )}
        {last?.responseBody && (
          <div className="mt-2">
            <div className="mb-1 flex items-center justify-between">
              <span className="text-[10px] text-ink-500">响应体</span>
              <Btn v="ghost" size="sm" onClick={() => setViewerOpen(true)}>格式化查看</Btn>
            </div>
            <pre className="max-h-24 overflow-auto rounded-lg bg-slate-900 p-2 text-[10px] text-emerald-300">{last.responseBody}</pre>
          </div>
        )}
        {(last?.execLog ?? []).length > 0 && (
          <details className="mt-2 rounded-lg bg-ink-50 px-3 py-2">
            <summary className="cursor-pointer text-[10px] font-medium text-ink-600">
              执行日志（{last?.execLog.length}）
            </summary>
            <pre className="mt-1 max-h-40 overflow-auto text-[10px] leading-4 text-ink-600">
              {(last?.execLog ?? []).join("\n")}
            </pre>
          </details>
        )}
        <div className="mt-2 flex justify-end">
          <Btn v="ghost" size="sm" onClick={() => setLogOpen(true)}>查看后台日志</Btn>
        </div>
      </div>

      {hasDb && <div className="rounded-xl border border-line p-3">
        <div className="mb-1 flex items-center justify-between">
          <span className="text-[11px] font-medium text-ink-700">数据库校验</span>
          <span className="flex items-center gap-2 text-[10px] text-ink-400">
            只读 SELECT / WITH{verifyDbMode ? ` · 模式 ${verifyDbMode}` : ""}
            {onRefreshDbCheck && <Btn v="ghost" size="sm" onClick={onRefreshDbCheck}>按契约刷新</Btn>}
          </span>
        </div>
        <Textarea className="h-20 w-full font-mono text-[11px]" spellCheck={false} value={dbCheck}
          onChange={(e) => onDbCheck(e.target.value)}
          placeholder="SELECT * FROM commerce.orders WHERE id = {{response.data.id}}" />
        <div className="mt-1 text-[10px] text-ink-400">
          列表接口模板按表结构展开 {"{{soft_delete}}"}（如 deleted=false）、{"{{order_by}}"}，
          按 query 参数生成 {"{{query_filters}}"}，并用 {"{{query.page}}"} / {"{{query.size}}"} 分页；
          运行时只查当前页数据，再与接口返回逐行比对。
        </div>
        {db && (
          <div className="mt-2 space-y-1">
            <div className="flex items-center gap-2 text-[10px]">
              <Tag t={db.assertion?.pass ? "通过" : "失败"} c={db.assertion?.pass ? "green" : "red"} dot={false} />
              <span className="text-ink-500">返回 {db.rowCount} 行</span>
              {db.error && <span className="text-rose-600">{db.error}</span>}
            </div>
            {db.columns.length > 0 && db.rows.length > 0 && (
              <>
                <div className="max-h-96 overflow-auto rounded-lg border border-ink-100">
                  <Table cols={db.columns} rows={db.rows.slice(0, 100).map((row) => row.map((cell, i) => <span key={i}>{cell ?? "NULL"}</span>))} />
                </div>
                {db.rows.length > 100 && (
                  <div className="text-[10px] text-ink-400">结果共 {db.rowCount} 行，当前显示前 100 行</div>
                )}
              </>
            )}
          </div>
        )}
      </div>}

      {showMiddlewareBlock && <div className="rounded-xl border border-line p-3">
        <div className="mb-2 text-[11px] font-medium text-ink-700">中间件校验</div>
        {hasRedis && renderChecks("redis")}
        {hasRedis && hasMq && <div className="my-3 border-t border-ink-100" />}
        {hasMq && renderChecks("mq")}
        {showMiddleware && !hasRedis && !hasMq && (
          <>
            {renderChecks("redis")}
            <div className="my-3 border-t border-ink-100" />
            {renderChecks("mq")}
          </>
        )}
      </div>}

      <JsonViewerModal open={viewerOpen} onClose={() => setViewerOpen(false)}
        title="接口返回结果（格式化）" body={last?.responseBody ?? ""} />
      <BackendLogModal open={logOpen} onClose={() => setLogOpen(false)} />
    </section>
  );
}
