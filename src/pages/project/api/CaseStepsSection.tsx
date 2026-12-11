import { Btn, Field, Input, Textarea } from "@/components/ui";
import { splitEndpoint } from "./endpoint";

/** 用例编辑 · 请求参数（页面不再展示自然语言步骤）。 */
export function CaseStepsSection({ relatedApi, filledPath, query, onQuery, headers, onHeaders, body, onBody, extractions, onExtractions, onFillSample, filling }: {
  relatedApi: string;
  filledPath: string;
  query: string;
  onQuery: (value: string) => void;
  headers: Array<{ key: string; value: string }>;
  onHeaders: (value: Array<{ key: string; value: string }>) => void;
  body: string;
  onBody: (value: string) => void;
  extractions: Array<{ name: string; expression: string }>;
  onExtractions: (value: Array<{ name: string; expression: string }>) => void;
  onFillSample: () => void;
  filling: boolean;
}) {
  const { method, path } = splitEndpoint(relatedApi);
  return (
    <section className="space-y-2">
      <div className="flex items-center justify-between">
        <div className="text-[12px] font-semibold text-ink-800">请求参数</div>
        <Btn v="secondary" size="sm" loading={filling} onClick={onFillSample}>填充真实样本值</Btn>
      </div>
      <div className="space-y-3 rounded-xl border border-line bg-ink-50/40 p-3">
        <div className="flex flex-wrap items-center gap-2 text-[11px]">
          <span className="text-ink-500">被测接口</span>
          <code className="font-mono text-ink-800">{method || "—"} {filledPath || path || relatedApi || "—"}</code>
          {filledPath && <span className="text-[10px] text-emerald-600">已按真实样本替换路径占位</span>}
        </div>
        <Field label="查询串" hint="如 page=1&size=5；运行时优先于默认探测">
          <Input className="w-full font-mono text-[11px]" value={query} onChange={(e) => onQuery(e.target.value)} />
        </Field>
        <div>
          <div className="mb-1 text-[11px] text-ink-500">Headers</div>
          <div className="space-y-1.5">
            {headers.map((header, index) => (
              <div key={index} className="flex gap-1.5">
                <Input className="w-40 font-mono text-[11px]" placeholder="Header" value={header.key}
                  onChange={(e) => onHeaders(headers.map((h, i) => i === index ? { ...h, key: e.target.value } : h))} />
                <Input className="flex-1 font-mono text-[11px]" placeholder="Value" value={header.value}
                  onChange={(e) => onHeaders(headers.map((h, i) => i === index ? { ...h, value: e.target.value } : h))} />
                <Btn v="ghost" size="sm" onClick={() => onHeaders(headers.filter((_, i) => i !== index))}>删除</Btn>
              </div>
            ))}
            <Btn v="secondary" size="sm" onClick={() => onHeaders([...headers, { key: "", value: "" }])}>+ 添加 Header</Btn>
          </div>
        </div>
        <Field label="请求体" hint="JSON；留空时按接口契约构造">
          <Textarea className="h-32 w-full font-mono text-[11px]" spellCheck={false} value={body}
            onChange={(e) => onBody(e.target.value)} placeholder='{"field": "value"}' />
        </Field>
        <div>
          <div className="mb-1 text-[11px] text-ink-500">变量提取（供后续步骤引用）</div>
          <div className="space-y-1.5">
            {extractions.map((extraction, index) => (
              <div key={index} className="flex gap-1.5">
                <Input className="w-40 font-mono text-[11px]" placeholder="变量名" value={extraction.name}
                  onChange={(e) => onExtractions(extractions.map((x, i) => i === index ? { ...x, name: e.target.value } : x))} />
                <Input className="flex-1 font-mono text-[11px]" placeholder="JSONPath，如 $.data.id" value={extraction.expression}
                  onChange={(e) => onExtractions(extractions.map((x, i) => i === index ? { ...x, expression: e.target.value } : x))} />
                <Btn v="ghost" size="sm" onClick={() => onExtractions(extractions.filter((_, i) => i !== index))}>删除</Btn>
              </div>
            ))}
            <Btn v="secondary" size="sm" onClick={() => onExtractions([...extractions, { name: "", expression: "$.data" }])}>
              + 添加变量提取
            </Btn>
          </div>
        </div>
      </div>
    </section>
  );
}
