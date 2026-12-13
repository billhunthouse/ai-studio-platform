import { useState } from "react";
import type { PanoramaCase, PanoramaNode } from "@/api/trace";
import { Icon, Tag } from "@/components/ui";
import { cx } from "@/lib/cx";

export const TYPE_LABEL: Record<PanoramaNode["type"], string> = {
  requirement: "需求", page: "页面", api: "接口", code_artifact: "代码", table: "数据表",
};

const TYPE_TONE: Record<PanoramaNode["type"], "green" | "red" | "amber" | "blue" | "gray"> = {
  requirement: "blue", page: "amber", api: "green", code_artifact: "gray", table: "blue",
};

const REL_LABEL: Record<string, string> = {
  SPLITS_INTO: "拆分为", TRIGGERS: "调用", EXPOSED_BY: "由代码实现",
  READS_WRITES: "读写", CROSS_DB_READ: "跨库读", DERIVED_FROM: "派生自",
};

function CaseRow({ c }: { c: PanoramaCase }) {
  return (
    <div className="flex items-center gap-2 px-2 py-1 text-[11px]">
      <span className="font-mono text-[10px] text-ink-400">{c.id}</span>
      <span className="min-w-0 flex-1 truncate text-ink-600">{c.title}</span>
      <span className="text-[10px] text-ink-400">{c.via}</span>
      <Tag t={c.status} dot={false} />
    </div>
  );
}

function FieldTable({ title, fields, keys }: {
  title: string;
  fields: Array<Record<string, unknown>>;
  keys: [string, string][];
}) {
  if (!fields.length) return null;
  return (
    <div className="mt-1.5">
      <div className="mb-1 text-[10px] font-medium text-ink-500">{title}</div>
      <table className="w-full text-[10px]">
        <thead><tr>{keys.map(([key, label]) => <th key={key} className="px-1.5 py-1 text-left font-medium text-ink-500">{label}</th>)}</tr></thead>
        <tbody>
          {fields.map((f, i) => (
            <tr key={i} className="border-t border-ink-100">
              {keys.map(([k]) => (
                <td key={k} className="px-1.5 py-1 text-ink-600">{String(f[k] ?? "")}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function containsHighlight(node: PanoramaNode, highlight: Set<string>): boolean {
  return highlight.has(node.id) || node.children.some(child => containsHighlight(child, highlight));
}

/** 递归树节点。功能点匹配路径自动展开；ref 节点为回边占位。 */
export function PanoramaTreeNode({
  node, depth, highlight, onOpen,
}: {
  node: PanoramaNode;
  depth: number;
  highlight: Set<string>;
  onOpen: (type: string, id: string) => void;
}) {
  const [open, setOpen] = useState(() => depth < 2 || containsHighlight(node, highlight));
  const hasContent = node.children.length > 0 || (node.cases?.length ?? 0) > 0
    || !!node.contract || (node.columns?.length ?? 0) > 0;
  const expandable = hasContent && !node.ref;
  const highlighted = highlight.has(node.id);

  return (
    <div className={depth > 0 ? "ml-5 border-l border-ink-100 pl-3" : ""}>
      <div
        id={`pano-${node.type}-${node.id}`}
        className={cx(
          "group flex items-center gap-2 rounded-lg px-2 py-1.5",
          highlighted && "bg-brand-50 ring-1 ring-brand-200",
        )}
      >
        <button
          className={cx("grid h-4 w-4 shrink-0 place-items-center text-ink-400",
            expandable ? "hover:text-ink-700" : "invisible")}
          onClick={() => setOpen(!open)}
          disabled={!expandable}
          aria-expanded={expandable ? open : undefined}
          aria-label={`${open ? "收起" : "展开"}${TYPE_LABEL[node.type]}：${node.name}`}
        >
          <Icon name={open ? "chevron-down" : "chevron-right"} size={12} />
        </button>
        <Tag t={TYPE_LABEL[node.type]} c={TYPE_TONE[node.type]} dot={false} />
        {node.relType && (
          <span className="shrink-0 text-[10px] text-ink-400">{REL_LABEL[node.relType] ?? node.relType}</span>
        )}
        <button
          onClick={() => onOpen(node.type, node.id)}
          className="min-w-0 flex-1 truncate text-left text-[12px] font-medium text-ink-800 hover:text-brand-600"
          title={node.subtitle || node.name}
        >
          {node.name}
          {node.missing && <span className="ml-1 text-[10px] text-rose-500">（实体缺失）</span>}
        </button>
        {node.ref && <span className="shrink-0 text-[10px] text-ink-400">↩ 已在上方展开</span>}
        {node.inherited && (
          <span className="shrink-0 rounded bg-ink-100 px-1.5 py-0.5 text-[10px] text-ink-500">继承自父需求</span>
        )}
        {(node.cases?.length ?? 0) > 0 && (
          <span className="shrink-0 rounded bg-emerald-50 px-1.5 py-0.5 text-[10px] text-emerald-700">
            用例 {node.cases!.length}
          </span>
        )}
        {(node.columns?.length ?? 0) > 0 && (
          <span className="shrink-0 rounded bg-ink-100 px-1.5 py-0.5 text-[10px] text-ink-500">
            字段 {node.columns!.length}
          </span>
        )}
        {node.subtitle && (
          <span className="hidden max-w-56 truncate text-[10px] text-ink-400 xl:inline" title={node.subtitle}>
            {/* 代码节点路径只显示文件名，全路径 hover 可见 */}
            {node.type === "code_artifact" ? node.subtitle.split("/").pop() : node.subtitle}
          </span>
        )}
      </div>

      {open && !node.ref && (
        <div className="ml-5 border-l border-ink-100 pl-3">
          {/* api 节点：契约字段 + 用例 */}
          {node.contract && (
            <div className="mx-2 my-1 rounded-lg bg-ink-50/60 px-2.5 py-2">
              <FieldTable title="请求参数" fields={node.contract.params}
                keys={[["name", "参数"], ["in", "位置"], ["type", "类型"]]} />
              <FieldTable title="请求体字段" fields={node.contract.bodyFields}
                keys={[["name", "字段"], ["type", "类型"]]} />
              {node.contract.service && (
                <div className="mt-1 text-[10px] text-ink-400">服务：{node.contract.service}</div>
              )}
            </div>
          )}
          {/* table 节点：字段 */}
          {node.columns && node.columns.length > 0 && (
            <div className="mx-2 my-1 rounded-lg bg-ink-50/60 px-2.5 py-2">
              <FieldTable title="表字段" fields={node.columns as unknown as Array<Record<string, unknown>>}
                keys={[["name", "字段"], ["type", "类型"], ["comment", "说明"]]} />
            </div>
          )}
          {(node.cases ?? []).map((c) => <CaseRow key={c.id} c={c} />)}
          {node.children.map((child, i) => (
            <PanoramaTreeNode key={`${child.type}:${child.id}:${i}`} node={child} depth={depth + 1}
              highlight={highlight} onOpen={onOpen} />
          ))}
        </div>
      )}
    </div>
  );
}
