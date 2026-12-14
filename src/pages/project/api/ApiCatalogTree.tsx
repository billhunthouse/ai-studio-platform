import { useMemo, useState, type DragEvent } from "react";
import type { ApiCatalog, ApiEndpoint } from "@/api/types";
import { cx } from "@/lib/cx";
import { Btn } from "@/components/ui";

export function catalogPathOf(endpoint: ApiEndpoint): string {
  return String(endpoint.catalogPath || endpoint.module || "未归类").trim() || "未归类";
}

interface Node {
  path: string;
  label: string;
  count: number;
  children: Array<{ path: string; label: string; count: number }>;
}

function Pencil() {
  return (
    <svg viewBox="0 0 16 16" className="h-3 w-3" fill="none" stroke="currentColor" strokeWidth="1.4" aria-hidden="true">
      <path d="M3 13h2.5L13 5.5 10.5 3 3 10.5V13Z" />
      <path d="m9.5 4 2.5 2.5" />
    </svg>
  );
}

function Row({ active, label, count, depth, onSelect, onRename, onAdd, dragging, onDragStart, onDragOver, onDrop }: {
  active: boolean;
  label: string;
  count: number;
  depth: 0 | 1;
  onSelect: () => void;
  onRename?: () => void;
  onAdd?: () => void;
  dragging?: boolean;
  onDragStart?: () => void;
  onDragOver?: (event: DragEvent) => void;
  onDrop?: () => void;
}) {
  return (
    <div className={cx("group flex items-center gap-1 rounded-md pr-1",
      active ? "bg-brand-50 text-brand-600" : "text-ink-600 hover:bg-ink-50 hover:text-brand-600",
      dragging && "opacity-40", depth === 1 && "ml-3")}
      onDragOver={onDragOver} onDrop={onDrop}>
      <span draggable={!!onDragStart} onDragStart={onDragStart} title="拖拽排序"
        className="cursor-grab select-none px-0.5 text-[11px] text-ink-300">⠿</span>
      <button type="button" onClick={onSelect} title={label}
        className="flex min-w-0 flex-1 items-center justify-between gap-2 rounded-md px-2 py-1.5 text-left text-xs">
        <span className="flex min-w-0 items-center gap-1.5">
          <span className={cx("h-1.5 w-1.5 shrink-0 rounded-full", active ? "bg-brand-500" : "bg-ink-300")} />
          <span className="truncate">{label}</span>
        </span>
        <span className={cx("shrink-0 tabular-nums text-[10px]", active ? "text-brand-500" : "text-ink-400")}>{count}</span>
      </button>
      {onAdd && (
        <button type="button" onClick={onAdd} title={`在 ${label} 下新建目录`}
          className="rounded p-1 text-ink-300 opacity-50 hover:bg-white hover:text-brand-600 group-hover:opacity-100 focus:opacity-100">
          <span className="text-[13px] leading-none">+</span>
        </button>
      )}
      {onRename && (
        <button type="button" onClick={onRename} title={`重命名 ${label}`}
          className="rounded p-1 text-ink-300 opacity-50 hover:bg-white hover:text-brand-600 group-hover:opacity-100 focus:opacity-100">
          <Pencil />
        </button>
      )}
    </div>
  );
}

/** 业务域 → 模块目录树；服务维度作为独立筛选，不再混入目录。 */
export function ApiCatalogTree({ endpoints, catalogs, selected, onSelect, onRename, onAdd, onAuto, onReorder }: {
  endpoints: ApiEndpoint[];
  catalogs: ApiCatalog[];
  selected: string;
  onSelect: (path: string) => void;
  onRename: (path: string) => void;
  onAdd: (parentPath?: string) => void;
  onAuto: () => void;
  onReorder: (items: Array<{ path: string; order: number }>) => Promise<void>;
}) {
  const [dragging, setDragging] = useState<{ path: string; level: 0 | 1; parent?: string } | null>(null);
  const nodes = useMemo<Node[]>(() => {
    const order = new Map(catalogs.map((item) => [item.path, Number(item.order ?? 999)]));
    const map = new Map<string, Node>();
    for (const endpoint of endpoints) {
      const segments = catalogPathOf(endpoint).split("/").map((part) => part.trim()).filter(Boolean);
      const top = segments[0] || "未归类";
      const sub = segments.slice(1).join("/");
      const node = map.get(top) ?? { path: top, label: top, count: 0, children: [] };
      node.count += 1;
      if (sub) {
        const child = node.children.find((item) => item.path === `${top}/${sub}`);
        if (child) child.count += 1;
        else node.children.push({ path: `${top}/${sub}`, label: sub, count: 1 });
      }
      map.set(top, node);
    }
    for (const catalog of catalogs) {
      const segments = catalog.path.split("/").map((part) => part.trim()).filter(Boolean);
      const top = segments[0];
      if (!top) continue;
      const node = map.get(top) ?? { path: top, label: top, count: 0, children: [] };
      const sub = segments.slice(1).join("/");
      if (sub && !node.children.some((item) => item.path === `${top}/${sub}`)) {
        node.children.push({ path: `${top}/${sub}`, label: sub, count: 0 });
      }
      map.set(top, node);
    }
    return [...map.values()]
      .map((node) => ({
        ...node,
        children: [...node.children].sort((a, b) =>
          (order.get(a.path) ?? 999) - (order.get(b.path) ?? 999)
          || b.count - a.count || a.label.localeCompare(b.label)),
      }))
      .sort((a, b) =>
        (order.get(a.path) ?? 999) - (order.get(b.path) ?? 999)
        || b.count - a.count || a.label.localeCompare(b.label));
  }, [endpoints, catalogs]);

  const reorder = async (level: 0 | 1, parent: string | undefined, source: string, target: string) => {
    if (source === target) return;
    const paths = level === 0
      ? nodes.map((node) => node.path)
      : (nodes.find((node) => node.path === parent)?.children ?? []).map((child) => child.path);
    const next = [...paths];
    const from = next.indexOf(source);
    const to = next.indexOf(target);
    if (from < 0 || to < 0) return;
    next.splice(to, 0, ...next.splice(from, 1));
    await onReorder(next.map((path, index) => ({ path, order: index })));
  };

  return (
    <div>
      <div className="mb-2 flex items-center gap-1">
        <Btn v="ghost" size="sm" onClick={() => onAdd()}>+ 新建目录</Btn>
        <Btn v="ghost" size="sm" onClick={onAuto}>自动生成</Btn>
      </div>
      <div className="max-h-[60vh] space-y-0.5 overflow-y-auto pr-0.5">
      <Row active={!selected} label="全部" count={endpoints.length} depth={0} onSelect={() => onSelect("")} />
      {nodes.map((node) => (
        <div key={node.path}>
          <Row active={selected === node.path} label={node.label} count={node.count} depth={0}
            dragging={dragging?.path === node.path}
            onDragStart={() => setDragging({ path: node.path, level: 0 })}
            onDragOver={(event) => event.preventDefault()}
            onDrop={() => {
              if (dragging?.level === 0) void reorder(0, undefined, dragging.path, node.path);
              setDragging(null);
            }}
            onSelect={() => onSelect(node.path)} onRename={() => onRename(node.path)}
            onAdd={() => onAdd(node.path)} />
          {node.children.map((child) => (
            <Row key={child.path} active={selected === child.path} label={child.label} count={child.count} depth={1}
              dragging={dragging?.path === child.path}
              onDragStart={() => setDragging({ path: child.path, level: 1, parent: node.path })}
              onDragOver={(event) => event.preventDefault()}
              onDrop={() => {
                if (dragging?.level === 1 && dragging.parent === node.path) {
                  void reorder(1, node.path, dragging.path, child.path);
                }
                setDragging(null);
              }}
              onSelect={() => onSelect(child.path)} onRename={() => onRename(child.path)} />
          ))}
        </div>
      ))}
      </div>
    </div>
  );
}
