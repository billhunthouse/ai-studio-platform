import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { pocApi } from "@/api";
import type { PocResult } from "@/api/poc";
import { downloadText } from "@/lib/download";
import { useApp } from "@/store/app";
import { Btn, Card, Field, Input, Select, Stat, Table, Tag, Textarea } from "@/components/ui";

const DEFAULT_ASSERTIONS = JSON.stringify([
  { type: "状态码", expression: "", expected: "200" },
  { type: "JSONPath", expression: "$.code", expected: "0" },
  { type: "响应字段存在", expression: "$.data.records", expected: "非空" },
], null, 2);

/** 最小 POC：一条需求 + 一个已登记接口，确定性生成用例/脚本并跑一轮。 */
export function MinimalPoc() {
  const { projectId, toast } = useApp();
  const [form, setForm] = useState({
    requirementTitle: "商品评价列表查询",
    requirementDescription: "登录后可分页查询商品评价列表，返回 code=0 与 records。",
    priority: "P1" as "P0" | "P1" | "P2",
    method: "GET" as "GET" | "POST" | "PUT" | "PATCH" | "DELETE",
    path: "/admin/reviews",
    requestQuery: "page=1&size=5",
  });
  const [assertionsText, setAssertionsText] = useState(DEFAULT_ASSERTIONS);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<PocResult | null>(null);

  const run = async () => {
    setRunning(true);
    setError("");
    let assertions: Array<{ type: string; expression: string; expected: string }> | undefined;
    try {
      const parsed = JSON.parse(assertionsText);
      if (!Array.isArray(parsed)) throw new Error("断言必须是数组");
      assertions = parsed;
    } catch (e) {
      setRunning(false);
      setError(e instanceof Error ? `断言 JSON 无效：${e.message}` : "断言 JSON 无效");
      return;
    }
    try {
      const data = await pocApi.run({
        requirementTitle: form.requirementTitle.trim(),
        requirementDescription: form.requirementDescription,
        priority: form.priority,
        method: form.method,
        path: form.path.trim(),
        requestQuery: form.requestQuery.trim(),
        assertions,
      });
      setResult(data);
      toast(`POC 完成：${data.run.verdict}，用例 ${data.case.id}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "POC 执行失败");
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="space-y-4">
      <Card title="最小需求 POC"
        extra={<span className="text-[10px] text-ink-400">
          需求 → 接口关联 → 用例 → pytest 脚本 → 执行 → 报告；全程确定性步骤，不调用 Agent
        </span>}>
        <div className="grid gap-3 md:grid-cols-2">
          <Field label="需求标题">
            <Input className="w-full" value={form.requirementTitle}
              onChange={(e) => setForm({ ...form, requirementTitle: e.target.value })} />
          </Field>
          <Field label="优先级">
            <Select value={form.priority} opts={["P0", "P1", "P2"]}
              onChange={(e) => setForm({ ...form, priority: e.target.value as "P0" | "P1" | "P2" })} />
          </Field>
          <Field label="需求描述" as="div">
            <Textarea rows={2} className="w-full" value={form.requirementDescription}
              onChange={(e) => setForm({ ...form, requirementDescription: e.target.value })} />
          </Field>
          <div className="grid grid-cols-[110px_1fr] gap-2">
            <Field label="方法">
              <Select value={form.method} opts={["GET", "POST", "PUT", "PATCH", "DELETE"]}
                onChange={(e) => setForm({ ...form, method: e.target.value as typeof form.method })} />
            </Field>
            <Field label="接口路径（需已在追溯资产中登记）">
              <Input className="w-full font-mono" value={form.path}
                onChange={(e) => setForm({ ...form, path: e.target.value })} placeholder="/admin/reviews" />
            </Field>
          </div>
          <Field label="Query（可选）">
            <Input className="w-full font-mono" value={form.requestQuery}
              onChange={(e) => setForm({ ...form, requestQuery: e.target.value })} placeholder="page=1&size=5" />
          </Field>
          <Field label="断言（JSON）" as="div">
            <Textarea rows={6} className="w-full font-mono text-[11px]" value={assertionsText}
              onChange={(e) => setAssertionsText(e.target.value)} />
          </Field>
        </div>
        <div className="mt-3 flex items-center gap-3">
          <Btn loading={running} onClick={() => void run()}>运行最小 POC</Btn>
          <span className="text-[11px] text-ink-400">会创建需求、接口关系、用例、脚本和执行报告（可追溯，不删除）</span>
        </div>
        {error && <p role="alert" className="mt-3 text-xs text-rose-600">{error}</p>}
      </Card>

      {result && <>
        <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
          <Stat label="需求" value={result.requirement.id} />
          <Stat label="用例" value={result.case.status} />
          <Stat label="脚本" value={result.script.syntaxOk ? `${result.script.lines} 行` : "语法失败"} />
          <Stat label="执行" value={result.run.verdict} />
          <Stat label="耗时" value={result.run.elapsedMs != null ? `${result.run.elapsedMs}ms` : "-"} />
        </div>

        <Card title="全链路关联">
          <ol className="space-y-3">
            <Step n={1} title="需求">
              <Link className="text-brand-600 hover:underline" to={`/project/${projectId}/requirements/${result.requirement.id}`}>
                {result.requirement.id} · {result.requirement.title}
              </Link>
              <Tag t={result.requirement.status} c="blue" dot={false} />
            </Step>
            <Step n={2} title="需求 → 接口关联">
              <span className="font-mono text-[11px]">{result.api.method} {result.api.path}</span>
              <span className="text-ink-400">（服务 {result.api.service || "-"}）</span>
              <Tag t={`${result.relation.type} · ${result.relation.status}`} c="green" dot={false} />
            </Step>
            <Step n={3} title="用例">
              <Link className="text-brand-600 hover:underline" to={`/project/${projectId}/testcases/${result.case.id}`}>
                {result.case.id} · {result.case.title}
              </Link>
              <Tag t={result.case.status} c={result.case.status === "通过" ? "green" : "amber"} dot={false} />
            </Step>
            <Step n={4} title="pytest 脚本">
              <span className="font-mono text-[11px]">sha256 {result.script.sha256.slice(0, 16)}…</span>
              <Tag t={result.script.syntaxOk ? "语法通过" : "语法失败"} c={result.script.syntaxOk ? "green" : "red"} dot={false} />
              {result.script.error && <span className="text-rose-600">{result.script.error}</span>}
            </Step>
            <Step n={5} title="执行与报告">
              <Tag t={result.run.verdict} c={result.run.verdict === "通过" ? "green" : "red"} dot={false} />
              <span className="text-ink-500">HTTP {result.run.http ?? "-"} · trace {result.run.traceId || "-"}</span>
              <Link className="text-brand-600 hover:underline" to={`/project/${projectId}/api/reports`}>
                报告 {result.reportId}
              </Link>
            </Step>
          </ol>
        </Card>

        <Card title="断言结果">
          <Table
            cols={["类型", "表达式", "期望", "实际", "结果"]}
            rows={result.run.assertions.map((a) => [
              a.type, <code key="e" className="text-[11px]">{a.expression || "-"}</code>, a.expected, a.actual,
              <Tag key="r" t={a.pass ? "通过" : "失败"} c={a.pass ? "green" : "red"} dot={false} />,
            ])}
            empty="用例没有断言"
          />
        </Card>

        <Card title="脚本预览" extra={<div className="flex items-center gap-2">
          <span className="text-[10px] text-ink-400">可独立 pytest 运行；平台侧由统一 API 执行器完成执行</span>
          <Btn v="ghost" size="sm" disabled={!result.script.content}
            onClick={() => downloadText(`${result.case.id}.py`, result.script.content, "text/x-python")}>
            下载脚本
          </Btn>
        </div>}>
          <pre className="max-h-96 overflow-auto rounded-lg bg-ink-950 p-3 text-[11px] leading-5 text-ink-100">{result.script.content || "未生成脚本"}</pre>
        </Card>
      </>}
    </div>
  );
}

function Step({ n, title, children }: { n: number; title: string; children: ReactNode }) {
  return (
    <li className="flex items-start gap-3">
      <span className="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-brand-50 text-[11px] font-semibold text-brand-600">{n}</span>
      <div className="min-w-0">
        <div className="text-[12px] font-medium text-ink-800">{title}</div>
        <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-ink-600">{children}</div>
      </div>
    </li>
  );
}
