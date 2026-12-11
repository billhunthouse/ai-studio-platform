import { useEffect, useId, useState } from "react";
import { apiTestApi } from "@/api";
import type { Assertion, ScenarioStep } from "@/api/types";
import { useApp } from "@/store/app";
import { Btn, Field, Input, Modal, Textarea } from "@/components/ui";
import { ScenarioAssertionEditor } from "./ScenarioAssertionEditor";

const JSONPATH_HINTS = [
  "$.data.id", "$.id", "$.data.accessToken", "$.data.records[0].id", "$.data[0].id", "$.data",
];

/** 场景步骤编辑：请求参数、变量提取、断言。 */
export function ScenarioStepModal({ open, step, order, availableVariables = [], availableInputs = [], onClose, onSave, onDebugStep }: {
  open: boolean;
  step: ScenarioStep | null;
  order: number;
  availableVariables?: Array<{ name: string; from: string }>;
  /** 前序步骤入参引用：step1.requestBody.name / step1.requestQuery.page */
  availableInputs?: Array<{ name: string; from: string }>;
  onClose: () => void;
  onSave: (step: ScenarioStep) => void;
  onDebugStep?: (step: ScenarioStep) => Promise<void>;
}) {
  const { toast } = useApp();
  const queryId = useId();
  const bodyId = useId();
  const jsonpathListId = useId();
  const [lastField, setLastField] = useState<"query" | "body">("body");
  const [name, setName] = useState("");
  const [endpoint, setEndpoint] = useState("");
  const [query, setQuery] = useState("");
  const [headers, setHeaders] = useState<Array<{ key: string; value: string }>>([]);
  const [body, setBody] = useState("");
  const [extractions, setExtractions] = useState<Array<{ name: string; expression: string }>>([]);
  const [assertions, setAssertions] = useState<Assertion[]>([]);
  const [continueOnFailure, setContinueOnFailure] = useState(false);
  const [teardown, setTeardown] = useState(false);
  const [filledPath, setFilledPath] = useState("");
  const [filling, setFilling] = useState(false);
  const [debugging, setDebugging] = useState(false);
  const [error, setError] = useState("");

  /** 按接口契约与真实样本填充空参数（最新的可用流量/样本）。 */
  const fillSample = async (endpointValue = endpoint) => {
    const [method, ...rest] = endpointValue.trim().split(" ");
    const path = rest.join(" ");
    if (!method || !path) { setError("请先填写接口（METHOD /path）"); return; }
    setFilling(true);
    setError("");
    try {
      const sample = await apiTestApi.sample(method, path);
      setFilledPath(sample.filledPath || "");
      setQuery((current) => current || (sample.query || "").replace(/^\?/, ""));
      setBody((current) => current || (sample.body ? JSON.stringify(sample.body, null, 2) : ""));
      if (sample.notes?.length) toast(sample.notes[0]);
    } catch (e) {
      toast(e instanceof Error ? e.message : "样本读取失败");
    } finally {
      setFilling(false);
    }
  };

  /** 把 ${变量} 插入到最近聚焦的查询串/请求体光标处。 */
  const insertVariable = (name: string) => {
    const token = "${" + name + "}";
    const targetId = lastField === "query" ? queryId : bodyId;
    const current = lastField === "query" ? query : body;
    const element = document.getElementById(targetId) as HTMLInputElement | HTMLTextAreaElement | null;
    const start = element?.selectionStart ?? current.length;
    const end = element?.selectionEnd ?? current.length;
    const next = current.slice(0, start) + token + current.slice(end);
    if (lastField === "query") setQuery(next); else setBody(next);
    requestAnimationFrame(() => {
      const focused = document.getElementById(targetId) as HTMLInputElement | HTMLTextAreaElement | null;
      focused?.focus();
      focused?.setSelectionRange(start + token.length, start + token.length);
    });
  };

  useEffect(() => {
    if (!open) return;
    setError("");
    setLastField("body");
    setName(step?.name ?? `步骤 ${order}`);
    setEndpoint(step?.endpoint ?? "");
    setQuery(step?.requestQuery ?? "");
    setHeaders(Object.entries(step?.requestHeaders ?? {}).map(([key, value]) => ({ key, value })));
    setBody(step?.requestBody ? JSON.stringify(step.requestBody, null, 2) : "");
    setExtractions(step?.extractions ?? []);
    setAssertions(step?.assertions ?? []);
    setContinueOnFailure(!!step?.continueOnFailure);
    setTeardown(!!step?.teardown);
    setFilledPath("");
  }, [open, step, order]);

  // 打开步骤时若查询串/请求体为空，自动按接口真实样本补齐
  useEffect(() => {
    if (!open || !step?.endpoint) return;
    if (step.requestQuery || step.requestBody) return;
    void fillSample(step.endpoint);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, step?.id]);

  /** 收集当前表单为步骤对象；校验失败返回 null。 */
  const collectStep = (): ScenarioStep | null => {
    if (!endpoint.trim()) { setError("请填写接口（METHOD /path）"); return null; }
    let requestBody: Record<string, unknown> | null = null;
    if (body.trim()) {
      try {
        requestBody = JSON.parse(body) as Record<string, unknown>;
      } catch {
        setError("请求体不是合法 JSON");
        return null;
      }
    }
    return {
      id: step?.id ?? `st-${Date.now()}`,
      order,
      name: name.trim() || endpoint.trim(),
      endpoint: endpoint.trim(),
      requestQuery: query,
      requestHeaders: Object.fromEntries(headers.filter((h) => h.key).map((h) => [h.key, h.value])),
      requestBody,
      extractions,
      assertions,
      continueOnFailure,
      teardown,
      sourceStep: step?.sourceStep,
      unmapped: false,
    };
  };
  const save = () => {
    const next = collectStep();
    if (!next) return;
    onSave(next);
    toast("步骤已更新（记得保存场景）");
    onClose();
  };
  const debugStep = async () => {
    if (!onDebugStep) return;
    const next = collectStep();
    if (!next) return;
    setDebugging(true);
    try {
      await onDebugStep(next);
    } finally {
      setDebugging(false);
    }
  };

  return (
    <Modal open={open} title={`编辑步骤 ${order}`} onClose={onClose} width="max-w-3xl"
      footer={<>
        <Btn v="ghost" onClick={onClose}>取消</Btn>
        {onDebugStep && <Btn v="secondary" loading={debugging} onClick={() => void debugStep()}>调试本步</Btn>}
        <Btn onClick={save}>保存步骤</Btn>
      </>}>
      <div className="space-y-3">
        {error && <div className="rounded-lg bg-rose-50 px-3 py-2 text-[11px] text-rose-700">{error}</div>}
        <div className="grid grid-cols-2 gap-3">
          <Field label="步骤名称"><Input className="w-full" value={name} onChange={(e) => setName(e.target.value)} /></Field>
          <Field label="接口" hint="METHOD /path">
            <div className="flex gap-1.5">
              <Input className="min-w-0 flex-1 font-mono text-[11px]" value={endpoint}
                onChange={(e) => setEndpoint(e.target.value)} placeholder="POST /api/orders" />
              <Btn v="secondary" size="sm" loading={filling} onClick={() => void fillSample()}>填充样本</Btn>
            </div>
          </Field>
        </div>
        {filledPath && (
          <div className="text-[10px] text-emerald-600">
            真实样本路径：{filledPath}（路径占位已在执行时替换；自动填充的请求参数需点击「保存步骤」后生效）
          </div>
        )}
        <Field label="查询串"><Input id={queryId} className="w-full font-mono text-[11px]" value={query}
          onFocus={() => setLastField("query")}
          onChange={(e) => setQuery(e.target.value)} placeholder="page=1&size=5，可使用 ${变量}" /></Field>
        <div>
          <div className="mb-1 text-[11px] text-ink-500">Headers</div>
          <div className="space-y-1.5">
            {headers.map((header, index) => (
              <div key={index} className="flex gap-1.5">
                <Input className="w-40 font-mono text-[11px]" value={header.key} placeholder="Header"
                  onChange={(e) => setHeaders(headers.map((h, i) => i === index ? { ...h, key: e.target.value } : h))} />
                <Input className="flex-1 font-mono text-[11px]" value={header.value} placeholder="Value"
                  onChange={(e) => setHeaders(headers.map((h, i) => i === index ? { ...h, value: e.target.value } : h))} />
                <Btn v="ghost" size="sm" onClick={() => setHeaders(headers.filter((_, i) => i !== index))}>删除</Btn>
              </div>
            ))}
            <Btn v="secondary" size="sm" onClick={() => setHeaders([...headers, { key: "", value: "" }])}>+ 添加 Header</Btn>
          </div>
        </div>
        <Field label="请求体" hint="JSON；留空时运行时按接口契约自动构造；可使用 ${变量}">
          <Textarea id={bodyId} className="h-28 w-full font-mono text-[11px]" spellCheck={false} value={body}
            onFocus={() => setLastField("body")}
            onChange={(e) => setBody(e.target.value)} />
        </Field>
        {availableVariables.length > 0 && (
          <div>
            <div className="mb-1 text-[11px] text-ink-500">
              上一步可用变量 <span className="text-ink-400">（点击插入到查询串/请求体的光标处）</span>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {availableVariables.map((variable) => (
                <button key={variable.name} type="button" title={`来自 ${variable.from}`}
                  onMouseDown={(e) => e.preventDefault()}
                  onClick={() => insertVariable(variable.name)}
                  className="rounded-md border border-line bg-white px-2 py-0.5 font-mono text-[11px] text-ink-700 hover:border-brand-300 hover:text-brand-700">
                  {"${" + variable.name + "}"}
                </button>
              ))}
            </div>
          </div>
        )}
        <div>
          <div className="mb-1 text-[11px] text-ink-500">变量提取（从本步响应取值，后续步骤用 {"${变量名}"} 引用）</div>
          <div className="space-y-1.5">
            {extractions.map((item, index) => (
              <div key={index} className="flex gap-1.5">
                <Input className="w-36 font-mono text-[11px]" value={item.name} placeholder="变量名"
                  onChange={(e) => setExtractions(extractions.map((x, i) => i === index ? { ...x, name: e.target.value } : x))} />
                <Input list={jsonpathListId} className="flex-1 font-mono text-[11px]" value={item.expression}
                  placeholder="$.data.id（支持 a|b 备选路径）"
                  onChange={(e) => setExtractions(extractions.map((x, i) => i === index ? { ...x, expression: e.target.value } : x))} />
                <Btn v="ghost" size="sm" onClick={() => setExtractions(extractions.filter((_, i) => i !== index))}>删除</Btn>
              </div>
            ))}
            <datalist id={jsonpathListId}>
              {JSONPATH_HINTS.map((path) => <option key={path} value={path} />)}
            </datalist>
            <Btn v="secondary" size="sm" onClick={() => setExtractions([...extractions, { name: "", expression: "$.data.id" }])}>
              + 添加变量提取
            </Btn>
          </div>
        </div>
        <ScenarioAssertionEditor assertions={assertions} onChange={setAssertions}
          availableVariables={availableVariables} availableInputs={availableInputs} />
        <div className="flex flex-wrap items-center gap-4 text-[11px] text-ink-600">
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={continueOnFailure} onChange={(e) => setContinueOnFailure(e.target.checked)} />
            失败后继续执行后续步骤
          </label>
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={teardown} onChange={(e) => setTeardown(e.target.checked)} />
            作为清理步骤（前序失败时仍执行）
          </label>
        </div>
      </div>
    </Modal>
  );
}
