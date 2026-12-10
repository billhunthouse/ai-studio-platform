/** 压测步骤卡片：请求、提取器、断言、思考时间的可视化编辑。 */
import type { PerfAssertion, PerfExtractor, PerfStep } from "@/api/types";
import { Btn, Field, Input, Select, Tag } from "@/components/ui";
import { METHOD_OPTS } from "./perfMeta";

const BODY_OPTS = [
  { value: "none", label: "无请求体" },
  { value: "json", label: "JSON" },
  { value: "form", label: "表单" },
  { value: "text", label: "纯文本" },
];

const ASSERT_OPTS = [
  { value: "status", label: "状态码等于" },
  { value: "rt", label: "响应时间不超过(ms)" },
  { value: "contains", label: "响应体包含" },
  { value: "notContains", label: "响应体不包含" },
  { value: "jsonEquals", label: "JSON 取值等于" },
];

const EXTRACT_OPTS = [
  { value: "jsonpath", label: "JSONPath" },
  { value: "regex", label: "正则" },
  { value: "header", label: "响应头" },
];

function PairsEditor({
  label, pairs, onChange, placeholder,
}: {
  label: string;
  pairs: { name: string; value: string }[];
  onChange: (next: { name: string; value: string }[]) => void;
  placeholder: [string, string];
}) {
  const update = (index: number, key: "name" | "value", value: string) => {
    const next = pairs.map((pair, i) => (i === index ? { ...pair, [key]: value } : pair));
    onChange(next);
  };
  return (
    <div>
      <div className="mb-1 text-[11px] font-medium text-ink-600">{label}</div>
      <div className="space-y-1.5">
        {pairs.map((pair, index) => (
          <div key={index} className="flex items-center gap-2">
            <Input className="w-40" value={pair.name} placeholder={placeholder[0]}
              onChange={(e) => update(index, "name", e.target.value)} />
            <Input className="flex-1" value={pair.value} placeholder={placeholder[1]}
              onChange={(e) => update(index, "value", e.target.value)} />
            <Btn v="ghost" size="sm" onClick={() => onChange(pairs.filter((_, i) => i !== index))}>移除</Btn>
          </div>
        ))}
      </div>
      <Btn v="text" size="sm" className="mt-1"
        onClick={() => onChange([...pairs, { name: "", value: "" }])}>+ 添加</Btn>
    </div>
  );
}

export function StepCard({
  step, index, onChange, onRemove, onDuplicate,
}: {
  step: PerfStep;
  index: number;
  onChange: (next: PerfStep) => void;
  onRemove: () => void;
  onDuplicate: () => void;
}) {
  const patch = (part: Partial<PerfStep>) => onChange({ ...step, ...part });

  const updateExtractor = (i: number, part: Partial<PerfExtractor>) =>
    patch({ extractors: step.extractors.map((ex, idx) => (idx === i ? { ...ex, ...part } : ex)) });
  const updateAssertion = (i: number, part: Partial<PerfAssertion>) =>
    patch({ assertions: step.assertions.map((a, idx) => (idx === i ? { ...a, ...part } : a)) });

  return (
    <div className="rounded-lg border border-line bg-white">
      <div className="flex items-center gap-2 border-b border-ink-100 px-3 py-2">
        <span className="text-[11px] text-ink-400">#{index + 1}</span>
        <Tag t={step.method} c="blue" dot={false} />
        <Input className="h-8 flex-1" value={step.name} placeholder="步骤名称"
          onChange={(e) => patch({ name: e.target.value })} />
        <Btn v="text" size="sm" onClick={onDuplicate}>复制</Btn>
        <Btn v="danger" size="sm" onClick={onRemove}>删除</Btn>
      </div>

      <div className="space-y-3 p-3">
        <div className="flex items-end gap-2">
          <Field label="方法" className="w-28">
            <Select opts={METHOD_OPTS} value={step.method}
              onChange={(e) => patch({ method: e.target.value as PerfStep["method"] })} />
          </Field>
          <Field label="URL" hint="支持 ${变量}，如 ${base}/api/orders" className="flex-1">
            <Input value={step.url} placeholder="${base}/api/orders"
              onChange={(e) => patch({ url: e.target.value })} />
          </Field>
          <Field label="思考时间(秒)" className="w-28">
            <Input type="number" min={0} value={step.thinkTime}
              onChange={(e) => patch({ thinkTime: Number(e.target.value) || 0 })} />
          </Field>
        </div>

        <PairsEditor label="请求头" pairs={step.headers} placeholder={["Content-Type", "application/json"]}
          onChange={(headers) => patch({ headers })} />
        <PairsEditor label="Query 参数" pairs={step.params} placeholder={["page", "1"]}
          onChange={(params) => patch({ params })} />

        <div className="flex items-end gap-2">
          <Field label="请求体类型" className="w-36">
            <Select opts={BODY_OPTS} value={step.bodyType}
              onChange={(e) => patch({ bodyType: e.target.value as PerfStep["bodyType"] })} />
          </Field>
          {step.bodyType !== "none" && (
            <Field label="请求体" hint="支持 ${变量}" className="flex-1">
              <textarea
                className="min-h-[72px] w-full rounded-lg border border-line bg-white px-2.5 py-2 font-mono text-[12px] outline-none focus:border-brand-400"
                value={step.body}
                onChange={(e) => patch({ body: e.target.value })}
              />
            </Field>
          )}
        </div>

        <div>
          <div className="mb-1 text-[11px] font-medium text-ink-600">{"变量提取（供后续步骤用 ${变量名} 引用）"}</div>
          <div className="space-y-1.5">
            {step.extractors.map((ex, i) => (
              <div key={i} className="flex items-center gap-2">
                <Input className="w-36" value={ex.name} placeholder="变量名"
                  onChange={(e) => updateExtractor(i, { name: e.target.value })} />
                <Select className="w-32" opts={EXTRACT_OPTS} value={ex.type}
                  onChange={(e) => updateExtractor(i, { type: e.target.value as PerfExtractor["type"] })} />
                <Input className="flex-1" value={ex.expr} placeholder="$.data.token"
                  onChange={(e) => updateExtractor(i, { expr: e.target.value })} />
                <Input className="w-20" type="number" min={0} value={ex.index ?? 0} placeholder="序号"
                  onChange={(e) => updateExtractor(i, { index: Number(e.target.value) || 0 })} />
                <Btn v="ghost" size="sm"
                  onClick={() => patch({ extractors: step.extractors.filter((_, idx) => idx !== i) })}>移除</Btn>
              </div>
            ))}
          </div>
          <Btn v="text" size="sm" className="mt-1"
            onClick={() => patch({ extractors: [...step.extractors, { name: "", type: "jsonpath", expr: "", index: 0 }] })}>
            + 添加提取器
          </Btn>
        </div>

        <div>
          <div className="mb-1 text-[11px] font-medium text-ink-600">断言（失败计入错误率）</div>
          <div className="space-y-1.5">
            {step.assertions.map((asrt, i) => (
              <div key={i} className="flex items-center gap-2">
                <Select className="w-44" opts={ASSERT_OPTS} value={asrt.type}
                  onChange={(e) => updateAssertion(i, { type: e.target.value as PerfAssertion["type"] })} />
                {asrt.type === "jsonEquals" && (
                  <Input className="w-40" value={asrt.target ?? ""} placeholder="$.code"
                    onChange={(e) => updateAssertion(i, { target: e.target.value })} />
                )}
                <Input className="flex-1" value={asrt.expected} placeholder={asrt.type === "status" ? "200" : "期望值"}
                  onChange={(e) => updateAssertion(i, { expected: e.target.value })} />
                <Btn v="ghost" size="sm"
                  onClick={() => patch({ assertions: step.assertions.filter((_, idx) => idx !== i) })}>移除</Btn>
              </div>
            ))}
          </div>
          <Btn v="text" size="sm" className="mt-1"
            onClick={() => patch({ assertions: [...step.assertions, { type: "status", expected: "200" }] })}>
            + 添加断言
          </Btn>
        </div>
      </div>
    </div>
  );
}
