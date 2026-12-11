import type { TestCase } from "@/api/types";
import { Stat } from "@/components/ui";

/** 接口用例页顶部统计：用例数、覆盖接口、自检通过、P0。 */
export function ApiCaseStats({ cases, apiCount }: { cases: TestCase[]; apiCount: number }) {
  const covered = new Set(cases.map((item) => (item.relatedApi || "").trim())).size;
  return (
    <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
      <Stat label="接口用例" value={cases.length} tip="口径：当前项目的 API 测试用例总数（不含已归档）。" />
      <Stat label="覆盖接口" value={`${covered}/${apiCount}`} tip="口径：至少有一条 API 用例的接口数 ÷ 接口台账总数。" />
      <Stat label="自检通过" value={cases.filter((item) => item.lastRun?.verdict === "通过").length}
        tip="口径：最近一次执行结论为「通过」的用例数。" />
      <Stat label="P0 用例" value={cases.filter((item) => item.priority === "P0").length}
        tip="口径：优先级为 P0 的 API 用例数。" />
    </div>
  );
}
