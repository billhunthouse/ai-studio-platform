import { useState, type ReactNode } from "react";
import { Btn, Table, Tag } from "@/components/ui";
import type { Requirement } from "@/api/types";
import { clusterRelated, compareVersions, formatTime, normalizeTitle, splitTitleVersion, versionOf } from "./grouping";

interface DocEntry {
  /** 完整版（最新版本） */
  latest: Requirement;
  /** 历史版本（旧版本，完整版补漏来源） */
  history: Requirement[];
  base: string;
  version: string | null;
}

export interface DocsTabProps {
  docs: Requirement[];
  loading: boolean;
  onDetail: (id: string) => void;
  onDelete: (ids: string[]) => void;
  emptyAction?: ReactNode;
}

/** 同名文档按版本合并：最新版为完整版，旧版折叠为历史版本 */
function buildEntries(docs: Requirement[]): DocEntry[] {
  const byBase = new Map<string, Requirement[]>();
  for (const doc of docs) {
    const key = normalizeTitle(doc.title);
    byBase.set(key, [...(byBase.get(key) ?? []), doc]);
  }
  return [...byBase.values()].map((list) => {
    const sorted = [...list].sort(
      (a, b) => compareVersions(versionOf(b), versionOf(a)) || b.createdAt.localeCompare(a.createdAt),
    );
    const latest = sorted[0];
    return {
      latest,
      history: sorted.slice(1),
      base: splitTitleVersion(latest.title).base,
      version: versionOf(latest),
    };
  });
}

const ownerCell = (doc: Requirement): ReactNode => (
  <span className="text-[12px] text-ink-600">
    {doc.owner || (doc.docName?.startsWith("代码挖掘") ? <Tag t="代码挖掘" c="gray" dot={false} /> : "-")}
  </span>
);

export function DocsTab({ docs, loading, onDetail, onDelete, emptyAction }: DocsTabProps) {
  const [open, setOpen] = useState<Set<string>>(new Set());

  const entries = buildEntries(docs);
  const groups = clusterRelated(entries.map((e) => e.base))
    .map((idxs) => idxs.map((i) => entries[i]).sort((a, b) => b.latest.createdAt.localeCompare(a.latest.createdAt)))
    .sort((g1, g2) => g2[0].latest.createdAt.localeCompare(g1[0].latest.createdAt));

  const toggle = (id: string) => {
    setOpen((current) => {
      const next = new Set(current);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const rows: ReactNode[][] = [];
  const targets: (Requirement | null)[] = [];

  for (const group of groups) {
    if (group.length > 1) {
      rows.push([
        <div key="divider" className="flex items-center gap-2 text-[11px] font-medium text-ink-400">
          <span className="h-px w-4 bg-ink-200" />
          关联文档组 · {group.length} 篇
          <span className="h-px w-4 bg-ink-200" />
        </div>,
        "", "", "", "", "",
      ]);
      targets.push(null);
    }
    for (const entry of group) {
      const merged = entry.history.length;
      const isOpen = open.has(entry.latest.id);
      rows.push([
        <div key="name" className="flex items-center gap-2">
          {merged > 0 && <Tag t={`完整版 · 合并 ${merged + 1} 个版本`} c="green" dot={false} />}
          <div className="min-w-0">
            <div className="max-w-[420px] truncate font-medium text-ink-800" title={entry.latest.title}>{entry.latest.title}</div>
            <div className="font-mono text-[10px] leading-4 text-ink-400">{entry.latest.id}</div>
          </div>
        </div>,
        <div key="ver" className="flex items-center gap-2">
          <span className="font-mono text-[11px] text-ink-600">{entry.version ?? "—"}</span>
          {merged > 0 && (
            <button
              onClick={() => toggle(entry.latest.id)}
              className="text-[11px] text-brand-600 underline-offset-2 hover:underline"
            >
              {isOpen ? "收起历史版本" : `历史版本 ${merged}`}
            </button>
          )}
        </div>,
        <span key="time" className="tabular-nums text-[12px] text-ink-500">{formatTime(entry.latest.createdAt)}</span>,
        entry.latest.priority,
        entry.latest.status,
        ownerCell(entry.latest),
      ]);
      targets.push(entry.latest);
      if (merged > 0 && isOpen) {
        for (const old of entry.history) {
          rows.push([
            <div key="name" className="min-w-0 pl-6">
              <div className="max-w-[420px] truncate text-[12px] text-ink-600" title={old.title}>└ {old.title}</div>
              <div className="pl-3 font-mono text-[10px] leading-4 text-ink-400">{old.id}</div>
            </div>,
            <span key="ver" className="font-mono text-[11px] text-ink-400">{versionOf(old) ?? "—"}</span>,
            <span key="time" className="tabular-nums text-[12px] text-ink-400">{formatTime(old.createdAt)}</span>,
            old.priority,
            old.status,
            ownerCell(old),
          ]);
          targets.push(old);
        }
      }
    }
  }

  return (
    <Table
      cols={["需求名称", "版本", "导入时间", "优先级", "状态", "负责人"]}
      rows={rows}
      loading={loading}
      empty="暂无独立需求文档"
      emptyAction={emptyAction}
      actions={(i) => {
        const target = targets[i];
        if (!target) return null;
        return (
          <>
            <Btn v="secondary" size="sm" onClick={() => onDetail(target.id)}>详情</Btn>
            <Btn v="danger" size="sm" onClick={() => onDelete([target.id])}>删除</Btn>
          </>
        );
      }}
    />
  );
}
