/** 压测场景列表：统计 + 场景表 + 新建/复制/删除。 */
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { perfApi } from "@/api";
import type { PerfScenario } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { Btn, Card, Field, Input, Modal, Stat, Table, Tag } from "@/components/ui";

export function ScenarioList() {
  const { projectId, toast } = useApp();
  const navigate = useNavigate();
  const { data, loading, reload } = useAsync(
    () => perfApi.scenarios().catch(() => [] as PerfScenario[]), [projectId], [] as PerfScenario[]);
  const [creating, setCreating] = useState(false);
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);

  const create = async () => {
    if (!name.trim()) { toast("请填写场景名称"); return; }
    setBusy(true);
    try {
      const doc = await perfApi.createScenario({ name: name.trim() });
      setCreating(false);
      setName("");
      navigate(`/project/${projectId}/perf/scenarios/${doc.id}`);
    } catch (e) {
      toast(e instanceof Error ? e.message : "创建失败");
    } finally {
      setBusy(false);
    }
  };

  const duplicate = async (id: string) => {
    try {
      await perfApi.duplicateScenario(id);
      reload();
      toast("已复制场景");
    } catch (e) {
      toast(e instanceof Error ? e.message : "复制失败");
    }
  };

  const remove = async (id: string, label: string) => {
    if (!window.confirm(`删除场景「${label}」？删除后不可恢复。`)) return;
    try {
      await perfApi.removeScenario(id);
      reload();
      toast("场景已删除");
    } catch (e) {
      toast(e instanceof Error ? e.message : "删除失败");
    }
  };

  const running = data.filter((s) => s.lastRun?.status === "运行中").length;

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-4 gap-4">
        <Stat label="场景总数" value={data.length} />
        <Stat label="有步骤" value={data.filter((s) => (s.stepCount ?? 0) > 0).length} />
        <Stat label="执行中" value={running} />
        <Stat label="最近结论" value={data.find((s) => s.lastRun?.verdict)?.lastRun?.verdict ?? "—"} />
      </div>

      <Card
        title="压测场景"
        extra={<Btn size="sm" onClick={() => setCreating(true)}>+ 新建场景</Btn>}
      >
        <Table
          cols={["场景", "状态", "步骤数", "最近执行", "最近结论", "更新时间", "操作"]}
          loading={loading}
          onRowClick={(i) => navigate(`/project/${projectId}/perf/scenarios/${data[i].id}`)}
          rows={data.map((s) => [
            <div>
              <div className="font-medium text-ink-800">{s.name}</div>
              {s.description && <div className="text-[11px] text-ink-400">{s.description}</div>}
            </div>,
            <Tag t={s.status} c={s.status === "就绪" ? "green" : s.status === "已归档" ? "gray" : "amber"} dot={false} />,
            <span className="tabular-nums">{s.stepCount ?? 0}</span>,
            s.lastRun
              ? <span className="tabular-nums text-ink-600">{s.lastRun.startedAt}</span>
              : <span className="text-ink-400">未执行</span>,
            s.lastRun?.verdict
              ? <Tag t={s.lastRun.verdict} c={s.lastRun.verdict === "达标" ? "green" : s.lastRun.verdict === "不达标" ? "red" : "amber"} dot={false} />
              : <span className="text-ink-400">—</span>,
            <span className="tabular-nums text-ink-500">{s.updatedAt}</span>,
          ])}
          actions={(i) => (
            <div className="flex items-center gap-1">
              <Btn v="text" size="sm" onClick={() => void duplicate(data[i].id)}>复制</Btn>
              <Btn v="danger" size="sm" onClick={() => void remove(data[i].id, data[i].name)}>删除</Btn>
            </div>
          )}
          emptyGuide={{
            title: "还没有压测场景",
            description: "场景描述「多少人、压多久、依次压哪些接口」，支持从接口管理直接导入步骤",
            actionText: "新建第一个场景",
            onAction: () => setCreating(true),
          }}
        />
      </Card>

      <Modal
        open={creating}
        title="新建压测场景"
        onClose={() => setCreating(false)}
        footer={<><Btn v="ghost" onClick={() => setCreating(false)}>取消</Btn><Btn loading={busy} onClick={() => void create()}>创建并编辑</Btn></>}
      >
        <Field label="场景名称" hint="例如：订单创建链路压测">
          <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="请输入场景名称" />
        </Field>
      </Modal>
    </div>
  );
}
