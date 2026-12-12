import { useState } from "react";
import { Btn, Field, Input } from "@/components/ui";

/** Quick entry writes the same public case contract used by advanced JSON. */
export function RuntimeCaseBuilder({ onAdd, onExample, disabled }: {
  onAdd: (value: Record<string, unknown>) => void; onExample: () => void; disabled: boolean;
}) {
  const [path, setPath] = useState("/api/products");
  const [field, setField] = useState("code");
  const [expected, setExpected] = useState("0");
  const [status, setStatus] = useState("200");
  const [error, setError] = useState("");
  function add() {
    try {
      if (!path.startsWith("/") || path.startsWith("//")) throw new Error("接口路径必须为 / 开头的相对路径");
      const code = Number(status);
      if (!Number.isInteger(code) || code < 100 || code > 599) throw new Error("HTTP 状态码应为 100～599");
      const value: unknown = JSON.parse(expected);
      onAdd({ id: "api_" + crypto.randomUUID().slice(0, 8), title: "GET " + path, method: "GET", path,
        status: code, assertions: [{ path: field, operator: "equals", expected: value }] });
      setError("");
    } catch (e) { setError(e instanceof Error ? e.message : "添加失败"); }
  }
  return <div className="space-y-3 rounded-lg border border-line p-3">
    <p className="text-sm font-medium">快速添加只读 API 检查</p>
    <p className="text-xs text-ink-500">填写真实接口与预期；添加后可展开高级配置编辑。此处不会预先生成执行结果。</p>
    <div className="grid gap-3 sm:grid-cols-2">
      <Field label="GET 路径"><Input className="w-full" value={path} onChange={e => setPath(e.target.value)} /></Field>
      <Field label="HTTP 状态码"><Input type="number" min={100} max={599} className="w-full" value={status} onChange={e => setStatus(e.target.value)} /></Field>
      <Field label="响应字段路径" hint="例如 code 或 data.total；空值表示整个响应"><Input className="w-full" value={field} onChange={e => setField(e.target.value)} /></Field>
      <Field label="预期值（JSON）" hint={'数字填 0，字符串填 "成功"，布尔值填 true'}><Input className="w-full" value={expected} onChange={e => setExpected(e.target.value)} /></Field>
    </div>
    {error && <p role="alert" className="text-sm text-rose-700">{error}</p>}
    <div className="flex flex-wrap gap-2">
      <Btn type="button" v="secondary" disabled={disabled} onClick={add}>添加到用例列表</Btn>
      <Btn type="button" v="ghost" disabled={disabled} onClick={onExample}>载入商城只读验收示例</Btn>
    </div>
  </div>;
}
