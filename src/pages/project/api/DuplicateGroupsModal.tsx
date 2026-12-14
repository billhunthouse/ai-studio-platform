import { useEffect, useState } from "react";
import type { ApiDuplicateResult } from "@/api/types";
import { Btn, Modal, Tag } from "@/components/ui";

/** 疑似重复接口：分组选择主接口后合并其余接口。 */
export function DuplicateGroupsModal({ open, result, busy, onClose, onMerge }: {
  open: boolean;
  result: ApiDuplicateResult | null;
  busy: boolean;
  onClose: () => void;
  onMerge: (targetId: string, sourceId: string) => Promise<void>;
}) {
  const [targets, setTargets] = useState<Record<string, string>>({});
  const groups = result?.groups ?? [];

  useEffect(() => {
    if (!open) return;
    const next: Record<string, string> = {};
    for (const group of groups) {
      if (group.items[0]) next[`${group.method} ${group.signature}`] = group.items[0].id;
    }
    setTargets(next);
  }, [open, result]);

  return (
    <Modal open={open} title="疑似重复接口" onClose={onClose} width="max-w-3xl"
      footer={<Btn v="ghost" onClick={onClose}>关闭</Btn>}>
      <div className="space-y-3">
        <div className="rounded-lg bg-ink-50 px-3 py-2 text-[11px] text-ink-500">
          按方法 + 归一化路径识别；选择主接口后，其余接口会合并来源证据、保留别名并归档。
        </div>
        {groups.length === 0 && <div className="py-10 text-center text-[11px] text-ink-400">没有发现疑似重复接口</div>}
        {groups.map((group) => {
          const key = `${group.method} ${group.signature}`;
          const target = targets[key] ?? group.items[0]?.id ?? "";
          return (
            <div key={key} className="rounded-xl border border-line p-3">
              <div className="mb-2 flex flex-wrap items-center gap-2">
                <Tag t={group.method} c="blue" dot={false} />
                <code className="font-mono text-[11px] text-ink-600">{group.signature}</code>
                <span className="text-[10px] text-ink-400">{group.items.length} 个疑似接口</span>
              </div>
              <div className="space-y-1">
                {group.items.map((item) => (
                  <label key={item.id}
                    className="flex cursor-pointer flex-wrap items-center gap-2 rounded-lg border border-ink-100 px-2.5 py-2 hover:bg-ink-50">
                    <input type="radio" name={key} checked={target === item.id}
                      onChange={() => setTargets((current) => ({ ...current, [key]: item.id }))} />
                    <code className="text-[11px] text-ink-800">{item.path}</code>
                    <span className="min-w-0 flex-1 truncate text-[10px] text-ink-500">{item.summary || "—"}</span>
                    {item.catalogPath && <Tag t={item.catalogPath} c="gray" dot={false} />}
                    {(item.sources ?? []).slice(0, 3).map((source, index) => (
                      <Tag key={`${item.id}-${index}-${source.type}`} t={source.type} c="gray" dot={false} />
                    ))}
                    {target === item.id && <Tag t="主接口" c="green" dot={false} />}
                  </label>
                ))}
              </div>
              <div className="mt-2 flex justify-end">
                <Btn v="secondary" size="sm" loading={busy}
                  disabled={!target || group.items.length < 2}
                  onClick={async () => {
                    for (const item of group.items) {
                      if (item.id !== target) await onMerge(target, item.id);
                    }
                  }}>
                  合并其余到主接口
                </Btn>
              </div>
            </div>
          );
        })}
      </div>
    </Modal>
  );
}
