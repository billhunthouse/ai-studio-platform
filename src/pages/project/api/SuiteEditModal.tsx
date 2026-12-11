import { useEffect, useState } from "react";
import { apiTestApi } from "@/api";
import type { ApiSuite } from "@/api/types";
import { useApp } from "@/store/app";
import { Btn, Field, Input, Modal, Select, Textarea } from "@/components/ui";

/** 新建/编辑套件：名称、描述、标签、状态与 Cron。 */
export function SuiteEditModal({ open, suite, onClose, onSaved }: {
  open: boolean;
  suite: ApiSuite | null;
  onClose: () => void;
  onSaved: () => void;
}) {
  const { toast } = useApp();
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [tags, setTags] = useState("");
  const [status, setStatus] = useState("启用");
  const [cron, setCron] = useState("0 2 * * *");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!open) return;
    setName(suite?.name ?? "");
    setDescription(suite?.description ?? "");
    setTags((suite?.tags ?? []).join("、"));
    setStatus(suite?.status ?? "启用");
    setCron(suite?.cron ?? "0 2 * * *");
  }, [open, suite]);

  const submit = async () => {
    if (!name.trim()) { toast("请输入套件名称"); return; }
    setBusy(true);
    try {
      const payload = {
        name: name.trim(), description: description.trim(),
        tags: tags.split(/[、,，\s]+/).filter(Boolean), status, cron,
      };
      if (suite) await apiTestApi.updateSuite(suite.id, payload);
      else await apiTestApi.createSuite({ ...payload, count: 0, caseIds: [] });
      toast(suite ? "套件已更新" : "套件已创建");
      onSaved();
      onClose();
    } catch (e) {
      toast(e instanceof Error ? e.message : "保存失败");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal open={open} title={suite ? "编辑套件" : "新建套件"} onClose={onClose}
      footer={<>
        <Btn v="ghost" onClick={onClose}>取消</Btn>
        <Btn loading={busy} onClick={() => void submit()}>{suite ? "保存" : "创建"}</Btn>
      </>}>
      <div className="space-y-3">
        <div className="grid grid-cols-2 gap-3">
          <Field label="套件名称"><Input className="w-full" value={name} onChange={(e) => setName(e.target.value)} placeholder="[冒烟] 订单核心流程" autoFocus /></Field>
          <Field label="状态">
            <Select className="w-full" opts={["启用", "停用", "已归档"]} value={status} onChange={(e) => setStatus(e.target.value)} />
          </Field>
        </div>
        <Field label="描述"><Textarea className="h-20 w-full" value={description} onChange={(e) => setDescription(e.target.value)} placeholder="用途、执行时机、负责人…" /></Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="标签" hint="用顿号或逗号分隔"><Input className="w-full" value={tags} onChange={(e) => setTags(e.target.value)} placeholder="冒烟测试、回归测试" /></Field>
          <Field label="Cron 表达式" hint="分 时 日 月 周"><Input className="w-full font-mono" value={cron} onChange={(e) => setCron(e.target.value)} /></Field>
        </div>
      </div>
    </Modal>
  );
}
