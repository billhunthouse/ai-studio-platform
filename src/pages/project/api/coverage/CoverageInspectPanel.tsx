import { useEffect, useState } from "react";
import { coverageApi } from "@/api";
import type { CoverageChain, CoverageChainNode, CoverageSource, CoverageSuggestions } from "@/api/types";
import { useApp } from "@/store/app";
import { Btn, Tag } from "@/components/ui";

function TreeNode({ node, depth, selected, onSelect }: {
  node: CoverageChainNode;
  depth: number;
  selected: string;
  onSelect: (node: CoverageChainNode) => void;
}) {
  const [open, setOpen] = useState(depth < 2);
  const children = node.children ?? [];
  const status = node.status ?? (node.covered ? "covered" : "uncovered");
  const statusText = status === "covered" ? "已覆盖" : status === "partial" ? "部分覆盖" : "未覆盖";
  const statusColor = status === "covered" ? "green" : status === "partial" ? "amber" : "red";
  return (
    <div>
      <div className={`flex items-center gap-1.5 rounded-md px-1.5 py-1 ${selected === node.id ? "bg-brand-50 ring-1 ring-brand-200" : "hover:bg-ink-50"}`}
        style={{ marginLeft: depth * 16 }}>
        {children.length > 0 ? (
          <button className="w-4 shrink-0 text-[10px] text-ink-400" onClick={() => setOpen(!open)} aria-label={open ? "收起" : "展开"}>
            {open ? "▾" : "▸"}
          </button>
        ) : <span className="w-4 shrink-0" />}
        <button className="min-w-0 flex-1 truncate text-left font-mono text-[11px] text-brand-700 hover:underline"
          title={node.id} onClick={() => onSelect(node)}>{node.id}</button>
        <span className="shrink-0 font-mono text-[10px] text-ink-400">{node.file.split("/").pop()}:{node.line}</span>
        {node.runtimeOnly && <Tag t="运行时" c="blue" dot={false} />}
        <Tag t={statusText} c={statusColor} dot={false} />
      </div>
      {open && children.map((child) => (
        <TreeNode key={`${child.id}-${depth}`} node={child} depth={depth + 1} selected={selected} onSelect={onSelect} />
      ))}
    </div>
  );
}

const STATUS_CLASS: Record<string, string> = {
  covered: "bg-emerald-50 text-emerald-900 border-l-emerald-500",
  partial: "bg-amber-50 text-amber-900 border-l-amber-500",
  uncovered: "bg-rose-50 text-rose-900 border-l-rose-500",
  unknown: "bg-white text-ink-600 border-l-transparent",
};
const STATUS_LABEL: Record<string, string> = {
  covered: "全部覆盖", partial: "部分覆盖", uncovered: "未覆盖", unknown: "无覆盖数据",
};

/** 覆盖率面板：调用链树 + 方法源码三色覆盖 + 覆盖建议；嵌入接口工作台“覆盖率”页签。 */
export function CoverageInspectPanel({ runId, apiId, onGeneratedCases }: {
  runId: string;
  apiId: string;
  onGeneratedCases?: (cases: Array<{ id?: string; title?: string }>) => void;
}) {
  const { toast } = useApp();
  const [chain, setChain] = useState<CoverageChain | null>(null);
  const [selected, setSelected] = useState<CoverageChainNode | null>(null);
  const [source, setSource] = useState<CoverageSource | null>(null);
  const [suggestions, setSuggestions] = useState<CoverageSuggestions | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [generating, setGenerating] = useState(false);

  const loadSource = async (node: CoverageChainNode) => {
    setSelected(node);
    setBusy(true);
    try {
      setSource(await coverageApi.source(runId, node.file, node.id));
    } catch (e) {
      setError(e instanceof Error ? e.message : "加载方法源码失败");
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => {
    if (!runId || !apiId) return;
    setChain(null); setSource(null); setSelected(null); setSuggestions(null); setError("");
    Promise.all([coverageApi.chain(runId, apiId), coverageApi.suggestions(runId, apiId).catch(() => null)])
      .then(([value, suggestion]) => {
        setChain(value);
        setSuggestions(suggestion);
        const root = value.tree ?? value.nodes?.[0];
        if (root) void loadSource(root);
      })
      .catch((e: unknown) => setError(e instanceof Error ? e.message : "加载调用链失败"));
  }, [runId, apiId]); // eslint-disable-line react-hooks/exhaustive-deps

  const selectedSuggestion = suggestions?.suggestions.find((item) =>
    item.methodId === selected?.id || (selected?.id ? item.methodIds?.includes(selected.id) : false));
  const details = source?.lineDetails ?? (source ? source.lines.slice(source.startLine - 1, source.endLine).map((text, index) => ({
    line: source.startLine + index, text, status: source.coveredLines.includes(source.startLine + index) ? "covered" : "uncovered",
  })) : []);

  const generate = async () => {
    setGenerating(true);
    try {
      const result = await coverageApi.supplementCases(runId, apiId);
      toast(result.message || `已生成 ${result.created} 条补充用例`);
      setSuggestions(await coverageApi.suggestions(runId, apiId));
      onGeneratedCases?.(Array.isArray(result.cases) ? result.cases as Array<{ id?: string; title?: string }> : []);
    } catch (e) {
      toast(e instanceof Error ? e.message : "生成补充用例失败");
    } finally {
      setGenerating(false);
    }
  };

  return (
    <div className="space-y-3">
      {error && <div className="mb-3 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-[11px] text-rose-700">{error}</div>}
      {chain && (
        <div className="space-y-3">
          <div className="rounded-lg border border-line">
            <div className="flex items-center justify-between border-b border-ink-100 bg-ink-50/70 px-3 py-2">
              <div className="text-[12px] font-medium text-ink-800">代码调用链路</div>
              <div className="flex items-center gap-2 text-[10px] text-ink-500">
                <span>入口 {chain.entry}</span>
                <Tag t={`已覆盖 ${chain.coverage.covered}/${chain.coverage.total}`} c={chain.coverage.covered > 0 ? "green" : "red"} dot={false} />
                {(chain.coverage.partial ?? 0) > 0 && <Tag t={`部分 ${chain.coverage.partial}`} c="amber" dot={false} />}
                {chain.truncated && <Tag t="链路已截断" c="amber" dot={false} />}
              </div>
            </div>
            <div className="max-h-[34vh] overflow-auto p-2">
              {chain.tree ? <TreeNode node={chain.tree} depth={0} selected={selected?.id ?? ""} onSelect={(node) => void loadSource(node)} /> : (
                <div className="p-3 text-[11px] text-ink-400">没有可展示的调用链节点</div>
              )}
            </div>
          </div>

          <div className="rounded-lg border border-line">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-ink-100 bg-ink-50/70 px-3 py-2">
              <div className="text-[12px] font-medium text-ink-800">
                方法代码{source?.method ? ` · ${source.method.name}（${source.startLine}-${source.endLine} 行）` : ""}
                {source?.methodStatus && (
                  <Tag t={source.methodStatus === "covered" ? "方法全覆" : source.methodStatus === "partial" ? "方法部分覆盖" : "方法未覆盖"}
                    c={source.methodStatus === "covered" ? "green" : source.methodStatus === "partial" ? "amber" : "red"} dot={false} />
                )}
              </div>
              <div className="flex items-center gap-3 text-[10px] text-ink-500">
                <span className="flex items-center gap-1"><i className="h-2.5 w-2.5 rounded-sm bg-emerald-500" />全部覆盖</span>
                <span className="flex items-center gap-1"><i className="h-2.5 w-2.5 rounded-sm bg-amber-500" />部分覆盖</span>
                <span className="flex items-center gap-1"><i className="h-2.5 w-2.5 rounded-sm bg-rose-500" />未覆盖</span>
              </div>
            </div>
            <div className="max-h-[38vh] overflow-auto">
              {busy && <div className="p-4 text-[11px] text-ink-400">加载方法代码…</div>}
              {!busy && !source && <div className="p-4 text-[11px] text-ink-400">点击上方调用链节点查看对应方法代码。</div>}
              {source && source.lines.length === 0 && <div className="p-4 text-[11px] text-amber-700">{source.missingReason || "无法定位方法源码"}</div>}
              {source && details.length > 0 && (
                <div className="font-mono text-[11px] leading-5">
                  {details.map((item) => (
                    <div key={item.line} className={`flex gap-3 border-l-4 px-3 py-0.5 ${STATUS_CLASS[item.status] ?? STATUS_CLASS.unknown}`}>
                      <span className="w-10 shrink-0 select-none text-right text-ink-400">{item.line}</span>
                      <span className="w-16 shrink-0 text-[10px] opacity-70">{STATUS_LABEL[item.status] ?? item.status}</span>
                      <span className="whitespace-pre">{item.text || " "}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>

          <div className="rounded-lg border border-line">
            <div className="border-b border-ink-100 bg-ink-50/70 px-3 py-2 text-[12px] font-medium text-ink-800">覆盖建议</div>
            <div className="space-y-1.5 p-3">
              {suggestions?.suggestions.map((item) => (
                <div key={item.methodId || item.entryMethod || "all"} className={`rounded-md border px-2.5 py-2 text-[11px] ${(item.methodId && item.methodId === selected?.id) || (selected?.id && item.methodIds?.includes(selected.id)) ? "border-brand-200 bg-brand-50/60" : "border-line bg-white"}`}>
                  {item.name && <span className="mr-2 font-mono text-[10px] text-ink-500">{item.name}</span>}
                  {item.generated && <Tag t="已生成草稿" c="gray" dot={false} />}
                  <span className="ml-1 text-ink-600">{item.reason}</span>
                </div>
              ))}
              {!suggestions && <div className="text-[11px] text-ink-400">暂无覆盖率建议。</div>}
              {selectedSuggestion && <div className="text-[10px] text-ink-400">当前选中方法建议已高亮；生成按钮会为未覆盖方法创建接口用例草稿。</div>}
            </div>
          </div>
        </div>
      )}
      {!chain && !error && <div className="py-8 text-center text-[11px] text-ink-400">加载调用链…</div>}
      <div className="flex items-center justify-end gap-2">
        {suggestions?.canGenerate ? (
          <Btn loading={generating} onClick={() => void generate()}>生成补充用例（覆盖未命中方法）</Btn>
        ) : (suggestions?.existingCount ?? 0) > 0 ? (
          <span className="text-[11px] text-ink-400">未覆盖方法的补充用例已生成，不重复创建</span>
        ) : null}
      </div>
    </div>
  );
}
