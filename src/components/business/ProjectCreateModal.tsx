import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { projectsApi } from "@/api";
import { useApp } from "@/store/app";
import { Btn, Field, Input, Modal, Select, Textarea } from "@/components/ui";

interface RepoRow {
  name: string;
  url: string;
  branch: string;
  role: "backend" | "frontend" | "other";
  system: string;
}

const EMPTY_ROW: RepoRow = { name: "", url: "", branch: "main", role: "backend", system: "" };

interface Props {
  open: boolean;
  onClose: () => void;
}

/**
 * 新建项目空间（全局入口）：一个项目可关联多个代码仓库——
 * 微服务架构下上下游各自一个工程，前后端分离时前端工程单独登记并标注角色。
 * 创建者自动成为该项目管理员；创建成功后切换到新项目。
 */
export function ProjectCreateModal({ open, onClose }: Props) {
  const { refreshProjects, setProjectId, toast } = useApp();
  const navigate = useNavigate();
  const [form, setForm] = useState({ name: "", description: "" });
  const [repos, setRepos] = useState<RepoRow[]>([{ ...EMPTY_ROW }]);
  const [busy, setBusy] = useState(false);

  const reset = () => {
    setForm({ name: "", description: "" });
    setRepos([{ ...EMPTY_ROW }]);
  };

  const update = (index: number, patch: Partial<RepoRow>) =>
    setRepos((rows) => rows.map((row, i) => (i === index ? { ...row, ...patch } : row)));

  const create = async () => {
    if (!form.name.trim()) { toast("请填写项目名称"); return; }
    const filled = repos.filter((r) => r.name.trim() || r.url.trim());
    const missing = filled.find((r) => !r.name.trim() || !r.url.trim());
    if (missing) { toast("仓库名称与地址需成对填写"); return; }
    const names = filled.map((r) => r.name.trim());
    if (new Set(names).size !== names.length) { toast("仓库名称不能重复"); return; }

    setBusy(true);
    try {
      const project = await projectsApi.create(
        form.name.trim(), form.description,
        filled.find((r) => r.role === "backend")?.url.trim() ?? "",
        filled.map((r) => ({
          name: r.name.trim(), url: r.url.trim(), branch: r.branch.trim() || "main",
          role: r.role, system: r.system.trim() || r.name.trim(),
        })),
      );
      await refreshProjects();
      setProjectId(project.id);
      reset();
      onClose();
      navigate(`/project/${project.id}/${filled.length ? "repos" : "overview"}`);
      toast(filled.length
        ? `项目空间「${project.name}」已创建，共登记 ${filled.length} 个仓库——请到「仓库接入」执行克隆`
        : `项目空间「${project.name}」已创建`);
    } catch (err) {
      toast(err instanceof Error ? err.message : "创建失败");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal
      open={open}
      title="新建项目空间"
      onClose={() => { onClose(); reset(); }}
      footer={<>
        <Btn v="ghost" onClick={() => { onClose(); reset(); }}>取消</Btn>
        <Btn onClick={() => void create()} disabled={busy}>{busy ? "创建中…" : "创建"}</Btn>
      </>}
    >
      <div className="space-y-3">
        <Field label="项目名称">
          <Input className="w-full" value={form.name} autoFocus placeholder="例如：电商核心系统"
            onChange={(e) => setForm({ ...form, name: e.target.value })} />
        </Field>
        <Field label="项目描述">
          <Textarea className="w-full h-16" value={form.description}
            onChange={(e) => setForm({ ...form, description: e.target.value })} />
        </Field>

        <div className="rounded-lg border border-ink-100 p-2.5">
          <div className="mb-2 flex items-center justify-between">
            <span className="text-[11px] font-medium text-ink-600">代码仓库（可多个：微服务上下游 / 前后端工程）</span>
            <Btn v="ghost" size="sm" onClick={() => setRepos((rows) => [...rows, { ...EMPTY_ROW }])}>+ 添加仓库</Btn>
          </div>
          <div className="space-y-2">
            {repos.map((row, index) => (
              <div key={index} className="rounded border border-ink-100 p-2">
                <div className="flex gap-1.5">
                  <Input className="w-32" value={row.name} placeholder="仓库/系统名"
                    onChange={(e) => update(index, { name: e.target.value })} />
                  <Select className="w-28" opts={["backend", "frontend", "other"]} value={row.role}
                    onChange={(e) => update(index, { role: e.target.value as RepoRow["role"] })} />
                  <Input className="w-24" value={row.branch} placeholder="分支"
                    onChange={(e) => update(index, { branch: e.target.value })} />
                  {repos.length > 1 && (
                    <Btn v="danger" onClick={() => setRepos((rows) => rows.filter((_, i) => i !== index))}>删</Btn>
                  )}
                </div>
                <Input className="mt-1.5 w-full font-mono text-[11px]" value={row.url}
                  placeholder="https://git.example.com/team/repo.git 或 git@host:team/repo.git 或 /Users/me/repo"
                  onChange={(e) => update(index, { url: e.target.value })} />
              </div>
            ))}
          </div>
          <p className="mt-2 text-[10px] text-ink-400">
            角色说明：backend 后端服务（生成调用图、参与上下游联动）；frontend 前端工程（扫描接口引用，参与前后端联动）。
            创建后需在「仓库接入」逐个克隆。
          </p>
        </div>

        <p className="text-[10px] text-ink-400">
          创建后你将成为该项目管理员。也可以先不填仓库，之后再在「仓库接入」中添加。
        </p>
      </div>
    </Modal>
  );
}