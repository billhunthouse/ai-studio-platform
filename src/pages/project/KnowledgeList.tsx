import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { knowledgeApi } from "@/api";
import type { KnowledgeBase } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp, useTasks } from "@/store/app";
import { confirmDelete } from "@/lib/confirm";
import { Btn, Card, Empty, Field, Input, Modal, Select, Stat, Tag, Textarea } from "@/components/ui";

export function KnowledgeList() {
  const { projectId, toast, isAdmin, projectRole } = useApp();
  const { data, setData, reload } = useAsync(() => knowledgeApi.list(), [projectId], [] as KnowledgeBase[]);
  const canEdit = isAdmin || projectRole === "管理员" || projectRole === "开发者";
  const tasks = useTasks();
  const indexTasks = tasks.filter(t => t.projectId === projectId && t.kind === "knowledge-index");
  const indexState = indexTasks.map(t => t.id + t.runtime?.status).join("|");
  useEffect(reload, [indexState, reload]);
  const [indexBusy, setIndexBusy] = useState("");
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({ name: "", description: "", embedding: "qwen3-embedding:0.6b" });

  const create = async () => {
    if (!form.name.trim()) { toast("请输入知识库名称"); return; }
    const kb = await knowledgeApi.create(form);
    setData([kb, ...data]);
    setOpen(false);
    setForm({ name: "", description: "", embedding: "qwen3-embedding:0.6b" });
    toast("知识库已创建");
  };

  const remove = async (id: string) => {
    const target = data.find((x) => x.id === id);
    if (!confirmDelete(target?.name ?? id)) return;
    await knowledgeApi.remove(id);
    setData(data.filter((k) => k.id !== id));
    toast("知识库已删除");
  };

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Stat label="知识库" value={data.length} />
        <Stat label="文档总数" value={data.reduce((n, k) => n + k.docs, 0)} />
        <Stat label="切片总数" value={data.reduce((n, k) => n + k.chunks, 0)} />
        <Stat label="已建向量索引" value={data.filter(k => k.vectorStatus === "indexed").length} />
      </div>

      <div className="flex justify-end gap-2"><Btn v="ghost" onClick={() => navigate(`/project/${projectId}/tasks`)}>查看索引任务</Btn><Btn disabled={!canEdit} onClick={() => setOpen(true)}>+ 新建知识库</Btn></div>

      <div className="flex items-center gap-4 rounded-lg border border-brand-200 bg-gradient-to-r from-blue-50 to-indigo-50 px-5 py-4">
        <div className="grid h-10 w-10 shrink-0 place-items-center rounded-lg bg-brand-500 text-xs font-semibold text-white">Wiki</div>
        <div className="min-w-0">
          <div className="text-sm font-semibold text-ink-900">LLM-wiki 学习中心</div>
          <div className="mt-0.5 text-xs text-ink-600">13 节课程 + 6 篇笔记，从需求、页面、接口、代码到数据表建立系统地图。</div>
        </div>
        <div className="flex-1" />
        <Btn onClick={() => navigate(`/project/${projectId}/knowledge/learning`)}>进入学习中心</Btn>
      </div>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        {data.length === 0 && (
          <div className="xl:col-span-2">
            <Card>
              <Empty
                title="还没有知识库"
                description="这里是项目知识库，需求文档、接口说明、历史用例都可以沉淀在这里，供 AI 生成用例与 AI 助手检索。第一步：新建一个知识库，然后上传文档。"
                actionText="新建知识库"
                onAction={() => setOpen(true)}
              />
            </Card>
          </div>
        )}
        {data.map((k) => (
          <Card key={k.id} title={k.name} extra={<Tag t={k.status} />}>
            <div className="text-xs text-ink-500 h-8">{k.description}</div>
            <div className="grid grid-cols-3 gap-2 mt-2 text-xs">
              <div className="bg-ink-50 rounded p-2"><div className="text-[11px] text-ink-500">文档</div>{k.docs}</div>
              <div className="bg-ink-50 rounded p-2"><div className="text-[11px] text-ink-500">切片</div>{k.chunks.toLocaleString()}</div>
              <div className="bg-ink-50 rounded p-2"><div className="text-[11px] text-ink-500">嵌入模型</div><div className="truncate">{k.vectorStatus === "indexed" ? k.embeddingModel : "尚未建立向量索引"}</div></div>
            </div>
            <p className="mt-3 text-xs text-ink-600" role="status">{indexTasks.find(t => t.runtime?.kbId === k.id)?.result ?? "索引由独立 Worker 执行，全部完成后发布"}</p>
            <div className="flex flex-wrap gap-2 justify-between items-center mt-3 pt-3 border-t border-ink-100">
              <span className="text-[11px] text-ink-500">更新于 {k.updatedAt}</span>
              <div className="flex flex-wrap gap-1">
                <Btn v="secondary" disabled={!canEdit || indexBusy === k.id || indexTasks.some(t => t.runtime?.kbId === k.id && t.status === "进行中")} onClick={async () => {
                  setIndexBusy(k.id);
                  try { const task = await knowledgeApi.index(k.id); toast(`索引任务已入队：${task.id}，可在任务中心查看进度或取消`); }
                  catch (e) { toast(e instanceof Error ? e.message : "索引提交失败"); }
                  finally { setIndexBusy(""); }
                }}>建立向量索引</Btn>
                <Btn v="ghost" onClick={() => navigate(`/project/${projectId}/knowledge/documents?kb=${k.id}`)}>文档管理</Btn>
                <Btn v="ghost" onClick={() => navigate(`/project/${projectId}/knowledge/recall?kb=${k.id}`)}>召回测试</Btn>
                <Btn v="danger" disabled={!canEdit} onClick={() => remove(k.id)}>删除</Btn>
              </div>
            </div>
          </Card>
        ))}
      </div>

      <Modal open={open} title="新建知识库" onClose={() => setOpen(false)} footer={<><Btn v="ghost" onClick={() => setOpen(false)}>取消</Btn><Btn onClick={create}>创建</Btn></>}>
        <div className="space-y-3">
          <Field label="名称"><Input className="w-full" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} autoFocus /></Field>
          <Field label="描述"><Textarea className="w-full h-20" value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></Field>
          <Field label="嵌入模型"><Select opts={["qwen3-embedding:0.6b"]} className="w-full" value={form.embedding} onChange={(e) => setForm({ ...form, embedding: e.target.value })} /></Field>
        </div>
      </Modal>
    </div>
  );
}
