import { useState } from "react";
import { knowledgeApi } from "@/api";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { confirmDelete } from "@/lib/confirm";
import { Btn, Card, Empty, Field, Input, Modal, Select, Stat, Table, Tag } from "@/components/ui";
import type { EvalQuestion, EvalRun, EvalSet } from "@/api/types";

/** 知识库评测集（批次 6）：题目管理 + 召回评测运行 + 相对上次变化 */
export function EvalSetPanel({ kbs }: { kbs: { id: string; name: string }[] }) {
  const { data: sets, reload } = useAsync(() => knowledgeApi.evalsets(), [], [] as EvalSet[]);
  const { toast } = useApp();
  const [active, setActive] = useState<EvalSet | null>(null);
  const [createOpen, setCreateOpen] = useState(false);
  const [form, setForm] = useState({ name: "", kbId: "" });
  const [addOpen, setAddOpen] = useState(false);
  const [qForm, setQForm] = useState({ question: "", expectDoc: "", points: "" });
  const [importOpen, setImportOpen] = useState(false);
  const [importText, setImportText] = useState("");
  const [run, setRun] = useState<EvalRun | null>(null);
  const [running, setRunning] = useState(false);

  const { data: questions, reload: reloadQuestions } = useAsync(
    () => (active ? knowledgeApi.evalQuestions(active.id) : Promise.resolve([])),
    [active?.id],
    [] as EvalQuestion[],
  );

  const create = async () => {
    if (!form.name.trim()) { toast("请填写评测集名称"); return; }
    await knowledgeApi.createEvalset(form.name, form.kbId || undefined);
    setCreateOpen(false);
    setForm({ name: "", kbId: "" });
    reload();
    toast("评测集已创建");
  };

  const addQuestion = async () => {
    if (!active) return;
    if (!qForm.question.trim()) { toast("请填写问题"); return; }
    await knowledgeApi.addEvalQuestion(active.id, qForm);
    setAddOpen(false);
    setQForm({ question: "", expectDoc: "", points: "" });
    reloadQuestions();
    reload();
    toast("题目已添加");
  };

  const doImport = async () => {
    if (!active) return;
    const result = await knowledgeApi.importEvalQuestions(active.id, importText);
    setImportOpen(false);
    setImportText("");
    reloadQuestions();
    reload();
    toast(`已导入 ${result.added} 条${result.skipped ? `，跳过 ${result.skipped} 条` : ""}`);
  };

  const runEval = async () => {
    if (!active) return;
    setRunning(true);
    try {
      const result = await knowledgeApi.runEval(active.id);
      setRun(result);
      reload();
      toast(result.hitRate == null ? "评测完成（没有填写期望文档的题，命中率不适用）" : `命中率 ${(result.hitRate * 100).toFixed(0)}%`);
    } catch (e) {
      toast(e instanceof Error ? e.message : "评测失败");
    } finally {
      setRunning(false);
    }
  };

  if (!active) {
    return (
      <>
        <Card title="评测集" extra={<Btn size="sm" onClick={() => setCreateOpen(true)}>+ 新建评测集</Btn>}>
          {sets.length === 0 ? (
            <Empty
              title="还没有评测集"
              description="评测集是一组「问题 + 期望命中文档」的题目，用来量化知识库召回质量：改切片参数、换文档后跑一次，看命中率是升还是降。"
              actionText="新建评测集"
              onAction={() => setCreateOpen(true)}
            />
          ) : (
            <Table
              cols={["评测集", "题目数", "最近命中率", "最近运行", "操作"]}
              rows={sets.map((s) => [
                s.name,
                String(s.questionCount),
                s.lastRun?.hitRate != null ? `${(s.lastRun.hitRate * 100).toFixed(0)}%` : "—",
                s.lastRun?.at ?? "未运行",
              ])}
              actions={(i) => (
                <>
                  <Btn v="ghost" size="sm" onClick={() => { setActive(sets[i]); setRun(null); }}>打开</Btn>
                  <Btn v="danger" size="sm" onClick={async () => {
                    if (!confirmDelete(sets[i].name)) return;
                    await knowledgeApi.removeEvalset(sets[i].id);
                    reload();
                    toast("评测集已删除");
                  }}>删除</Btn>
                </>
              )}
            />
          )}
        </Card>

        <Modal open={createOpen} title="新建评测集" onClose={() => setCreateOpen(false)}
          footer={<><Btn v="ghost" onClick={() => setCreateOpen(false)}>取消</Btn><Btn onClick={() => void create()}>创建</Btn></>}>
          <div className="space-y-3">
            <Field label="名称"><Input className="w-full" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} autoFocus /></Field>
            <Field label="关联知识库（可选）">
              <Select className="w-full" value={form.kbId} onChange={(e) => setForm({ ...form, kbId: e.target.value })}
                opts={[{ label: "全部知识库", value: "" }, ...kbs.map((k) => ({ label: k.name, value: k.id }))]} />
            </Field>
          </div>
        </Modal>
      </>
    );
  }

  return (
    <div className="space-y-4">
      <Card
        title={`评测集 · ${active.name}`}
        extra={
          <div className="flex items-center gap-2">
            <Btn v="ghost" size="sm" onClick={() => { setActive(null); setRun(null); }}>返回列表</Btn>
            <Btn v="ghost" size="sm" onClick={() => setImportOpen(true)}>批量导入</Btn>
            <Btn v="ghost" size="sm" onClick={() => setAddOpen(true)}>+ 加题</Btn>
            <Btn size="sm" loading={running} onClick={() => void runEval()}>运行评测</Btn>
          </div>
        }
      >
        {questions.length === 0 ? (
          <Empty title="还没有题目" description="每行一题：问题 | 期望命中文档。填了期望文档的题才计入命中率。" actionText="+ 加题" onAction={() => setAddOpen(true)} />
        ) : (
          <Table
            cols={["问题", "期望文档", "答案要点", "操作"]}
            rows={questions.map((q: EvalQuestion) => [q.question, q.expectDoc || "（不参与命中率）", q.points.join("；") || "—"])}
            actions={(i) => (
              <Btn v="danger" size="sm" onClick={async () => {
                await knowledgeApi.removeEvalQuestion(questions[i].id);
                reloadQuestions();
                reload();
              }}>删除</Btn>
            )}
          />
        )}
      </Card>

      {run && (
        <Card title={`本次运行 · ${run.createdAt}`}>
          <div className="mb-3 grid grid-cols-4 gap-3">
            <Stat label="命中率" value={run.hitRate != null ? `${(run.hitRate * 100).toFixed(0)}%` : "—"}
              tip="口径：期望文档出现在 TopK 的题数 ÷ 填写了期望文档的题数；未填期望文档的题不计入分母。" />
            <Stat label="相对上次" value={run.hitDelta == null ? "—" : `${run.hitDelta >= 0 ? "+" : ""}${(run.hitDelta * 100).toFixed(0)}%`}
              tip="口径：本次命中率 − 上一次运行命中率；首次运行无对比基线。" />
            <Stat label="计分题数" value={`${run.scoredCount}/${run.totalCount}`} tip="口径：填写了期望文档的题数 / 题目总数。" />
            <Stat label="要点覆盖率" value={run.pointCoverage != null ? `${(run.pointCoverage * 100).toFixed(0)}%` : "—"}
              tip="口径：各题「TopK 文本命中要点条数 ÷ 要点条数」的均值；仅统计填写了答案要点的题。" />
          </div>
          <Table
            cols={["问题", "结果", "命中文档", "Top 文档", "耗时"]}
            rows={run.details.map((d) => [
              d.question,
              d.hit == null ? <Tag key="r" t="不参与统计" c="gray" dot={false} /> : <Tag key="r" t={d.hit ? "命中" : "未命中"} c={d.hit ? "green" : "red"} dot={false} />,
              d.expectDoc || "—",
              d.topDocs.slice(0, 2).join("、") || "（无结果）",
              `${d.costMs}ms`,
            ])}
          />
        </Card>
      )}

      <Modal open={addOpen} title="添加题目" onClose={() => setAddOpen(false)}
        footer={<><Btn v="ghost" onClick={() => setAddOpen(false)}>取消</Btn><Btn onClick={() => void addQuestion()}>添加</Btn></>}>
        <div className="space-y-3">
          <Field label="问题"><Input className="w-full" value={qForm.question} onChange={(e) => setQForm({ ...qForm, question: e.target.value })} autoFocus /></Field>
          <Field label="期望命中文档" hint="留空则该题不参与命中率统计"><Input className="w-full" value={qForm.expectDoc} onChange={(e) => setQForm({ ...qForm, expectDoc: e.target.value })} /></Field>
          <Field label="答案要点" hint="用「；」分隔，用于计算要点覆盖率（可选）"><Input className="w-full" value={qForm.points} onChange={(e) => setQForm({ ...qForm, points: e.target.value })} /></Field>
        </div>
      </Modal>

      <Modal open={importOpen} title="批量导入题目" onClose={() => setImportOpen(false)}
        footer={<><Btn v="ghost" onClick={() => setImportOpen(false)}>取消</Btn><Btn onClick={() => void doImport()}>导入</Btn></>}>
        <Field label="题目" hint="每行一题，格式：问题 | 期望文档（期望文档可省略）">
          <textarea className="h-48 w-full rounded-lg border border-line p-2 font-mono text-[12px]"
            value={importText} onChange={(e) => setImportText(e.target.value)}
            placeholder={"优惠券如何叠加 | 优惠券叠加规则.docx\n会员积分能否抵扣运费"} />
        </Field>
      </Modal>
    </div>
  );
}
