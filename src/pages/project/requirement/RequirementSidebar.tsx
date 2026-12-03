import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { requirementsApi } from "@/api";
import type { Requirement } from "@/api/types";
import { downloadBlob } from "@/lib/download";
import { useApp } from "@/store/app";
import { Btn, Card, Field, Icon, Input, Modal, Select, Tag, Textarea } from "@/components/ui";

/** 需求详情左栏：概要 + 四格信息 + 原始文档 + 子需求 + 编辑（自包含状态） */
export function RequirementSidebar({
  req,
  children,
  onSaved,
}: {
  req: Requirement;
  children: Requirement[];
  onSaved: (next: Requirement) => void;
}) {
  const { projectId, toast } = useApp();
  const navigate = useNavigate();
  const [editing, setEditing] = useState(false);
  const [preview, setPreview] = useState<{ filename: string; text: string } | null>(null);
  const [form, setForm] = useState({
    title: "", priority: "P1" as Requirement["priority"], owner: "", status: "", description: "",
  });

  const openEdit = () => {
    setForm({ title: req.title, priority: req.priority, owner: req.owner, status: req.status, description: req.description });
    setEditing(true);
  };

  const save = async () => {
    if (!form.title.trim()) { toast("请输入需求名称"); return; }
    try {
      onSaved(await requirementsApi.update(req.id, form));
      setEditing(false);
      toast("需求信息已保存");
    } catch (e) {
      toast(e instanceof Error ? e.message : "保存失败");
    }
  };

  const previewFile = async (fileId: string) => {
    try {
      setPreview(await requirementsApi.fileText(req.id, fileId));
    } catch (e) {
      toast(e instanceof Error ? e.message : "预览失败");
    }
  };

  const downloadFile = async (fileId: string, filename: string) => {
    try {
      downloadBlob(filename, await requirementsApi.downloadFile(req.id, fileId));
    } catch (e) {
      toast(e instanceof Error ? e.message : "下载失败");
    }
  };

  return (
    <Card className="h-fit" title="需求信息"
      extra={<Btn v="secondary" size="sm" onClick={openEdit}>编辑</Btn>}>
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-mono text-[11px] text-ink-400">{req.id}</span>
        <Tag t={req.status} />
      </div>
      <h2 className="mt-2 text-[16px] font-semibold leading-7 tracking-[-0.02em] text-ink-900">{req.title}</h2>

      {req.description && (
        <div className="mt-3 rounded-lg border border-line bg-ink-50/60 px-3 py-2.5">
          <div className="mb-1 text-[10px] font-medium text-ink-500">需求摘要</div>
          <pre className="whitespace-pre-wrap break-words font-sans text-[11px] leading-5 text-ink-700">
            {/* 挖掘需求的描述是模板化文案，只保留第一句事实 */}
            {(req.docName?.startsWith("代码挖掘")
              ? req.description.split("。")[0] + "。"
              : req.description.split("\n原始来源")[0])}
          </pre>
        </div>
      )}

      <dl className="mt-4 grid grid-cols-2 gap-x-4 gap-y-3 border-t border-ink-100 pt-4">
        <div>
          <dt className="text-[11px] text-ink-500">优先级</dt>
          <dd className="mt-1"><Tag t={req.priority} c={req.priority === "P0" ? "red" : "amber"} /></dd>
        </div>
        <div>
          <dt className="text-[11px] text-ink-500">状态</dt>
          <dd className="mt-1"><Tag t={req.status} c="green" /></dd>
        </div>
        <div>
          <dt className="text-[11px] text-ink-500">负责人</dt>
          <dd className="mt-1 text-[12px] font-medium text-ink-800">{req.owner || "-"}</dd>
        </div>
        <div>
          <dt className="text-[11px] text-ink-500">版本</dt>
          <dd className="mt-1 font-mono text-[12px] text-ink-800">{req.version}</dd>
        </div>
      </dl>

      {req.parentId && (
        <button onClick={() => navigate(`/project/${projectId}/requirements/${req.parentId}`)}
          className="mt-3 inline-flex items-center gap-1 text-[11px] font-medium text-brand-600 hover:text-brand-700">
          ← 返回主需求
        </button>
      )}

      {req.files && req.files.length > 0 && (
        <div className="mt-4 border-t border-ink-100 pt-4">
          <div className="mb-2 flex items-center justify-between">
            <div className="text-[11px] font-medium text-ink-500">原始需求文档</div>
            <span className="text-[10px] text-ink-400">{req.files.length} 个文件</span>
          </div>
          <div className="space-y-1">
            {req.files.map((file) => (
              <div key={file.id} className="group flex items-center gap-2 rounded-lg px-2 py-2 text-[11px] hover:bg-ink-50">
                <Icon name="folder" size={14} className="shrink-0 text-ink-400" />
                <span className="min-w-0 flex-1 truncate text-ink-600" title={file.filename}>{file.filename}</span>
                <button onClick={() => previewFile(file.id)} className="shrink-0 text-brand-600 hover:text-brand-700">预览</button>
                <button onClick={() => downloadFile(file.id, file.filename)} className="shrink-0 text-ink-500 hover:text-ink-800">下载</button>
              </div>
            ))}
          </div>
        </div>
      )}

      {children.length > 0 && (
        <div className="mt-4 border-t border-ink-100 pt-4">
          <div className="mb-2 flex items-center justify-between">
            <div className="text-[11px] font-medium text-ink-500">子需求</div>
            <span className="text-[10px] text-ink-400">{children.length} 项</span>
          </div>
          <div className="space-y-0.5">
            {children.map((child) => (
              <button key={child.id} onClick={() => navigate(`/project/${projectId}/requirements/${child.id}`)}
                className="flex w-full items-center justify-between gap-2 rounded-lg px-2 py-2 text-left text-[11px] text-ink-600 hover:bg-ink-50 hover:text-brand-600">
                <span className="min-w-0 flex-1 truncate">{child.title}</span>
                <Tag t={child.priority} />
              </button>
            ))}
          </div>
        </div>
      )}

      <Modal open={editing} title="编辑需求信息" onClose={() => setEditing(false)}
        footer={<><Btn v="ghost" onClick={() => setEditing(false)}>取消</Btn><Btn onClick={save}>保存</Btn></>}>
        <div className="space-y-3">
          <Field label="需求名称"><Input className="w-full" value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} /></Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="优先级"><Select opts={["P0", "P1", "P2"]} className="w-full" value={form.priority} onChange={(e) => setForm({ ...form, priority: e.target.value as Requirement["priority"] })} /></Field>
            <Field label="负责人"><Input className="w-full" value={form.owner} onChange={(e) => setForm({ ...form, owner: e.target.value })} /></Field>
            <Field label="状态"><Select opts={["待解析", "解析中", "已解析", "待评审", "已完成", "已驳回"]} className="w-full" value={form.status} onChange={(e) => setForm({ ...form, status: e.target.value })} /></Field>
          </div>
          <Field label="需求描述"><Textarea className="w-full h-32" value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></Field>
        </div>
      </Modal>

      {preview && (
        <Modal open title={`文档预览 · ${preview.filename}`} onClose={() => setPreview(null)} width="max-w-3xl">
          <pre className="max-h-[60vh] overflow-auto whitespace-pre-wrap text-[11px] leading-relaxed text-ink-700">{preview.text}</pre>
        </Modal>
      )}
    </Card>
  );
}
