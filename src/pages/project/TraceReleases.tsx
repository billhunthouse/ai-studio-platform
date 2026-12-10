import { useMemo, useState } from "react";
import { traceApi, type TraceRelease, type TraceReleaseDetail, type TraceReleaseDiff } from "@/api/trace";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { Btn, Card, Empty, Field, Input, Select, Tag, Textarea } from "@/components/ui";

function fmtRate(value: unknown) {
  return typeof value === "number" ? `${Math.round(value * 100)}%` : "—";
}

function summaryText(release: TraceRelease) {
  const s = release.summary;
  return `${s.requirementTotal ?? 0} 条需求 · ${fmtRate(s.linkedRate)} 已关联 · ${s.confirmedRelationCount ?? 0} 条关系`;
}

function DiffList({ title, added, removed, changed }: { title: string; added: unknown[]; removed: unknown[]; changed: unknown[] }) {
  return (
    <div className="border-t border-line pt-4">
      <div className="flex items-center justify-between gap-3">
        <h3 className="text-sm font-semibold text-ink-900">{title}</h3>
        <span className="text-[11px] text-ink-500">新增 {added.length} · 删除 {removed.length} · 变更 {changed.length}</span>
      </div>
      <div className="mt-3 grid gap-2 text-xs md:grid-cols-3">
        <div className="rounded border border-green-200 bg-green-50/60 p-3"><div className="font-medium text-green-800">新增</div><div className="mt-1 break-words text-green-900">{added.length ? added.map((x) => JSON.stringify(x)).join("；") : "无"}</div></div>
        <div className="rounded border border-red-200 bg-red-50/60 p-3"><div className="font-medium text-red-800">删除</div><div className="mt-1 break-words text-red-900">{removed.length ? removed.map((x) => JSON.stringify(x)).join("；") : "无"}</div></div>
        <div className="rounded border border-amber-200 bg-amber-50/60 p-3"><div className="font-medium text-amber-800">变更</div><div className="mt-1 break-words text-amber-900">{changed.length ? changed.map((x) => JSON.stringify(x)).join("；") : "无"}</div></div>
      </div>
    </div>
  );
}

export function TraceReleases() {
  const { projectId } = useApp();
  const { data: releases, reload } = useAsync(() => traceApi.releases(), [projectId], [] as TraceRelease[]);
  const [version, setVersion] = useState("");
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [fromVersion, setFromVersion] = useState("");
  const [toVersion, setToVersion] = useState("");
  const [detail, setDetail] = useState<TraceReleaseDetail | null>(null);
  const [diff, setDiff] = useState<{ from: TraceRelease; to: TraceRelease; diff: TraceReleaseDiff } | null>(null);
  const [message, setMessage] = useState("");

  const options = useMemo(() => releases.map((x) => ({ label: x.version, value: x.version })), [releases]);
  const flash = (text: string) => { setMessage(text); window.setTimeout(() => setMessage(""), 2600); };
  const create = async () => {
    if (!version.trim()) return flash("请填写版本号");
    try {
      await traceApi.createRelease({ version: version.trim(), name: name.trim() || undefined, description });
      setVersion(""); setName(""); setDescription(""); reload(); flash("版本快照已创建");
    } catch (e) { flash(`创建失败：${(e as Error).message}`); }
  };
  const loadDetail = async (release: TraceRelease) => {
    try { setDetail(await traceApi.release(release.id)); } catch (e) { flash(`读取失败：${(e as Error).message}`); }
  };
  const compare = async () => {
    if (!fromVersion || !toVersion || fromVersion === toVersion) return flash("请选择两个不同版本");
    try { setDiff(await traceApi.releaseDiff(fromVersion, toVersion)); } catch (e) { flash(`对比失败：${(e as Error).message}`); }
  };

  return (
    <div className="space-y-5">
      <header className="flex flex-wrap items-end justify-between gap-4 border-b border-line pb-4">
        <div><div className="text-[11px] font-medium text-ink-500">需求管理 / 需求追踪 / 版本治理</div><h1 className="mt-1 text-[24px] font-semibold tracking-[-0.025em] text-ink-950">版本治理</h1><p className="mt-1 text-[13px] text-ink-500">保存需求与确认关系的可回溯快照，并对比两个版本之间的变化。</p></div>
        <Tag t={`${releases.length} 个版本`} c="blue" />
      </header>
      {message && <div role="status" className="border border-brand-200 bg-brand-50 px-4 py-3 text-xs text-brand-700">{message}</div>}
      <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_minmax(360px,0.85fr)]">
        <Card title="版本列表" extra={<span className="text-[11px] text-ink-400">快照只读保存，创建后不随当前数据变化</span>}>
          {releases.length ? <div className="divide-y divide-line">{releases.map((release) => <button key={release.id} type="button" onClick={() => loadDetail(release)} className="flex w-full items-start justify-between gap-4 px-1 py-4 text-left hover:bg-ink-50/60"><span><span className="font-medium text-ink-900">{release.version}</span>{release.name && <span className="ml-2 text-xs text-ink-500">{release.name}</span>}<span className="mt-1 block text-[11px] text-ink-500">{summaryText(release)}</span></span><span className="text-[11px] text-ink-400">{release.createdAt ? new Date(release.createdAt).toLocaleString() : "—"}</span></button>)}</div> : <Empty text="暂无版本快照" />}
        </Card>
        <Card title="创建版本快照">
          <div className="space-y-3"><Field label="版本号" hint="例如 2026.12.06"><Input value={version} onChange={(e) => setVersion(e.target.value)} placeholder="输入唯一版本号" /></Field><Field label="名称"><Input value={name} onChange={(e) => setName(e.target.value)} placeholder="可选" /></Field><Field label="说明"><Textarea value={description} onChange={(e) => setDescription(e.target.value)} placeholder="记录本次版本的范围或发布说明" rows={3} /></Field><Btn onClick={create}>创建快照</Btn></div>
        </Card>
      </div>
      <Card title="版本差异对比" extra={<span className="text-[11px] text-ink-400">按需求字段和确认追踪关系计算差异</span>}>
        <div className="flex flex-wrap items-end gap-3"><Field label="基准版本"><Select opts={options} value={fromVersion} onChange={(e) => setFromVersion(e.target.value)} /></Field><Field label="目标版本"><Select opts={options} value={toVersion} onChange={(e) => setToVersion(e.target.value)} /></Field><Btn v="ghost" onClick={compare}>开始对比</Btn></div>
        {diff && <div className="mt-5 space-y-5"><div className="grid gap-3 sm:grid-cols-2"><div className="border border-line p-3"><div className="text-[11px] text-ink-500">基准版本</div><div className="mt-1 font-semibold text-ink-900">{diff.from.version}</div><div className="mt-1 text-xs text-ink-500">{summaryText(diff.from)}</div></div><div className="border border-line p-3"><div className="text-[11px] text-ink-500">目标版本</div><div className="mt-1 font-semibold text-ink-900">{diff.to.version}</div><div className="mt-1 text-xs text-ink-500">{summaryText(diff.to)}</div></div></div><DiffList title="需求变化" {...diff.diff.requirements} /><DiffList title="追踪关系变化" {...diff.diff.relations} /><div className="border-t border-line pt-4 text-xs text-ink-600">关联率：{fmtRate(diff.diff.coverage.from.linkedRate)} → {fmtRate(diff.diff.coverage.to.linkedRate)}；确认关系：{diff.diff.coverage.from.confirmedRelationCount ?? 0} → {diff.diff.coverage.to.confirmedRelationCount ?? 0}</div></div>}
      </Card>
      {detail && <Card title={`版本详情 · ${detail.version}`} extra={<Btn v="ghost" size="sm" onClick={() => setDetail(null)}>关闭</Btn>}><div className="grid gap-3 text-xs sm:grid-cols-3"><div><span className="text-ink-500">需求数</span><strong className="ml-2 text-ink-900">{detail.snapshot.coverage.requirementTotal}</strong></div><div><span className="text-ink-500">已关联</span><strong className="ml-2 text-ink-900">{fmtRate(detail.snapshot.coverage.linkedRate)}</strong></div><div><span className="text-ink-500">确认关系</span><strong className="ml-2 text-ink-900">{detail.snapshot.coverage.confirmedRelationCount}</strong></div></div><div className="mt-4 max-h-80 overflow-auto border-t border-line pt-3"><div className="mb-2 text-[11px] font-medium text-ink-500">快照中的需求</div>{detail.snapshot.requirements.map((item) => <div key={item.id} className="flex flex-wrap justify-between gap-2 border-b border-line py-2"><span className="text-ink-800">{item.id} · {item.title}</span><span className="text-ink-500">{item.status} · {item.priority}</span></div>)}</div></Card>}
    </div>
  );
}
