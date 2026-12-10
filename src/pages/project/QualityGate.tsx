import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { qualityApi } from "@/api";
import { Btn, Card, Stat, Tag } from "@/components/ui";
import { Link } from "react-router-dom";

/** 质量门禁（批次 4）：CI 用 X-Api-Key 拉取本项目质量数据。结果为回归范围线索，不直接作为门禁阻断。 */
export function QualityGate() {
  const { projectId } = useApp();
  const { data: gate, loading } = useAsync(() => qualityApi.gate(), [projectId], null);

  const curl = `curl -H "X-Api-Key: <你的API Key>" -H "X-Project-Id: ${projectId}" \\
  ${window.location.origin.replace(":8443", ":8000")}/api/v1/quality-gate`;
  const action = `- name: 质量门禁
  run: |
    PASS_RATE=$(curl -s -H "X-Api-Key: \${{ secrets.AI_TEST_API_KEY }}" -H "X-Project-Id: ${projectId}" \\
      <平台地址>/api/v1/quality-gate | jq -r '.data.passRate // 0')
    echo "最近通过率: $PASS_RATE"; # 阈值由项目自配，例如要求 >= 0.95 时在此比较并 exit 1`;

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-4 gap-4">
        <Stat label="最近通过率" value={loading ? "…" : gate?.passRate != null ? `${(gate.passRate * 100).toFixed(1)}%` : "—"}
          tip="口径：最近一次执行报告的 通过条数 ÷ 执行总条数（跳过不计）。说明：取最近一次执行，趋势见执行报告页。" />
        <Stat label="最近执行" value={gate ? `${gate.passed}/${gate.total}` : "—"} hint={gate?.lastExecutedAt ?? "暂无执行记录"}
          tip="口径：最近一次执行报告的通过与总条数及执行时间。" />
        <Stat label="未关闭缺陷" value={gate?.openDefects ?? "—"}
          tip="口径：状态为 新建/已确认/修复中/待回归 的正式缺陷总数（草稿不计入）。" />
        <Stat label="未关闭 P0/P1" value={gate?.openP0P1 ?? "—"}
          tip="口径：未关闭且级别为 P0/P1 的缺陷数。说明：门禁场景建议重点关注此值。" />
      </div>

      <Card title="门禁接口" extra={<Tag t="只读 GET" c="green" dot={false} />}>
        <div className="space-y-3 text-[12px]">
          <div className="text-ink-600">CI 使用个人中心签发的 API Key 调用，请求头 <code className="rounded bg-ink-100 px-1">X-Api-Key</code> 与 <code className="rounded bg-ink-100 px-1">X-Project-Id</code>。</div>
          <div>
            <div className="mb-1 text-[11px] font-medium text-ink-500">curl 示例</div>
            <pre className="overflow-x-auto rounded-lg bg-ink-950 p-3 font-mono text-[11px] leading-5 text-ink-100">{curl}</pre>
          </div>
          <div>
            <div className="mb-1 text-[11px] font-medium text-ink-500">GitHub Actions 示例</div>
            <pre className="overflow-x-auto rounded-lg bg-ink-950 p-3 font-mono text-[11px] leading-5 text-ink-100">{action}</pre>
          </div>
          <div className="text-[11px] text-ink-500">
            没有 Key？到 <Link className="text-brand-600 hover:underline" to="/profile/keys">个人中心 → API Key</Link> 创建（Key 仅支持只读访问）。
          </div>
        </div>
      </Card>

      <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-[12px] leading-5 text-amber-800">
        <span className="font-medium">口径说明：</span>{gate?.disclaimer ?? "结果为回归范围线索，不直接作为门禁阻断；阻断阈值由项目自行在 CI 中配置。"}
      </div>
    </div>
  );
}
