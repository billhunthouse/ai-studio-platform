import { useState } from "react";
import { Link } from "react-router-dom";
import type { CommerceDemo } from "@/api/quality";
import { Btn, Card, Stat, Table, Tag } from "@/components/ui";
import { Code, errorClass, errorText, type QualityProps } from "./shared";

const CAPABILITIES = [
  { title: "需求分析与完整性评分", skill: "requirements-review", label: "已有评分，补充口径", text: "完整性 30% · 歧义 25% · 业务规则 25% · 验收标准 20%。展示初评分、证据和未执行的语义规则。" },
  { title: "影响范围 AI 用例生成", skill: "impact-case-generation", label: "新增组合 Skill", text: "复用测试范围、等价类、边界值、判定表、正反向和用例生成，按功能、流程、API 输出可追溯用例与覆盖矩阵。" },
  { title: "代码变更影响分析", link: "trace/impact", label: "已有独立能力", text: "在变更影响页选择已登记仓库和真实 diff，输出受影响接口与回归建议；不把方法名当作业务事实。" },
  { title: "自动化脚本生成与维护", skill: "automation-lifecycle", label: "新增组合 Skill", text: "复用 API/UI 脚本生成和代码评审；草稿、复核、隔离执行、验证及变更失效分别记录。" },
  { title: "缺陷创建", skill: "defect-draft", label: "新增质量入口", text: "复用缺陷服务创建待确认草稿。人工确认级别与归属后才转正，不自动推送外部系统。" },
  { title: "缺陷智能分析", skill: "defect-intelligence", label: "新增组合 Skill", text: "组合失败分类、基线差异与同期变更；保留未确认根因和下一条取证建议。" },
];

export function QualityBusiness({ pid, api, workspace, catalog, refresh }: QualityProps) {
  const [result, setResult] = useState<CommerceDemo>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const registered = new Set(catalog.skills.map(item => item.id));

  async function verify() {
    setBusy(true); setError("");
    try {
      setResult(await api.commerceDemo());
      await refresh();
    } catch (cause) { setError(errorText(cause)); }
    finally { setBusy(false); }
  }

  return <div className="space-y-4">
    <Card title="六类 Skills · 从需求到缺陷的可追溯闭环" extra={<Link className="text-xs text-brand-600" to={`/project/${pid}/quality/skills`}>查看全部契约</Link>}>
      <p className="mb-4 text-xs text-ink-500">已集成能力直接复用，不重复建设；组合 Skill 负责串联输入输出。生成、分析、执行和人工审批是不同状态，不相互冒充。</p>
      <div className="grid gap-3 lg:grid-cols-2 2xl:grid-cols-3">
        {CAPABILITIES.map((item, index) => <section key={item.title} className="rounded-lg border border-line p-4">
          <div className="flex items-start justify-between gap-2"><h3 className="text-sm font-semibold">{index + 1}. {item.title}</h3><Tag t={item.label} c="blue" dot={false} /></div>
          <p className="mt-3 min-h-16 text-xs leading-5 text-ink-600">{item.text}</p>
          <div className="mt-3 flex items-center gap-3 text-xs">
            {item.skill && <><Tag t={registered.has(item.skill) ? "已注册" : "未注册"} c={registered.has(item.skill) ? "green" : "red"} dot={false} />
              <Link className="text-brand-600" to={`/project/${pid}/quality?skill=${item.skill}`}>运行 Skill</Link></>}
            {item.link && <Link className="text-brand-600" to={`/project/${pid}/${item.link}`}>打开影响分析</Link>}
            {item.skill === "defect-draft" && <Link className="text-brand-600" to={`/project/${pid}/tasks/defects`}>管理草稿</Link>}
          </div>
        </section>)}
      </div>
    </Card>

    <Card title="下单 → 付款 · 隔离验证" extra={<Btn loading={busy} disabled={!workspace.canEdit} onClick={verify}>运行合成场景</Btn>}>
      <p className="text-xs text-ink-600">固定使用合成订单 <code>ORD-SYNTH-001</code>（128.50 元）和本地支付替身，注入“支付已接受但订单未同步”故障。不会发起真实支付、访问外部业务系统或自动创建正式缺陷。</p>
      {!workspace.canEdit && <p className="mt-2 text-xs text-ink-500">当前角色可查看说明，运行需要开发者或管理员权限。</p>}
      {error && <p role="alert" className={`mt-3 ${errorClass}`}>{error}</p>}
      {result && <div className="mt-4 space-y-4">
        <div className="grid gap-3 sm:grid-cols-4">
          <Stat label="需求规则初评分" value={`${result.score.score} / 100`} />
          <Stat label="生成待评审用例" value={result.cases.length} />
          <Stat label="合成执行" value={result.execution.passed ? "通过" : "发现失败"} />
          <Stat label="缺陷状态" value={result.draft.status} />
        </div>
        <p className="text-xs text-ink-600">
          用例分布：功能 {result.cases.filter(item => item.kind === "功能").length} · 流程 {result.cases.filter(item => item.kind === "流程").length} · API {result.cases.filter(item => item.kind === "API").length} · 分析 {result.cases.filter(item => item.kind === "分析").length}
          <br />
          分析方法：{Array.from(new Set(result.cases.map(item => item.method))).join("、") || "impact-mapping"}
        </p>
        <p className="rounded-lg bg-amber-50 p-3 text-xs text-amber-800">{result.note} {result.codeImpact.note}</p>
        <div className="grid gap-4 xl:grid-cols-2">
          <section><div className="mb-2 flex justify-between"><h3 className="text-sm font-medium">评分维度与合理性</h3>{result.runIds[0] && <Link className="text-xs text-brand-600" to={`/project/${pid}/quality/runs?run=${result.runIds[0]}`}>完整评审</Link>}</div>
            <Table cols={["维度", "权重", "初评分", "语义覆盖"]} rows={result.score.dimensions.map(row => [row.name, row.weight + "%", row.score, row.deferredRules.length ? `待补 ${row.deferredRules.length} 项` : "已覆盖"])} />
            <p className="mt-2 text-xs text-ink-500">{result.score.grade} · {result.score.verdict}；{result.score.label}；{result.score.formula}。{result.score.calibration.method}</p>
          </section>
          <section><div className="mb-2 flex justify-between"><h3 className="text-sm font-medium">影响范围用例</h3>{result.runIds[1] && <Link className="text-xs text-brand-600" to={`/project/${pid}/quality/runs?run=${result.runIds[1]}`}>查看覆盖矩阵</Link>}</div>
            <Table cols={["类别", "来源", "方法", "预期", "执行"]} rows={result.cases.map(row => [row.kind, row.source, row.method, row.expected, row.execution])} />
          </section>
          <section><h3 className="mb-2 text-sm font-medium">本地合成执行证据</h3>
            <Table cols={["检查点", "结果", "证据"]} rows={result.execution.checks.map(row => [row.id, <Tag t={row.passed ? "通过" : "失败"} c={row.passed ? "green" : "red"} dot={false} />, row.error || "状态与金额断言通过"])} />
            <p className="mt-2 text-xs text-ink-500">订单：{result.execution.order.id} · 金额：{result.execution.order.amount} 元 · 真实支付：否 · 注入故障：{result.execution.injectedFault}</p>
          </section>
          <section><div className="mb-2 flex justify-between"><h3 className="text-sm font-medium">缺陷草稿与智能分析</h3><Link className="text-xs text-brand-600" to={`/project/${pid}/tasks/defects`}>前往人工复核</Link></div>
            <dl className="space-y-2 rounded-lg border border-line p-3 text-xs"><div><dt className="text-ink-500">草稿</dt><dd>{result.draft.id} · {result.draft.title}</dd></div><div><dt className="text-ink-500">候选分类</dt><dd>{result.analysis.classification.candidates.join("、") || "待确认"}</dd></div><div><dt className="text-ink-500">根因</dt><dd>{result.analysis.rootCause === "unconfirmed" ? "未确认，需最小变更复现实验" : result.analysis.rootCause}</dd></div><div><dt className="text-ink-500">下一步</dt><dd>{result.analysis.nextEvidence}</dd></div></dl>
          </section>
        </div>
        <details><summary className="cursor-pointer text-xs font-medium">查看评分规则、脚本生命周期和全部运行 ID</summary><Code value={{ scoring: result.score.calibration, runIds: result.runIds, automationRun: result.runIds[2], analysisRun: result.runIds[3], draftRun: result.runIds[4] }} /></details>
      </div>}
    </Card>
  </div>;
}
