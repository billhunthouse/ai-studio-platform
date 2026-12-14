import { Link } from "react-router-dom";
import { useApp } from "@/store/app";
import { useMemo, useState } from "react";
import { agentsApi } from "@/api";
import type { BuiltinSkill } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { Btn, Card, Empty, Input, Modal, Tag } from "@/components/ui";
import { cx } from "@/lib/cx";

const CATEGORY_LABEL: Record<string, string> = {
  requirement: "需求分析",
  design: "产品设计",
  architecture: "架构设计",
  "test-analysis": "测试分析",
  "case-gen": "用例生成",
  automation: "自动化",
  diagnosis: "执行诊断",
  eval: "AI 评测",
  governance: "质量治理",
};

const SEVERITY_CN: Record<string, string> = { blocker: "阻断", major: "中危", minor: "低危", suggest: "建议" };
const SEVERITY_TONE: Record<string, "red" | "amber" | "gray"> = { blocker: "red", major: "amber", minor: "gray" };

export function BuiltinSkills() {
  const { projectId } = useApp();
  const { data } = useAsync(() => agentsApi.builtinSkills(), [], [] as BuiltinSkill[]);
  const [cat, setCat] = useState<string>("全部");
  const [query, setQuery] = useState("");
  const [detail, setDetail] = useState<BuiltinSkill | null>(null);

  const categories = useMemo(() => ["全部", ...Object.keys(CATEGORY_LABEL)], []);
  const list = data.filter((s) => (cat === "全部" || s.category === cat || (cat === "test-analysis" && s.id === "case-suite-generation")) && (!query || s.name.includes(query) || s.id.includes(query) || s.description.includes(query)));

  return (
    <div>
      <div className="flex gap-2 mb-4">
        {categories.map((c) => (
          <button key={c} onClick={() => setCat(c)} className={cx("px-3 h-7 rounded-full text-xs border", cat === c ? "bg-brand-500 text-white border-brand-500" : "bg-white border-ink-300")}>
            {c === "全部" ? "全部" : CATEGORY_LABEL[c]}
          </button>
        ))}
        <div className="flex-1" />
        <Input placeholder="搜索内置 Skills" value={query} onChange={(e) => setQuery(e.target.value)} />
      </div>

      {list.length === 0 ? (
        <Card><Empty text="没有匹配的内置 Skills" /></Card>
      ) : (
        <div className="grid grid-cols-3 gap-4">
          {list.map((skill) => (
            <Card key={skill.id}>
              <div className="flex items-center justify-between">
                <div className="font-medium text-sm">{skill.name}</div>
                <Tag t={`v${skill.version ?? "1.0.0"}`} c="gray" />
              </div>
              <div className="text-[11px] text-ink-500 mt-1 font-mono">{skill.id}</div>
              <div className="text-xs text-ink-500 mt-1.5 h-8 leading-relaxed">{skill.description}</div>
              <div className="flex justify-between items-center mt-3">
                <div className="flex items-center gap-2 text-[11px] text-ink-500">
                  <Tag t={CATEGORY_LABEL[skill.category] ?? skill.category} c="blue" />
                  <span>{skill.rules?.length ?? 0} 规则 · {skill.tools?.length ?? 0} 工具</span>
                </div>
                {skill.id === "case-suite-generation" && projectId && <Link className="text-xs text-brand-600" to={`/project/${projectId}/quality?skill=${skill.id}`}>在项目中运行</Link>}
                <Btn v="ghost" onClick={() => setDetail(skill)}>详情</Btn>
              </div>
            </Card>
          ))}
        </div>
      )}

      <Modal open={!!detail} title={detail ? `${detail.name}` : ""} onClose={() => setDetail(null)} width="max-w-3xl">
        {detail && (
          <div className="text-xs space-y-4">
            <p className="text-ink-600 leading-relaxed">{detail.description}</p>
            <div className="flex items-center gap-2">
              <Tag t={CATEGORY_LABEL[detail.category] ?? detail.category} c="blue" />
              <Tag t={`v${detail.version ?? "1.0.0"}`} c="gray" />
              <span className="font-mono text-[11px] text-ink-400">{detail.id}</span>
            </div>

            {detail.rules && detail.rules.length > 0 && (
              <div>
                <div className="font-medium text-ink-700 mb-2">专业规则</div>
                <table className="w-full text-xs">
                  <thead><tr className="bg-ink-50 text-ink-500 text-left"><th className="px-2 py-1.5">ID</th><th className="px-2 py-1.5">规则</th><th className="px-2 py-1.5">严重度</th><th className="px-2 py-1.5">实现</th></tr></thead>
                  <tbody>
                    {detail.rules.map((r, i) => (
                      <tr key={i} className="border-t border-ink-100">
                        <td className="px-2 py-1.5 font-mono text-ink-400">{r.ruleId}</td>
                        <td className="px-2 py-1.5 text-ink-700">{r.name}</td>
                        <td className="px-2 py-1.5"><Tag t={SEVERITY_CN[r.severity ?? ""] ?? r.severity ?? "-"} c={SEVERITY_TONE[r.severity ?? ""] ?? "gray"} /></td>
                        <td className="px-2 py-1.5 text-ink-500">{r.implementation?.type === "engine" ? "规则引擎" : "AI 语义"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            <div className="grid grid-cols-2 gap-4">
              {detail.examples?.positive && detail.examples.positive.length > 0 && (
                <div>
                  <div className="font-medium text-ink-700 mb-1.5">正例</div>
                  <div className="space-y-1.5">
                    {detail.examples.positive.map((e, i) => <div key={i} className="bg-emerald-50 text-emerald-700 rounded p-2 text-[11px]">{JSON.stringify(e)}</div>)}
                  </div>
                </div>
              )}
              {detail.examples?.negative && detail.examples.negative.length > 0 && (
                <div>
                  <div className="font-medium text-ink-700 mb-1.5">反例</div>
                  <div className="space-y-1.5">
                    {detail.examples.negative.map((e, i) => <div key={i} className="bg-rose-50 text-rose-700 rounded p-2 text-[11px]">{JSON.stringify(e)}</div>)}
                  </div>
                </div>
              )}
            </div>

            {detail.quality_checks && detail.quality_checks.length > 0 && (
              <div>
                <div className="font-medium text-ink-700 mb-1.5">质量检查</div>
                <ul className="space-y-1">
                  {detail.quality_checks.map((q, i) => <li key={i} className="text-ink-600 flex gap-1.5"><span className="text-brand-500">•</span>{q}</li>)}
                </ul>
              </div>
            )}

            {detail.sample_tasks && detail.sample_tasks.length > 0 && (
              <div>
                <div className="font-medium text-ink-700 mb-1.5">示例任务</div>
                <div className="flex flex-wrap gap-1.5">
                  {detail.sample_tasks.map((t, i) => <span key={i} className="px-2 py-0.5 rounded bg-ink-100 text-ink-600 text-[11px]">{t}</span>)}
                </div>
              </div>
            )}

            {detail.skill_md && (
              <div>
                <div className="font-medium text-ink-700 mb-1">SKILL.md</div>
                <pre className="bg-slate-900 text-emerald-300 rounded p-3 text-[11px] max-h-64 overflow-auto whitespace-pre-wrap">{detail.skill_md}</pre>
              </div>
            )}
          </div>
        )}
      </Modal>
    </div>
  );
}
