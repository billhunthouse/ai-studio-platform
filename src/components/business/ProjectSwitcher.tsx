import { useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { projectsApi } from "@/api";
import { useApp } from "@/store/app";
import { layerOf } from "@/config/menu";
import { Btn, Field, Input, Modal, Textarea } from "@/components/ui";
import { ProjectCreateModal } from "./ProjectCreateModal";

export function ProjectSwitcher() {
  const { projects, projectId, projectRole, isAdmin, setProjectId, refreshProjects, toast } = useApp();
  const navigate = useNavigate();
  const location = useLocation();
  const [open, setOpen] = useState(false);
  const [createOpen, setCreateOpen] = useState(false);
  const [form, setForm] = useState({ name: "", description: "", repoUrl: "", repoPath: "" });
  const [busy, setBusy] = useState(false);

  const current = projects.find((item) => item.id === projectId);
  const canEdit = isAdmin || projectRole === "管理员";

  const openEdit = () => {
    if (!current) return;
    setForm({ name: current.name, description: current.description, repoUrl: current.repoUrl ?? "", repoPath: current.repoPath ?? "" });
    setOpen(true);
  };

  const save = async () => {
    if (!current || !form.name.trim()) return;
    setBusy(true);
    try {
      await projectsApi.update(current.id, {
        name: form.name.trim(), description: form.description,
        repoUrl: form.repoUrl.trim(), repoPath: form.repoPath.trim(),
      });
      await refreshProjects();
      setOpen(false);
      toast("项目已更新");
    } catch (err) {
      toast(err instanceof Error ? err.message : "更新失败");
    } finally {
      setBusy(false);
    }
  };

  const create = async () => {
    if (!form.name.trim()) return;
    setBusy(true);
    try {
      const project = await projectsApi.create(form.name.trim(), form.description, form.repoUrl.trim());
      await refreshProjects();
      setProjectId(project.id);
      setCreateOpen(false);
      setForm({ name: "", description: "", repoUrl: "", repoPath: "" });
      navigate(`/project/${project.id}/overview`);
      toast("项目已创建");
    } catch (err) {
      toast(err instanceof Error ? err.message : "创建失败");
    } finally {
      setBusy(false);
    }
  };

  const archive = async () => {
    if (!current) return;
    if (!window.confirm(`确定归档「${current.name}」？归档后项目不再出现在列表中。`)) return;
    setBusy(true);
    try {
      await projectsApi.archive(current.id);
      await refreshProjects();
      setOpen(false);
      navigate("/dashboard");
      toast("项目已归档");
    } catch (err) {
      toast(err instanceof Error ? err.message : "归档失败");
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <label className="flex items-center gap-2 text-[11px] text-ink-400">
        <span className="hidden xl:inline">项目</span>
        <select
          value={projectId}
          aria-label="切换项目"
          onChange={(e) => {
            const next = e.target.value;
            if (!projects.some((p) => p.id === next)) return;
            setProjectId(next);
            if (layerOf(location.pathname) === "project") navigate(`/project/${next}/overview`);
          }}
          className="h-8 max-w-44 rounded-lg border border-white/10 bg-white/5 px-2.5 text-[12px] text-white outline-none transition-colors hover:border-white/20 focus:border-brand-400 focus:ring-4 focus:ring-brand-500/20"
        >
          {projects.length === 0 && <option value="" className="bg-ink-900">暂无项目</option>}
          {projects.map((p) => <option key={p.id} value={p.id} className="bg-ink-900 text-white">{p.name}</option>)}
        </select>
      </label>
      {canEdit && current && <button onClick={openEdit} className="text-[11px] text-ink-300 transition-colors hover:text-white">编辑</button>}
      <button onClick={() => setCreateOpen(true)} className="text-[11px] text-ink-300 transition-colors hover:text-white">+ 新建项目</button>

      <Modal open={open} title="编辑项目" onClose={() => setOpen(false)} footer={<><Btn v="ghost" onClick={() => setOpen(false)}>取消</Btn><Btn onClick={save} disabled={busy}>保存</Btn></>}>
        <div className="space-y-3">
          <Field label="项目名称"><Input className="w-full" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
          <Field label="代码仓库地址（可选）"><Input className="w-full" value={form.repoUrl} onChange={(e) => setForm({ ...form, repoUrl: e.target.value })} placeholder="https://git.example.com/team/repo.git 或 /Users/me/repo" /></Field>
          <Field label="本地仓库路径（可选）"><Input className="w-full" value={form.repoPath} onChange={(e) => setForm({ ...form, repoPath: e.target.value })} placeholder="/Users/me/repo/backend（变更影响分析直接使用）" /></Field>
          <Field label="项目描述"><Textarea className="w-full h-24" value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></Field>
          {isAdmin && <Btn v="danger" onClick={archive} disabled={busy}>归档项目</Btn>}
        </div>
      </Modal>

      <ProjectCreateModal open={createOpen} onClose={() => setCreateOpen(false)} />
    </>
  );
}
