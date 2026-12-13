import { useMemo, useState } from "react";
import { agentEvalApi } from "@/api";
import type { AgentTarget } from "@/api/types";
import { Btn, Card, Field, Input, Select, Tag } from "@/components/ui";

export function AgentTargetPanel({ pid, targets, targetId, canManage, onSelect, onSaved }: {
  pid: string; targets: AgentTarget[]; targetId: string; canManage: boolean;
  onSelect: (id: string) => void; onSaved: (target: AgentTarget) => void;
}) {
  const api = useMemo(() => agentEvalApi(pid), [pid]);
  const [editing, setEditing] = useState(false), [busy, setBusy] = useState(false), [error, setError] = useState("");
  const [name, setName] = useState(""), [agentUrl, setAgentUrl] = useState(""), [commerceUrl, setCommerceUrl] = useState("");
  const [environment, setEnvironment] = useState<"test" | "production">("test");
  const [authorization, setAuthorization] = useState(""), [customerId, setCustomerId] = useState(""), [orderId, setOrderId] = useState("");
  const [base, setBase] = useState<AgentTarget | null>(null);
  function edit(target: AgentTarget | null) {
    setBase(target); setName(target?.name ?? ""); setAgentUrl(target?.agentUrl ?? ""); setCommerceUrl(target?.commerceUrl ?? "");
    setEnvironment(target?.environment ?? "test"); setAuthorization(""); setCustomerId(""); setOrderId(""); setError(""); setEditing(true);
  }
  async function save() {
    if (!canManage || busy) return;
    setBusy(true); setError("");
    try {
      const result = await api.saveTarget({ ...(base ? { id: base.id, expectedRevision: base.revision } : {}),
        name: name.trim(), agentUrl: agentUrl.trim(), commerceUrl: commerceUrl.trim(), environment,
        ...(authorization.trim() ? { credential: { authorization: authorization.trim(), customerId: customerId.trim() || undefined, orderId: orderId.trim() || undefined } } : {}) });
      setAuthorization(""); setEditing(false); onSaved(result);
    } catch (e) { setError(e instanceof Error ? e.message : "保存目标失败"); }
    finally { setBusy(false); }
  }
  const current = targets.find(target => target.id === targetId);
  return <Card title="项目内被测目标" extra={canManage && <Btn v="secondary" size="sm" onClick={() => edit(null)}>登记目标</Btn>}>
    <div className="flex flex-wrap items-center gap-3">
      <Select aria-label="被测目标" value={targetId} opts={[{ value: "", label: "请选择目标" }, ...targets.map(target => ({ value: target.id, label: `${target.name} · r${target.revision}` }))]} onChange={e => onSelect(e.target.value)} />
      {current && <><Tag t={current.environment === "test" ? "隔离测试" : "生产目标"} c={current.environment === "test" ? "blue" : "amber"} /><span className="text-xs text-ink-500">{current.credentialConfigured ? "已配置加密凭据" : "匿名公开调用"}</span>{canManage && <Btn v="ghost" size="sm" onClick={() => edit(current)}>编辑并创建新版本</Btn>}</>}
    </div>
    {!targets.length && <p className="mt-2 text-xs text-ink-500">项目管理员登记目标后即可开始对话与测评。</p>}
    {editing && <div className="mt-4 space-y-3 border-t border-line pt-4">
      <p className="text-xs text-ink-500">配置变更创建新版本；已提交运行使用冻结快照。凭据加密保存，不向浏览器回显。</p>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="目标名称"><Input className="w-full" value={name} disabled={busy} onChange={e => setName(e.target.value)} /></Field>
        <Field label="环境"><Select value={environment} disabled={busy} opts={[{ value: "test", label: "隔离测试环境" }, { value: "production", label: "生产环境（禁止测试写入）" }]} onChange={e => setEnvironment(e.target.value as "test" | "production")} /></Field>
        <Field label="Agent 服务地址"><Input className="w-full" value={agentUrl} disabled={busy} onChange={e => setAgentUrl(e.target.value)} placeholder="http://127.0.0.1:8088" /></Field>
        <Field label="Commerce API 地址"><Input className="w-full" value={commerceUrl} disabled={busy} onChange={e => setCommerceUrl(e.target.value)} placeholder="http://127.0.0.1:8086/api" /></Field>
        <Field label="替换测试凭据（留空不更换）"><Input className="w-full" type="password" autoComplete="new-password" value={authorization} disabled={busy} onChange={e => setAuthorization(e.target.value)} placeholder="Bearer …" /></Field>
        <Field label="合成顾客 ID"><Input className="w-full" value={customerId} disabled={busy} onChange={e => setCustomerId(e.target.value)} /></Field>
        <Field label="本轮专用待付款订单 ID"><Input className="w-full" value={orderId} disabled={busy} onChange={e => setOrderId(e.target.value)} /></Field>
      </div>
      {error && <p role="alert" className="text-xs text-red-600">{error}</p>}
      <div className="flex gap-2"><Btn loading={busy} disabled={busy || !name.trim() || !agentUrl.trim() || !commerceUrl.trim()} onClick={() => void save()}>保存目标版本</Btn><Btn v="ghost" disabled={busy} onClick={() => { setEditing(false); setAuthorization(""); }}>取消</Btn></div>
    </div>}
  </Card>;
}
