import { useState } from "react";
import { reposApi, tasksApi } from "@/api";
import type { Repo } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { Btn, Card, Field, Input, Modal, Select, Stat, Table, Tag } from "@/components/ui";

const STATUS_COLOR: Record<string, "gray" | "amber" | "green" | "red"> = {
  未克隆: "gray", 克隆中: "amber", 已就绪: "green", 失败: "red",
};

/**
 * 仓库接入：平台托管 git 克隆 → 克隆完成后把本地路径绑定到项目。
 * 只读边界：只执行 clone/fetch/reset，不 push、不提交；克隆目录固定在平台托管目录。
 */
export function Repos() {
  const { toast, setDockOpen } = useApp();
  const { data: repos, reload } = useAsync(() => reposApi.list(), [], [] as Repo[]);
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({ name: "", url: "", branch: "main", role: "backend", system: "" });
  const [busy, setBusy] = useState<string | null>(null);

  const runTask = async (id: string, action: () => Promise<{ id: string }>, label: string) => {
    setBusy(id);
    setDockOpen(true);
    try {
      const task = await action();
      const final = await tasksApi.waitDone(task.id);
      if (final.status === "已完成") toast(`${label}完成：${final.result ?? ""}`);
      else toast(`${label}未完成：${final.result ?? final.status}`);
    } catch (err) {
      toast(err instanceof Error ? err.message : `${label}失败`);
    } finally {
      setBusy(null);
      reload();
    }
  };

  const create = async () => {
    if (!form.name.trim() || !form.url.trim()) { toast("请填写仓库名称与地址"); return; }
    try {
      await reposApi.create({
        name: form.name.trim(), url: form.url.trim(), branch: form.branch.trim() || "main",
        role: form.role as "backend" | "frontend" | "other", system: form.system.trim(),
      });
      setOpen(false);
      setForm({ name: "", url: "", branch: "main", role: "backend", system: "" });
      reload();
      toast("仓库已登记，点击「克隆」拉取到平台并绑定项目");
    } catch (err) {
      toast(err instanceof Error ? err.message : "登记失败");
    }
  };

  const remove = async (repo: Repo) => {
    if (!window.confirm(`移除仓库「${repo.name}」？克隆目录默认保留（删除记录不解绑项目路径）。`)) return;
    const removeFiles = window.confirm("是否同时删除本地克隆目录？\n确定=删除目录并解除项目绑定；取消=仅移除记录");
    try {
      await reposApi.remove(repo.id, removeFiles);
      reload();
      toast(removeFiles ? "仓库与本地目录已删除" : "仓库记录已移除");
    } catch (err) {
      toast(err instanceof Error ? err.message : "移除失败");
    }
  };

  const ready = repos.filter((r) => r.status === "已就绪").length;

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-4 gap-4">
        <Stat label="仓库总数" value={repos.length} />
        <Stat label="已就绪" value={ready} />
        <Stat label="克隆中" value={repos.filter((r) => r.status === "克隆中").length} />
        <Stat label="失败" value={repos.filter((r) => r.status === "失败").length} />
      </div>

      <Card
        title="仓库接入"
        extra={<Btn onClick={() => setOpen(true)}>接入仓库</Btn>}
      >
        <Table
          cols={["系统", "角色", "地址", "分支", "状态", "提交", "本地路径", "操作"]}
          rows={repos.map((r) => [
            <span key="sys" className="font-medium text-ink-800">{r.system || r.name}</span>,
            <Tag key="role" t={r.role === "frontend" ? "前端" : r.role === "backend" ? "后端" : "其他"}
              c={r.role === "frontend" ? "blue" : r.role === "backend" ? "green" : "gray"} dot={false} />,
            <span key="u" className="font-mono text-[11px]" title={r.url}>{r.url.length > 42 ? `${r.url.slice(0, 42)}…` : r.url}</span>,
            r.branch,
            <Tag key="s" t={r.status} c={STATUS_COLOR[r.status]} dot={false} />,
            <span key="c" className="font-mono text-[11px]">{r.commit || "—"}</span>,
            <span key="p" className="font-mono text-[11px]" title={r.path}>{r.path ? r.path.replace(/^.*\/repos\//, "…/repos/") : "—"}</span>,
            <span key="a" className="flex gap-1">
              {r.status !== "克隆中" && (
                <Btn v="ghost" disabled={busy === r.id}
                  onClick={() => void runTask(r.id, () => reposApi.clone(r.id), "克隆")}>
                  {r.status === "已就绪" ? "重新克隆" : "克隆"}
                </Btn>
              )}
              {r.status === "已就绪" && (
                <Btn v="ghost" disabled={busy === r.id} onClick={() => void runTask(r.id, () => reposApi.sync(r.id), "同步")}>同步</Btn>
              )}
              <Btn v="danger" disabled={r.status === "克隆中"} onClick={() => void remove(r)}>移除</Btn>
            </span>,
          ])}
        />
        {repos.length === 0 && (
          <div className="px-4 py-6 text-center text-xs text-ink-400">
            尚未接入仓库。接入并克隆后，本地路径会自动绑定到本项目，变更影响分析可直接使用。
          </div>
        )}
        {repos.some((r) => r.status === "失败" && r.error) && (
          <div className="mt-2 rounded-lg border border-rose-100 bg-rose-50/50 p-2 text-[11px] text-rose-600">
            {repos.filter((r) => r.status === "失败" && r.error).map((r) => (
              <div key={r.id}>{r.name}：{r.error}</div>
            ))}
          </div>
        )}
        <div className="mt-3 rounded-lg bg-ink-50 p-3 text-[11px] text-ink-500">
          <div className="mb-1 font-medium text-ink-600">边界说明</div>
          <ul className="list-disc pl-4 space-y-0.5">
            <li>平台只读：仅执行 clone / fetch / reset，不 push、不提交、不改工作区</li>
            <li>克隆目标固定在平台托管目录，仓库地址不能决定落盘位置</li>
            <li>克隆/同步是后台任务（任务悬浮窗可见进度）；失败原因保留在列表底部</li>
            <li>克隆需要网络或本地路径可访问；私有仓库请使用带凭证的 ssh 地址并在本机配置好密钥</li>
          </ul>
        </div>
      </Card>

      <Modal open={open} title="接入代码仓库" onClose={() => setOpen(false)}
        footer={<><Btn v="ghost" onClick={() => setOpen(false)}>取消</Btn><Btn onClick={() => void create()}>登记</Btn></>}>
        <div className="space-y-3">
          <div className="grid grid-cols-2 gap-3">
            <Field label="仓库名称"><Input className="w-full" value={form.name} autoFocus placeholder="例如：订单服务"
              onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
            <Field label="所属系统（可选）"><Input className="w-full" value={form.system} placeholder="默认同仓库名"
              onChange={(e) => setForm({ ...form, system: e.target.value })} /></Field>
            <Field label="角色">
              <Select className="w-full" opts={["backend", "frontend", "other"]} value={form.role}
                onChange={(e) => setForm({ ...form, role: e.target.value })} />
            </Field>
            <Field label="分支"><Input className="w-full" value={form.branch} onChange={(e) => setForm({ ...form, branch: e.target.value })} /></Field>
          </div>
          <Field label="仓库地址">
            <Input className="w-full" value={form.url} placeholder="https://git.example.com/team/repo.git 或 /Users/me/repo 或 git@host:team/repo.git"
              onChange={(e) => setForm({ ...form, url: e.target.value })} />
          </Field>
          <p className="text-[10px] text-ink-400">
            登记后需点击「克隆」才会拉取代码；角色决定分析方式：backend 生成调用图并参与上下游联动，frontend 参与前后端联动。
          </p>
        </div>
      </Modal>
    </div>
  );
}