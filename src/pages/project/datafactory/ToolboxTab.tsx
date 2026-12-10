/** 工具箱：按分类浏览 83 个工具，点开即用（表单由后端参数声明驱动）。 */
import { useMemo, useState } from "react";
import { dataToolsApi } from "@/api";
import type { ToolCatalog, ToolDef, ToolRecord } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { Btn, Card, Empty, Input, Stat, Tag } from "@/components/ui";
import { ToolDialog } from "./ToolDialog";

export function ToolboxTab() {
  const { toast } = useApp();
  const { data, loading } = useAsync<ToolCatalog | null>(
    () => dataToolsApi.catalog().then((r) => r ?? null).catch(() => null), [], null);
  const { data: records, reload: reloadRecords } = useAsync<ToolRecord[]>(
    () => dataToolsApi.records().catch(() => []), [], [] as ToolRecord[]);
  const [category, setCategory] = useState("all");
  const [query, setQuery] = useState("");
  const [active, setActive] = useState<ToolDef | null>(null);
  const [tagFilter, setTagFilter] = useState("");

  const categories = data?.categories ?? [];
  const allTools = useMemo(() => categories.flatMap((group) => group.tools), [categories]);
  const visible = useMemo(() => {
    const text = query.trim().toLowerCase();
    return allTools.filter((tool) => {
      if (category !== "all" && tool.category !== category) return false;
      if (!text) return true;
      return `${tool.name} ${tool.key} ${tool.description}`.toLowerCase().includes(text);
    });
  }, [allTools, category, query]);

  const filteredRecords = useMemo(
    () => records.filter((record) => !tagFilter || record.tags.includes(tagFilter)),
    [records, tagFilter]);

  const removeRecord = async (id: string) => {
    try {
      await dataToolsApi.removeRecord(id);
      reloadRecords();
      toast("记录已删除");
    } catch (e) {
      toast(e instanceof Error ? e.message : "删除失败");
    }
  };

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-4 gap-4">
        <Stat label="工具总数" value={data?.total ?? 0} />
        <Stat label="分类" value={categories.length} />
        <Stat label="历史记录" value={records.length} />
        <Stat label="不可用（缺依赖）" value={allTools.filter((tool) => !tool.available).length} />
      </div>

      <Card
        title="工具目录"
        extra={<Input className="w-56" placeholder="搜索工具名称/说明" value={query}
          onChange={(e) => setQuery(e.target.value)} />}
      >
        <div className="mb-3 flex flex-wrap gap-1.5">
          <button onClick={() => setCategory("all")}
            className={`rounded-full px-3 py-1 text-[12px] ${category === "all" ? "bg-brand-500 text-white" : "bg-ink-100 text-ink-600"}`}>
            全部（{allTools.length}）
          </button>
          {categories.map((group) => (
            <button key={group.category} onClick={() => setCategory(group.category)}
              className={`rounded-full px-3 py-1 text-[12px] ${category === group.category ? "bg-brand-500 text-white" : "bg-ink-100 text-ink-600"}`}>
              {group.label}（{group.tools.length}）
            </button>
          ))}
        </div>

        {loading ? (
          <div className="py-8 text-center text-[12px] text-ink-400">加载中…</div>
        ) : visible.length === 0 ? (
          <Empty text="没有匹配的工具" />
        ) : (
          <div className="grid grid-cols-2 gap-2 md:grid-cols-3 xl:grid-cols-4">
            {visible.map((tool) => (
              <button key={tool.key} onClick={() => setActive(tool)}
                className="rounded-lg border border-line bg-white p-3 text-left transition-colors hover:border-brand-300">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[13px] font-medium text-ink-800">{tool.name}</span>
                  {!tool.available && <Tag t="依赖未安装" c="amber" dot={false} />}
                </div>
                <div className="mt-1 line-clamp-2 text-[11px] text-ink-500">{tool.description}</div>
                <div className="mt-1 font-mono text-[10px] text-ink-400">{"${" + tool.key + "()}"}</div>
              </button>
            ))}
          </div>
        )}
      </Card>

      <Card
        title="历史记录"
        extra={
          <div className="flex items-center gap-2">
            <Input className="w-40" placeholder="按标签筛选" value={tagFilter}
              onChange={(e) => setTagFilter(e.target.value)} />
            <Btn v="ghost" size="sm" onClick={() => reloadRecords()}>刷新</Btn>
          </div>
        }
      >
        {filteredRecords.length === 0 ? (
          <Empty text="还没有保存过执行结果。在工具弹窗里勾选「保存到历史」即可留痕。" />
        ) : (
          <div className="space-y-1.5">
            {filteredRecords.slice(0, 30).map((record) => (
              <div key={record.id} className="flex items-start justify-between gap-3 rounded-lg border border-line px-3 py-2">
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="text-[12px] font-medium text-ink-800">{record.toolName}</span>
                    {record.tags.map((tag) => <Tag key={tag} t={tag} c="blue" dot={false} />)}
                    {record.masked && <Tag t="已掩码" c="gray" dot={false} />}
                  </div>
                  <div className="mt-0.5 truncate font-mono text-[11px] text-ink-500">
                    {String(JSON.stringify(record.output)).slice(0, 120)}
                  </div>
                  <div className="text-[10px] text-ink-400">{record.createdAt} · {record.createdBy || "—"}</div>
                </div>
                <Btn v="danger" size="sm" onClick={() => void removeRecord(record.id)}>删除</Btn>
              </div>
            ))}
          </div>
        )}
      </Card>

      <ToolDialog
        tool={active}
        onClose={() => setActive(null)}
        onSaved={() => { reloadRecords(); toast("已保存到历史"); }}
      />
    </div>
  );
}
