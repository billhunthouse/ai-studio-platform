import type { CoverageTarget } from "@/api/types";
import { Btn, Card, Table, Tag } from "@/components/ui";

const tone = (target: CoverageTarget) => (target.enabled ? "green" : "gray");

/** 隔离服务配置列表：启用、预检、编辑、删除。 */
export function CoverageTargetsCard({ targets, busy, onCreate, onEdit, onToggle, onCheck, onDelete }: {
  targets: CoverageTarget[];
  busy: boolean;
  onCreate: () => void;
  onEdit: (target: CoverageTarget) => void;
  onToggle: (target: CoverageTarget) => void;
  onCheck: (target: CoverageTarget) => void;
  onDelete: (target: CoverageTarget) => void;
}) {
  return (
    <Card title="隔离服务" extra={<Btn size="sm" onClick={onCreate}>+ 新建隔离服务</Btn>}>
      <Table
        cols={["服务", "仓库", "语言", "启动命令", "数据依赖", "状态"]}
        rows={targets.map((target) => [
          <span key="name" className="font-medium text-ink-800">{target.name}<span className="ml-1 text-[10px] text-ink-400">{target.service}</span></span>,
          <span key="repo" className="text-[11px]">{target.repoName || target.repoId}</span>,
          <Tag key="lang" t={target.language === "java" ? "Java" : "Python"} c="blue" dot={false} />,
          <code key="cmd" className="block max-w-56 truncate text-[10px]" title={target.startCommand.join(" ")}>{target.startCommand.join(" ")}</code>,
          <span key="deps" className="text-[11px]">{target.dataDependencies.map((d) => d.kind).join(" / ") || "无"}</span>,
          <Tag key="status" t={target.enabled ? "已启用" : "未启用"} c={tone(target)} dot={false} />,
        ])}
        actions={(index) => {
          const target = targets[index];
          return (
            <>
              <Btn v="ghost" size="sm" disabled={busy} onClick={() => onEdit(target)}>编辑</Btn>
              <Btn v="ghost" size="sm" disabled={busy} onClick={() => onCheck(target)}>预检</Btn>
              <Btn v="secondary" size="sm" disabled={busy} onClick={() => onToggle(target)}>
                {target.enabled ? "停用" : "启用"}
              </Btn>
              <Btn v="danger" size="sm" disabled={busy} onClick={() => onDelete(target)}>删除</Btn>
            </>
          );
        }}
      />
      <div className="mt-2 text-[10px] text-ink-400">
        平台会从仓库 Dockerfile 构建镜像并启动独立容器；配置默认关闭，运行前请确认仓库可信。
      </div>
    </Card>
  );
}
