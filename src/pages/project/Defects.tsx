import { useMemo, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { defectsApi } from "@/api";
import type { Defect, DefectDraft } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { Btn, Card, Field, Input, Modal, Select, Stat, Table, Tag, Textarea, Toolbar } from "@/components/ui";
import { DetailDrawer } from "@/components/business";

type TagColor = "green" | "red" | "amber" | "gray" | "blue";
const SEV_COLOR: Record<string, TagColor> = { P0: "red", P1: "red", P2: "amber", P3: "gray", P4: "gray" };
const STATUS_COLOR: Record<string, TagColor> = {
  新建: "blue", 已确认: "blue", 修复中: "amber", 待回归: "amber", 已关闭: "green", 已拒绝: "gray",
};
/** 与后端 defect_service.STATUS_FLOW 保持一致（仅用于渲染可用流转按钮，校验以后端为准） */
const NEXT: Record<string, string[]> = {
  新建: ["已确认", "已拒绝"], 已确认: ["修复中", "已拒绝"], 修复中: ["待回归"],
  待回归: ["已关闭", "修复中"], 已关闭: ["新建"], 已拒绝: ["新建"],
};

export function Defects() {
  const { toast, projectId } = useApp();
  const navigate = useNavigate();
  const [tab, setTab] = useState<"defects" | "drafts">("defects");
  const [status, setStatus] = useState("全部状态");
  const [searchParams] = useSearchParams();
  const [query, setQuery] = useState(() => searchParams.get("q") ?? "");
  const { data: stats, reload: reloadStats } = useAsync(() => defectsApi.stats(), [], null);
  const { data: defects, reload: reloadDefects } = useAsync(() => defectsApi.list(), [], [] as Defect[]);
  const { data: drafts, reload: reloadDrafts } = useAsync(() => defectsApi.drafts("待确认"), [], [] as DefectDraft[]);
  const [detail, setDetail] = useState<Defect | null>(null);
  const [comment, setComment] = useState("");
  const [confirming, setConfirming] = useState<DefectDraft | null>(null);
  const [confirmForm, setConfirmForm] = useState({ severity: "P2", assignee: "" });
  const [creating, setCreating] = useState(false);
  const [createForm, setCreateForm] = useState({ title: "", severity: "P2", assignee: "", detail: "" });

  const reload = () => { reloadDefects(); reloadDrafts(); reloadStats(); };

  const list = useMemo(() => defects.filter((d) =>
    (status === "全部状态" || d.status === status) &&
    (!query || d.title.includes(query) || d.id.includes(query))), [defects, status, query]);

  const transit = async (d: Defect, to: string) => {
    try {
      const updated = await defectsApi.transition(d.id, to);
      setDetail(updated);
      reload();
      toast(`已流转：${d.status} → ${to}`);
    } catch (err) {
      toast(err instanceof Error ? err.message : "流转失败");
    }
  };

  const confirm = async () => {
    if (!confirming) return;
    try {
      await defectsApi.confirmDraft(confirming.id, confirmForm.severity, confirmForm.assignee);
      setConfirming(null);
      reload();
      toast(`草稿已转正为正式缺陷（${confirmForm.severity}）`);
    } catch (err) {
      toast(err instanceof Error ? err.message : "确认失败");
    }
  };

  const create = async () => {
    if (!createForm.title.trim()) { toast("请输入缺陷标题"); return; }
    try {
      await defectsApi.create(createForm);
      setCreating(false);
      setCreateForm({ title: "", severity: "P2", assignee: "", detail: "" });
      reload();
      toast("缺陷已创建");
    } catch (err) {
      toast(err instanceof Error ? err.message : "创建失败");
    }
  };

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-4 gap-4">
        <Stat label="打开中缺陷" value={stats?.open ?? "—"} />
        <Stat label="SLA 逾期" value={stats?.overdue ?? "—"} />
        <Stat label="P0 / P1" value={stats ? (stats.bySeverity.P0 ?? 0) + (stats.bySeverity.P1 ?? 0) : "—"} />
        <Stat label="待确认草稿" value={stats?.draftsPending ?? "—"} />
      </div>

      <Card title="缺陷管理" extra={
        <div className="flex items-center gap-2">
          <Btn v={tab === "defects" ? "primary" : "ghost"} onClick={() => setTab("defects")}>缺陷</Btn>
          <Btn v={tab === "drafts" ? "primary" : "ghost"} onClick={() => setTab("drafts")}>待确认草稿{drafts.length > 0 ? `（${drafts.length}）` : ""}</Btn>
          <Btn onClick={() => setCreating(true)}>新建缺陷</Btn>
        </div>
      }>
        {tab === "defects" ? (
          <>
            <Toolbar placeholder="搜索标题 / ID" onSearch={setQuery}
              statusOptions={["全部状态", "新建", "已确认", "修复中", "待回归", "已关闭", "已拒绝"]} onStatusChange={setStatus} />
            <Table
              cols={["ID", "标题", "级别", "状态", "来源", "负责人", "SLA 截止"]}
              rows={list.map((d) => [
                d.id, d.title,
                <Tag key="s" t={d.severity} c={SEV_COLOR[d.severity]} dot={false} />,
                <Tag key="st" t={d.status} c={STATUS_COLOR[d.status]} dot={false} />,
                d.source, d.assignee || "—", d.slaDueAt,
              ])}
              actions={(i) => <Btn v="ghost" onClick={() => setDetail(list[i])}>详情</Btn>}
              emptyGuide={{
                title: "暂无缺陷",
                description: "这里是缺陷管理，缺陷主要来自测试执行失败生成的草稿（在「缺陷草稿」页签确认转正），也可手工登记。没有缺陷说明当前质量良好，或还没有执行过测试。",
                actionText: "去执行测试",
                onAction: () => navigate(`/project/${projectId}/api/suites`),
                linkText: "查看缺陷草稿",
                onLink: () => setTab("drafts"),
              }}
            />
          </>
        ) : (
          <Table
            cols={["ID", "标题", "来源", "关联用例", "失败原因", "时间"]}
            rows={drafts.map((d) => [d.id, d.title, d.source, d.caseId || "—", d.detail, d.createdAt])}
            emptyGuide={{
              title: "暂无待确认草稿",
              description: "测试执行失败会自动生成缺陷草稿，在这里人工确认后才转正为缺陷。没有草稿说明近期执行没有失败，或失败已处理完。",
              actionText: "去执行测试",
              onAction: () => navigate(`/project/${projectId}/api/suites`),
            }}
            actions={(i) => (
              <>
                <Btn v="ghost" onClick={() => { setConfirming(drafts[i]); setConfirmForm({ severity: "P2", assignee: "" }); }}>确认转正</Btn>
                <Btn v="danger" onClick={async () => { await defectsApi.cancelDraft(drafts[i].id); reload(); toast("草稿已取消"); }}>取消</Btn>
              </>
            )}
          />
        )}
      </Card>

      <DetailDrawer
        open={!!detail}
        title={detail ? `缺陷 · ${detail.id}` : ""}
        onClose={() => setDetail(null)}
        fields={detail ? [
          { label: "标题", value: detail.title },
          { label: "级别", value: <Tag t={detail.severity} c={SEV_COLOR[detail.severity]} dot={false} /> },
          { label: "状态", value: <Tag t={detail.status} c={STATUS_COLOR[detail.status]} dot={false} /> },
          { label: "来源 / 口径", value: `${detail.source} / ${detail.origin}` },
          { label: "关联用例", value: detail.caseId || "—" },
          { label: "关联需求", value: detail.requirementId || "—" },
          { label: "负责人", value: detail.assignee || "未指派" },
          { label: "SLA 截止", value: detail.slaDueAt },
          { label: "重开次数", value: String(detail.reopenCount) },
          ...(detail.externalPush?.length ? [{
            label: "外部推送",
            value: (
              <div className="space-y-1">
                {detail.externalPush.map((p, i) => (
                  <div key={i} className="text-[11px]">
                    <Tag t={p.ok ? "成功" : "失败"} c={p.ok ? "green" : "red"} dot={false} /> {p.system}
                    {p.error ? `：${p.error}` : p.statusCode ? `（${p.statusCode}）` : ""}
                  </div>
                ))}
              </div>
            ),
          }] : []),
        ] : []}
        footer={detail ? (NEXT[detail.status] ?? []).map((to) => (
          <Btn key={to} v={to === "已拒绝" ? "danger" : "ghost"} onClick={() => void transit(detail, to)}>→ {to}</Btn>
        )) : undefined}
      >
        {detail && (
          <div className="space-y-3">
            {detail.detail && <div className="text-xs"><span className="text-ink-500">失败原因：</span>{detail.detail}</div>}
            <div>
              <div className="text-xs text-ink-500 mb-1">备注 / 流转记录</div>
              <div className="space-y-1.5 max-h-48 overflow-y-auto">
                {detail.comments.length === 0 && <div className="text-xs text-ink-400">暂无记录</div>}
                {detail.comments.map((c, i) => (
                  <div key={i} className="text-xs border-l-2 border-ink-100 pl-2">
                    <span className="text-ink-500">{c.at} · {c.author}</span>
                    <div className="text-ink-700">{c.text}</div>
                  </div>
                ))}
              </div>
            </div>
            <div className="flex gap-2">
              <Input className="flex-1" value={comment} onChange={(e) => setComment(e.target.value)} placeholder="添加备注…" />
              <Btn onClick={async () => {
                if (!comment.trim()) return;
                const updated = await defectsApi.comment(detail.id, comment.trim());
                setDetail(updated); setComment(""); reload();
              }}>提交</Btn>
            </div>
          </div>
        )}
      </DetailDrawer>

      <Modal open={!!confirming} title={`确认草稿转正 · ${confirming?.id ?? ""}`} onClose={() => setConfirming(null)}>
        <div className="space-y-3">
          <div className="text-xs text-ink-500">{confirming?.title}（{confirming?.detail}）</div>
          <Field label="缺陷级别">
            <Select value={confirmForm.severity} onChange={(e) => setConfirmForm({ ...confirmForm, severity: e.target.value })}
              opts={["P0", "P1", "P2", "P3", "P4"]} className="w-full" />
          </Field>
          <Field label="负责人（可选）">
            <Input value={confirmForm.assignee} onChange={(e) => setConfirmForm({ ...confirmForm, assignee: e.target.value })} />
          </Field>
          <Btn onClick={() => void confirm()}>确认为正式缺陷</Btn>
        </div>
      </Modal>

      <Modal open={creating} title="新建缺陷" onClose={() => setCreating(false)}>
        <div className="space-y-3">
          <Field label="标题"><Input value={createForm.title} onChange={(e) => setCreateForm({ ...createForm, title: e.target.value })} /></Field>
          <Field label="级别">
            <Select value={createForm.severity} onChange={(e) => setCreateForm({ ...createForm, severity: e.target.value })}
              opts={["P0", "P1", "P2", "P3", "P4"]} className="w-full" />
          </Field>
          <Field label="负责人（可选）"><Input value={createForm.assignee} onChange={(e) => setCreateForm({ ...createForm, assignee: e.target.value })} /></Field>
          <Field label="描述（可选）"><Textarea value={createForm.detail} onChange={(e) => setCreateForm({ ...createForm, detail: e.target.value })} /></Field>
          <Btn onClick={() => void create()}>创建</Btn>
        </div>
      </Modal>
    </div>
  );
}
