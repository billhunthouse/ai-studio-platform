import { useNavigate } from "react-router-dom";
import { defectsApi } from "@/api";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { Card, Empty, Tag } from "@/components/ui";

/** 关联缺陷：失败执行自动登记的缺陷（Defect.requirementId 关联） */
export function RelatedDefectsCard({ requirementId }: { requirementId: string }) {
  const { projectId } = useApp();
  const navigate = useNavigate();
  const { data: defects } = useAsync(
    () => defectsApi.list({ requirementId }).catch(() => []), [requirementId], []);

  const open = defects.filter((d) => !["已关闭", "已拒绝"].includes(d.status));

  return (
    <Card className="h-fit" title="关联缺陷"
      extra={<span className="text-[10px] text-ink-400">{defects.length} 条{open.length > 0 ? ` · ${open.length} 未关闭` : ""}</span>}>
      {defects.length === 0 ? (
        <Empty text="暂无关联缺陷" />
      ) : (
        <div className="max-h-36 space-y-0.5 overflow-auto">
          {defects.map((d) => (
            <button key={d.id}
              onClick={() => navigate(`/project/${projectId}/tasks/defects`)}
              className="flex w-full items-center gap-2 rounded px-2 py-1.5 text-left text-[11px] hover:bg-ink-50">
              <span className="font-mono text-[10px] text-ink-400">{d.id}</span>
              <span className="min-w-0 flex-1 truncate text-ink-600">{d.title}</span>
              <Tag t={d.severity} dot={false} />
              <Tag t={d.status} dot={false} />
            </button>
          ))}
        </div>
      )}
    </Card>
  );
}
