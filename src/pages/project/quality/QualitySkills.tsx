import { useState } from "react";
import { Link } from "react-router-dom";
import type { QualityCatalog, QualitySkill } from "@/api/types";
import { DetailDrawer } from "@/components/business";
import { Btn, Card, Field, Table } from "@/components/ui";
import { Code, selectClass } from "./shared";

export function QualitySkills({ pid, catalog }: { pid: string; catalog: QualityCatalog }) {
  const [agent, setAgent] = useState("");
  const [detail, setDetail] = useState<QualitySkill>();
  const grouped = new Set(catalog.skills.flatMap(item => item.members ?? []));
  const available = catalog.skills.filter(item => !grouped.has(item.id));
  const skills = available.filter(item => !agent || item.agent === agent);
  return <>
    <Card title={skills.length + " 个 Skills"}>
      <Field className="mb-4 max-w-xs" label="筛选专业 Agent">
        <select className={selectClass} value={agent} onChange={event => setAgent(event.target.value)}>
          <option value="">全部职责</option>
          {Object.entries(catalog.agents).filter(([id]) => available.some(item => item.agent === id)).map(([id, label]) => <option key={id} value={id}>{label}</option>)}
        </select>
      </Field>
      <Table cols={["Skill", "专业职责", "版本", "说明"]} rows={skills.map(item => [
        item.title, catalog.agents[item.agent], item.version, item.description,
      ])} actions={index => <Btn v="ghost" size="sm" onClick={() => setDetail(skills[index])}>查看契约</Btn>} />
    </Card>
    <DetailDrawer open={!!detail} title={detail?.title ?? ""} onClose={() => setDetail(undefined)} fields={detail ? [
      { label: "Skill", value: detail.id }, { label: "版本", value: detail.version },
      { label: "工具", value: detail.tool },
    ] : []}>
      {detail && <div className="space-y-3">
        <Link className="inline-block text-sm font-medium text-brand-600" to={"/project/" + pid + "/quality?skill=" + encodeURIComponent(detail.id)}>在工作台运行</Link>
        <details className="space-y-2"><summary className="cursor-pointer text-sm font-medium">专业规则与质量检查</summary>
          <ul className="list-disc pl-6 text-xs">{detail.checks.map(check => <li key={check}>{check}</li>)}</ul><Code value={detail.guide} />
        </details>
        <details className="space-y-2"><summary className="cursor-pointer text-sm font-medium">输入 Schema</summary><Code value={detail.schema} /></details>
        <details className="space-y-2"><summary className="cursor-pointer text-sm font-medium">输出 Schema</summary><Code value={catalog.outputSchema} /></details>
        <details className="space-y-2"><summary className="cursor-pointer text-sm font-medium">示例任务与正反例</summary><Code value={detail.examples} /></details>
      </div>}
    </DetailDrawer>
  </>;
}
