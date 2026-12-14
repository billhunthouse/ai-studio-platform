import { useMemo, useState } from "react";
import { apiVersionsApi } from "@/api";
import type { ApiVersionSummaryItem } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { Btn, Card, Table, Tag, Toolbar } from "@/components/ui";
import { ApiWorkspaceDrawer } from "./api/ApiWorkspaceDrawer";

const TRIGGER_LABEL: Record<string, string> = {
  initial: "初始版本", manual_edit: "人工编辑", spec_import: "规范导入",
  code_sync: "代码同步", merge: "接口合并", delete: "删除归档", update: "更新",
};

/** API 测试 → 接口版本：版本列表、破坏性变更提示，点击进入接口工作台版本页签。 */
export function ApiVersions() {
  const { data, loading } = useAsync(() => apiVersionsApi.list().catch(() => ({ total: 0, items: [] as ApiVersionSummaryItem[] })),
    [], { total: 0, items: [] as ApiVersionSummaryItem[] });
  const [query, setQuery] = useState("");
  const [breakingOnly, setBreakingOnly] = useState(false);
  const [selected, setSelected] = useState<ApiVersionSummaryItem | null>(null);
  const items = useMemo(() => {
    const keyword = query.trim().toLowerCase();
    return data.items.filter((item) => {
      if (breakingOnly && !item.hasBreaking) return false;
      if (!keyword) return true;
      return `${item.method} ${item.path} ${item.summary} ${item.service} ${item.catalogPath}`.toLowerCase().includes(keyword);
    });
  }, [data.items, query, breakingOnly]);
  return (
    <>
      <Card>
        <Toolbar placeholder="搜索接口路径 / 摘要 / 服务 / 目录" onSearch={setQuery}
          filters={<Btn v={breakingOnly ? "primary" : "secondary"} size="sm" onClick={() => setBreakingOnly((v) => !v)}>仅看破坏性变更</Btn>}>
          <span className="text-[11px] text-ink-500">共 {data.total} 个接口，展示 {items.length} 个</span>
        </Toolbar>
        <Table
          loading={loading}
          cols={["接口", "摘要", "服务/目录", "当前版本", "最近变更", "破坏性", "时间", ""]}
          rows={items.map((item) => [
            <span key="api" className="flex items-center gap-1.5 font-mono text-[11px] text-ink-800">
              <Tag t={item.method} c={item.method === "GET" ? "blue" : item.method === "DELETE" ? "red" : "green"} dot={false} />
              {item.path}
            </span>,
            item.summary || "—",
            <span key="svc" className="text-[11px] text-ink-500">{item.service || "—"}<br />{item.catalogPath || "未归类"}</span>,
            <Tag key="v" t={`v${item.currentVersion}`} c="blue" dot={false} />,
            <span key="sum" className="block max-w-64 text-[11px] text-ink-600">{item.changeSummary}</span>,
            item.hasBreaking
              ? <Tag key="b" t={`破坏性 ${item.diffCounts.breaking}`} c="red" dot={false} />
              : <span key="b" className="text-[10px] text-ink-400">—</span>,
            <span key="t" className="text-[10px] text-ink-400">{item.capturedAt}<br />{TRIGGER_LABEL[item.trigger ?? ""] ?? item.trigger ?? ""}</span>,
            <Btn key="open" v="secondary" size="sm" onClick={() => setSelected(item)}>版本详情</Btn>,
          ])}
        />
        {!loading && items.length === 0 && <div className="px-2 py-8 text-center text-[11px] text-ink-400">暂无接口版本记录</div>}
      </Card>
      <ApiWorkspaceDrawer
        open={!!selected}
        apiId={selected?.apiId ?? ""}
        method={selected?.method ?? ""}
        path={selected?.path ?? ""}
        initialTab="versions"
        onClose={() => setSelected(null)}
      />
    </>
  );
}
