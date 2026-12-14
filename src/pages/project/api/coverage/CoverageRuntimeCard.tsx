import type { CoverageDockerStatus, CoverageTarget } from "@/api/types";
import { Btn, Card, Select } from "@/components/ui";

/** 运行入口：Docker 状态、目标服务与全量运行按钮。 */
export function CoverageRuntimeCard({ docker, targets, selected, busy, onSelect, onRun, onRefresh }: {
  docker: CoverageDockerStatus;
  targets: CoverageTarget[];
  selected: string;
  busy: boolean;
  onSelect: (id: string) => void;
  onRun: () => void;
  onRefresh: () => void;
}) {
  const enabled = targets.filter((item) => item.enabled);
  return (
    <Card title="覆盖率运行" extra={
      <div className="flex items-center gap-2">
        <Select className="h-8 text-[11px]" opts={enabled.map((item) => item.name)}
          value={enabled.find((item) => item.id === selected)?.name ?? ""}
          onChange={(e) => onSelect(enabled.find((item) => item.name === e.target.value)?.id ?? "")} />
        <Btn size="sm" disabled={busy || !selected || !docker.available} onClick={onRun}>
          {busy ? "运行中…" : "全量覆盖率运行"}
        </Btn>
        <Btn v="ghost" size="sm" onClick={onRefresh}>刷新</Btn>
      </div>
    }>
      <div className="text-[11px] leading-5 text-ink-500">
        全量运行会构建并启动选中服务及临时数据依赖，执行全部未归档 API 用例；成功后更新工程基线。部分运行请到“接口用例”页勾选用例后发起。
        {!docker.available && <span className="ml-1 text-rose-600">Docker 不可用：{docker.error}</span>}
      </div>
    </Card>
  );
}
