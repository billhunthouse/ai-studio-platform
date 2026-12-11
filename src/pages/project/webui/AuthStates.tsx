/** 登录态：登记 storage_state、查看摘要、标记有效期。正文不上前端。 */
import { useMemo, useState } from "react";
import { webuiAuthApi } from "@/api";
import type { WebuiAuthState } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { Btn, Card, Empty, Field, Input, Modal, Stat, Table, Tag } from "@/components/ui";

export function AuthStates() {
  const { toast } = useApp();
  const { data, reload, loading } = useAsync<WebuiAuthState[]>(
    () => webuiAuthApi.list().catch(() => []), [], [] as WebuiAuthState[]);
  const [uploadOpen, setUploadOpen] = useState(false);
  const [name, setName] = useState("");
  const [content, setContent] = useState("");
  const [renaming, setRenaming] = useState<WebuiAuthState | null>(null);
  const [renameValue, setRenameValue] = useState("");
  const [busy, setBusy] = useState(false);

  const valid = useMemo(() => data.filter((item) => item.status === "有效").length, [data]);

  const pickFile = async (file: File) => {
    if (file.size > 1024 * 1024) {
      toast("文件超过 1MB");
      return;
    }
    setContent(await file.text());
    if (!name) setName(file.name.replace(/\.json$/i, ""));
  };

  const upload = async () => {
    if (!content.trim()) { toast("请选择或粘贴 storage_state 内容"); return; }
    setBusy(true);
    try {
      await webuiAuthApi.upload({ name, content });
      setUploadOpen(false);
      setContent("");
      setName("");
      reload();
      toast("登录态已登记");
    } catch (e) {
      toast(e instanceof Error ? e.message : "登记失败");
    } finally {
      setBusy(false);
    }
  };

  const rename = async () => {
    if (!renaming) return;
    setBusy(true);
    try {
      await webuiAuthApi.rename(renaming.id, renameValue);
      setRenaming(null);
      reload();
      toast("已重命名");
    } catch (e) {
      toast(e instanceof Error ? e.message : "重命名失败");
    } finally {
      setBusy(false);
    }
  };

  const toggleStatus = async (item: WebuiAuthState) => {
    try {
      await webuiAuthApi.setStatus(item.id, item.status === "有效" ? "已过期" : "有效");
      reload();
      toast(item.status === "有效" ? "已标记为过期" : "已恢复为有效");
    } catch (e) {
      toast(e instanceof Error ? e.message : "操作失败");
    }
  };

  const remove = async (item: WebuiAuthState) => {
    if (!window.confirm(`删除登录态「${item.name}」？删除后该站点的执行将使用干净会话。`)) return;
    try {
      await webuiAuthApi.remove(item.id);
      reload();
      toast("已删除");
    } catch (e) {
      toast(e instanceof Error ? e.message : "删除失败");
    }
  };

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-4 gap-4">
        <Stat label="登录态总数" value={data.length} />
        <Stat label="有效" value={valid} />
        <Stat label="已过期" value={data.length - valid} />
        <Stat label="覆盖站点" value={new Set(data.flatMap((item) => item.sites)).size} />
      </div>

      <div className="rounded-lg bg-ink-50/70 px-3 py-2 text-[11px] leading-5 text-ink-600">
        用 Playwright 导出的 <code className="font-mono">storage_state.json</code>（cookies + localStorage）登记一次，
        之后该站点的 UI 用例执行会自动复用它，无需在脚本里重复登录。正文只在执行时读取，列表只显示摘要。
      </div>

      <Card
        title="登录态列表"
        extra={<Btn size="sm" onClick={() => setUploadOpen(true)}>+ 登记登录态</Btn>}
      >
        <Table
          cols={["名称", "站点", "Cookie 数", "状态", "保存时间", "操作"]}
          loading={loading}
          rows={data.map((item) => [
            <span className="font-medium text-ink-800">{item.name}</span>,
            <div className="flex flex-wrap gap-1">
              {item.sites.map((site) => <Tag key={site} t={site} c="gray" dot={false} />)}
            </div>,
            <span className="tabular-nums">{item.cookieCount}</span>,
            <Tag t={item.status} c={item.status === "有效" ? "green" : "amber"} dot={false} />,
            <span className="tabular-nums text-ink-500">{item.createdAt}</span>,
          ])}
          actions={(i) => (
            <div className="flex items-center gap-1">
              <Btn v="text" size="sm" onClick={() => { setRenaming(data[i]); setRenameValue(data[i].name); }}>
                重命名
              </Btn>
              <Btn v="ghost" size="sm" onClick={() => void toggleStatus(data[i])}>
                {data[i].status === "有效" ? "标记过期" : "标记有效"}
              </Btn>
              <Btn v="danger" size="sm" onClick={() => void remove(data[i])}>删除</Btn>
            </div>
          )}
          emptyGuide={{
            title: "还没有登记登录态",
            description: "在本机用 Playwright 登录一次并导出 storage_state.json，上传后 UI 用例执行会自动复用会话",
            actionText: "登记第一个登录态",
            onAction: () => setUploadOpen(true),
          }}
        />
      </Card>

      <Modal
        open={uploadOpen}
        title="登记登录态"
        width="max-w-2xl"
        onClose={() => setUploadOpen(false)}
        footer={<><Btn v="ghost" onClick={() => setUploadOpen(false)}>取消</Btn>
          <Btn loading={busy} onClick={() => void upload()}>登记</Btn></>}
      >
        <div className="space-y-3">
          <Field label="名称">
            <Input value={name} placeholder="例如：支付中台 admin" onChange={(e) => setName(e.target.value)} />
          </Field>
          <Field label="storage_state.json" hint="选择文件或直接粘贴 JSON；上限 1MB">
            <input type="file" accept=".json,application/json"
              onChange={(e) => { const file = e.target.files?.[0]; if (file) void pickFile(file); }} />
          </Field>
          <Field label="内容">
            <textarea
              className="min-h-[160px] w-full rounded-lg border border-line px-2.5 py-2 font-mono text-[11px] outline-none focus:border-brand-400"
              value={content}
              placeholder='{"cookies": [...], "origins": [...]}'
              onChange={(e) => setContent(e.target.value)}
            />
          </Field>
        </div>
      </Modal>

      <Modal
        open={Boolean(renaming)}
        title="重命名登录态"
        onClose={() => setRenaming(null)}
        footer={<><Btn v="ghost" onClick={() => setRenaming(null)}>取消</Btn>
          <Btn loading={busy} onClick={() => void rename()}>保存</Btn></>}
      >
        <Field label="名称">
          <Input value={renameValue} onChange={(e) => setRenameValue(e.target.value)} />
        </Field>
      </Modal>
    </div>
  );
}
