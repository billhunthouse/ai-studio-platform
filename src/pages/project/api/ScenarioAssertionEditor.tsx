import { useId } from "react";
import type { Assertion } from "@/api/types";
import { useApp } from "@/store/app";
import { Btn, Input, Select } from "@/components/ui";

const ASSERT_TYPES = ["状态码", "gRPC状态", "Thrift状态", "Dubbo状态", "消息数量", "JSONPath", "响应包含", "响应时间", "响应头包含", "响应字段存在"];
const ASSERT_PATHS = ["$.data[*].id", "$.data[*].name", "$.data", "$.code"];

/** 场景步骤断言编辑：类型、表达式、期望值 + 常用断言模板。 */
export function ScenarioAssertionEditor({ assertions, onChange, availableVariables, availableInputs }: {
  assertions: Assertion[];
  onChange: (items: Assertion[]) => void;
  availableVariables: Array<{ name: string; from: string }>;
  availableInputs: Array<{ name: string; from: string }>;
}) {
  const { toast } = useApp();
  const pathListId = useId();
  const valueListId = useId();
  const update = (index: number, patch: Partial<Assertion>) =>
    onChange(assertions.map((item, cursor) => cursor === index ? { ...item, ...patch } : item));
  const add = (items: Assertion[]) => {
    const seen = new Set(assertions.map((item) => `${item.type}|${item.expression}|${item.expected}`));
    onChange([...assertions, ...items.filter((item) => !seen.has(`${item.type}|${item.expression}|${item.expected}`))]);
  };
  const stepNo = (label: string) => Number(label.match(/步骤 (\d+)/)?.[1] ?? 0);
  const nameInputs = [...availableInputs]
    .filter((item) => item.name.endsWith(".requestBody.name"))
    .sort((a, b) => stepNo(a.from) - stepNo(b.from));
  const basic = () => add([
    { type: "状态码", expression: "-", expected: "200" },
    { type: "JSONPath", expression: "$.code", expected: "0" },
  ]);
  const listCreated = () => {
    const variable = availableVariables.find((item) => /Id$/.test(item.name)) ?? availableVariables[0];
    if (!variable) { toast("前序步骤没有可用的提取变量，无法生成「包含新建数据」断言"); return; }
    const items: Assertion[] = [
      { type: "响应包含", expression: "$.data[*].id|$.data.records[*].id", expected: `\${${variable.name}}` },
    ];
    if (nameInputs[0]) {
      items.push({
        type: "响应包含", expression: "$.data[*].name|$.data.records[*].name",
        expected: `\${${nameInputs[0].name}}`,
      });
    }
    add(items);
  };
  const updated = () => {
    const latest = nameInputs[nameInputs.length - 1];
    if (!latest) { toast("前序步骤没有 name 入参，无法生成「字段已更新」断言"); return; }
    add([{ type: "JSONPath", expression: "$.data.name", expected: `\${${latest.name}}` }]);
  };
  const nonEmpty = () => add([{ type: "响应字段存在", expression: "$.data", expected: "非空" }]);

  return (
    <div>
      <div className="mb-1 text-[11px] text-ink-500">断言</div>
      <div className="mb-1.5 flex flex-wrap items-center gap-1">
        <span className="text-[10px] text-ink-400">模板</span>
        {[
          { label: "基础成功", action: basic },
          { label: "列表包含新建数据", action: listCreated },
          { label: "字段已更新", action: updated },
          { label: "响应非空", action: nonEmpty },
        ].map((item) => (
          <button key={item.label} type="button" onClick={item.action}
            className="rounded-md border border-line bg-white px-2 py-0.5 text-[10px] text-ink-600 hover:border-brand-300 hover:text-brand-700">
            {item.label}
          </button>
        ))}
      </div>
      <div className="space-y-1.5">
        {assertions.map((assertion, index) => (
          <div key={index} className="flex gap-1.5">
            <Select className="w-32" opts={ASSERT_TYPES} value={assertion.type}
              onChange={(e) => update(index, { type: e.target.value })} />
            <Input list={pathListId} className="w-40 font-mono text-[11px]" value={assertion.expression}
              placeholder={assertion.type === "响应包含" ? "$.data[*].id" : "表达式"}
              onChange={(e) => update(index, { expression: e.target.value })} />
            <Input list={valueListId} className="flex-1 font-mono text-[11px]" value={assertion.expected}
              placeholder={assertion.type === "响应包含" ? "包含值，可用 ${变量}" : "期望值"}
              onChange={(e) => update(index, { expected: e.target.value })} />
            <Btn v="ghost" size="sm" onClick={() => onChange(assertions.filter((_, cursor) => cursor !== index))}>删除</Btn>
          </div>
        ))}
        <datalist id={pathListId}>
          {ASSERT_PATHS.map((path) => <option key={path} value={path} />)}
        </datalist>
        <datalist id={valueListId}>
          {availableVariables.map((item) => (
            <option key={`v-${item.name}`} value={"${" + item.name + "}"} label={`变量 · ${item.from}`} />
          ))}
          {availableInputs.map((item) => (
            <option key={`i-${item.name}`} value={"${" + item.name + "}"} label={`入参 · ${item.from}`} />
          ))}
        </datalist>
        <div className="text-[10px] text-ink-400">
          「响应包含」：表达式支持 {"$.data[*].id"}；期望值可用 {"${warehouseId}"} 或前序入参 {"${step1.requestBody.name}"}
        </div>
        <Btn v="secondary" size="sm"
          onClick={() => onChange([...assertions, { type: "状态码", expression: "-", expected: "200" }])}>
          + 添加断言
        </Btn>
      </div>
    </div>
  );
}
