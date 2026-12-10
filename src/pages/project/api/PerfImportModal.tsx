/** 把接口导入为压测步骤：选择目标场景 + 勾选接口。 */
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { perfApi } from "@/api";
import type { ApiEndpoint, PerfScenario } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { Btn, Field, Input, Modal, Select, Tag } from "@/components/ui";

export function PerfImportModal({
  open, apis, onClose,
}: {
  open: boolean;
  apis: ApiEndpoint[];
  onClose: () => void;
}) {
  const { projectId, toast } = useApp();
  const navigate = useNavigate();
  const { data: scenarios, reload } = useAsync(
    () => perfApi.scenarios().catch(() => [] as PerfScenario[]), [open], [] as PerfScenario[]);
  const [picked, setPicked] = useState<string[]>([]);
  const [target, setTarget] = useState("");
  const [newName, setNewName] = useState("");
  const [busy, setBusy] = useState(false);

  const toggle = (id: string) =>
    setPicked((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));

  const submit = async () => {
    if (!picked.length) { toast("请先勾选接口"); return; }
    setBusy(true);
    try {
      let scenarioId = target;
      if (scenarioId === "__new") {
        if (!newName.trim()) { toast("请填写新场景名称"); setBusy(false); return; }
        const created = await perfApi.createScenario({
          name: newName.trim(),
          variables: [{ name: "base", value: "" }],
        });
        scenarioId = created.id;
      }
      if (!scenarioId) { toast("请选择目标场景"); setBusy(false); return; }
      const res = await perfApi.importFromApis({ scenarioId, apiIds: picked });
      onClose();
      setPicked([]);
      toast(`已导入 ${res.imported} 个压测步骤${res.skipped ? `，跳过 ${res.skipped} 个` : ""}`);
      navigate(`/project/${projectId}/perf/scenarios/${scenarioId}`);
    } catch (e) {
      toast(e instanceof Error ? e.message : "导入失败");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal
      open={open}
      title="导入到性能测试"
      width="max-w-2xl"
      onClose={onClose}
      footer={
        <>
          <Btn v="ghost" onClick={onClose}>取消</Btn>
          <Btn loading={busy} onClick={() => void submit()}>导入选中的 {picked.length} 个接口</Btn>
        </>
      }
    >
      <div className="space-y-3">
        <Field label="目标场景" hint="导入后跳转到该场景编辑页">
          <div className="flex items-center gap-2">
            <Select
              className="flex-1"
              opts={[
                { value: "", label: "请选择场景" },
                ...scenarios.map((s) => ({ value: s.id, label: s.name })),
                { value: "__new", label: "＋ 新建场景" },
              ]}
              value={target}
              onChange={(e) => { setTarget(e.target.value); if (e.target.value === "__new") void reload(); }}
            />
            {target === "__new" && (
              <Input className="w-56" value={newName} placeholder="新场景名称"
                onChange={(e) => setNewName(e.target.value)} />
            )}
          </div>
        </Field>

        <div className="flex items-center justify-between text-[11px] text-ink-500">
          <span>勾选要作为压测步骤的接口（方法与路径会一并带入）</span>
          <button className="text-brand-600"
            onClick={() => setPicked(picked.length === apis.length ? [] : apis.map((a) => a.id))}>
            {picked.length === apis.length ? "取消全选" : "全选"}
          </button>
        </div>

        <div className="max-h-[360px] space-y-1 overflow-auto">
          {apis.length === 0 && <div className="text-[12px] text-ink-400">接口管理中还没有接口</div>}
          {apis.map((api) => (
            <label key={api.id} className="flex cursor-pointer items-center gap-2 rounded-lg px-2 py-1.5 hover:bg-ink-50">
              <input type="checkbox" checked={picked.includes(api.id)} onChange={() => toggle(api.id)} />
              <Tag t={api.method} c="blue" dot={false} />
              <span className="font-mono text-[12px]">{api.path}</span>
              <span className="text-[11px] text-ink-400">{api.summary}</span>
            </label>
          ))}
        </div>
      </div>
    </Modal>
  );
}
