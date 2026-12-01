import type { CoverageSummary } from "@/api/types";
import { Card, Stat, Table, Tag } from "@/components/ui";

interface Props {
  coverage: CoverageSummary | null;
  onOpenSymbol: (methodId: string) => void;
}

/**
 * 测试覆盖（静态估算，对照代码分析手册 4.1/4.3）：
 * 与真实行覆盖率分开标注；未测函数按被调用次数排序，先补影响面大的。
 */
export function CoverageCard({ coverage, onOpenSymbol }: Props) {
  if (!coverage) {
    return (
      <Card title="测试覆盖（静态估算）">
        <div className="px-2 py-4 text-xs text-ink-400">选择仓库并扫描后显示覆盖估算</div>
      </Card>
    );
  }
  return (
    <Card
      title={`测试覆盖（静态估算）· ${coverage.repo}`}
      extra={<Tag t="估算，不执行代码" c="gray" dot={false} />}
    >
      <div className="grid grid-cols-4 gap-3">
        <Stat label="被测试走到的函数" value={`${Math.round(coverage.coveredRatio * 100)}%`} />
        <Stat label="有直接测试的函数" value={`${Math.round(coverage.directRatio * 100)}%`} />
        <Stat label="有测试的接口" value={coverage.apis ? `${coverage.apisCovered}/${coverage.apis}` : "—"} />
        <Stat label="未测试函数" value={coverage.untestedTotal} />
      </div>

      <div className="mt-3">
        <div className="mb-1.5 text-xs font-medium">最该补测试的函数（按被调用次数排序，前 {coverage.untested.length}）</div>
        <Table
          cols={["函数", "文件:行", "被调用次数", ""]}
          rows={coverage.untested.map((item) => [
            <span key="id" className="font-mono text-[11px]">{item.id}</span>,
            <span key="f" className="font-mono text-[10px]">{item.file}:{item.line}</span>,
            String(item.fanIn),
            <span key="a" className="flex gap-1">
              <span className="text-[10px] text-ink-400">点函数名看详情 / 关联用例</span>
            </span>,
          ])}
          actions={(i) => (
            <button className="text-[11px] text-brand-600 hover:text-brand-700"
              onClick={() => onOpenSymbol(coverage.untested[i].id)}>详情</button>
          )}
        />
      </div>

      <div className="mt-3">
        <div className="mb-1.5 text-xs font-medium">按文件覆盖（低 → 高，前 10）</div>
        <div className="space-y-1">
          {coverage.files.slice(0, 10).map((f) => (
            <div key={f.file} className="flex items-center gap-2 text-[11px]">
              <span className="w-64 truncate font-mono text-ink-600" title={f.file}>{f.file}</span>
              <div className="h-1.5 w-40 rounded bg-ink-100">
                <div className="h-1.5 rounded bg-emerald-500" style={{ width: `${Math.round(f.ratio * 100)}%` }} />
              </div>
              <span className="text-ink-500">{f.covered}/{f.total} · {Math.round(f.ratio * 100)}%</span>
            </div>
          ))}
        </div>
      </div>

      <div className="mt-2 text-[10px] text-ink-400">
        {coverage.note}。「有直接测试」= 测试代码按名引用；「走到」= 沿调用关系最多三层。
        真实行覆盖率需要隔离执行环境运行仓库单测，当前未启用，不展示估计值以外的数字。
      </div>
    </Card>
  );
}