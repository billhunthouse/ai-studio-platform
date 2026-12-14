import type { CoverageDataDependency, CoverageDependencyKind } from "@/api/types";
import { Btn, Input, Select } from "@/components/ui";

const KINDS: Array<{ value: CoverageDependencyKind; label: string }> = [
  { value: "postgres", label: "PostgreSQL" },
  { value: "mysql", label: "MySQL" },
  { value: "redis", label: "Redis" },
  { value: "rabbitmq", label: "RabbitMQ" },
  { value: "kafka", label: "Kafka" },
];

/** 临时数据依赖编辑：每行一个依赖；SQL/Topic 用逗号或换行分隔。 */
export function DataDependenciesEditor({ value, onChange }: {
  value: CoverageDataDependency[];
  onChange: (next: CoverageDataDependency[]) => void;
}) {
  const patch = (index: number, next: Partial<CoverageDataDependency>) => {
    onChange(value.map((item, i) => (i === index ? { ...item, ...next } : item)));
  };
  const add = () => onChange([...value, { id: `dep-${value.length + 1}`, kind: "postgres", database: "app", initSqlFiles: [], topics: [] }]);
  const remove = (index: number) => onChange(value.filter((_, i) => i !== index));
  return (
    <div className="space-y-2">
      {value.map((dep, index) => {
        const isDb = dep.kind === "postgres" || dep.kind === "mysql";
        return (
          <div key={`${dep.id}-${index}`} className="rounded-lg border border-line p-3">
            <div className="grid gap-2 sm:grid-cols-[1.1fr_1fr_1fr_auto]">
              <Input aria-label="依赖 ID" value={dep.id} placeholder="依赖 ID"
                onChange={(e) => patch(index, { id: e.target.value })} />
              <Select aria-label="依赖类型" opts={KINDS.map((item) => item.label)}
                value={KINDS.find((item) => item.value === dep.kind)?.label ?? "PostgreSQL"}
                onChange={(e) => patch(index, { kind: (KINDS.find((item) => item.label === e.target.value)?.value ?? "postgres") })} />
              <Input aria-label="数据库名" value={dep.database ?? ""} placeholder="数据库名（仅 DB）"
                disabled={!isDb} onChange={(e) => patch(index, { database: e.target.value })} />
              <Btn v="danger" size="sm" onClick={() => remove(index)}>移除</Btn>
            </div>
            {isDb && (
              <Input className="mt-2 w-full" aria-label="初始化 SQL" value={(dep.initSqlFiles ?? []).join(",")}
                placeholder="仓库内初始化 SQL，逗号分隔：db/schema.sql,db/seed.sql"
                onChange={(e) => patch(index, { initSqlFiles: e.target.value.split(/[,\n]/).map((s) => s.trim()).filter(Boolean) })} />
            )}
            {dep.kind === "kafka" && (
              <Input className="mt-2 w-full" aria-label="初始化 Topic" value={(dep.topics ?? []).join(",")}
                placeholder="初始化 Topic，逗号分隔：order.created,order.paid"
                onChange={(e) => patch(index, { topics: e.target.value.split(/[,\n]/).map((s) => s.trim()).filter(Boolean) })} />
            )}
            <div className="mt-1.5 text-[10px] text-ink-400">
              每次运行启动临时容器；连接变量可用 ${"{deps."}{dep.id || "dep"}.url{"}"} 等占位符注入服务环境变量。
            </div>
          </div>
        );
      })}
      <Btn v="secondary" size="sm" onClick={add}>+ 添加数据依赖</Btn>
      {value.length === 0 && <div className="text-[10px] text-ink-400">未配置数据依赖：API 用例的 DB/Redis/MQ 校验将被清空，避免误连项目环境。</div>}
    </div>
  );
}
