import { useState } from "react";
import { mcpMarketApi } from "@/api";
import type { McpService, McpServiceDetail } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { useAuth } from "@/store/auth";
import { ExternalMarketPanel } from "@/components/business/ExternalMarketPanel";
import { McpConfigPreview } from "@/components/business/McpConfigPreview";
import { Btn, Card, Empty, Field, Input, Modal, Select, Tag, Textarea } from "@/components/ui";

const HEALTH_LABEL: Record<string, string> = { healthy: "健康", degraded: "异常", down: "不可达", unknown: "未知" };
const ONLINE_LABEL: Record<string, string> = { draft: "草稿", online: "已上架", soft_offline: "软下架", hard_offline: "硬下架" };
const SCAN_LABEL: Record<string, string> = { pending: "待扫描", passed: "扫描通过", failed: "扫描未通过", exempted: "已豁免" };

export function McpMarket() {
  const [keyword, setKeyword] = useState("");
  const { data, reload } = useAsync(() => mcpMarketApi.list({ keyword }), [keyword], [] as McpService[]);
  const [detail, setDetail] = useState<McpServiceDetail | null>(null);
  const [configFor, setConfigFor] = useState<{ id: string; name: string } | null>(null);
  const [registering, setRegistering] = useState(false);
  const [externalOpen, setExternalOpen] = useState(false);
  const [invokeResult, setInvokeResult] = useState("");
  const [invokeForm, setInvokeForm] = useState({ capability: "", params: "{}" });
  const [form, setForm] = useState({ name: "", description: "", endpoint: "", protocol: "mcp-http", authType: "none", riskTags: "", capabilities: "[]", credential: "{}" });
  const { toast } = useApp();
  const { user } = useAuth();
  const canEdit = user?.role === "管理员" || user?.role === "开发者";

  const openDetail = async (id: string) => setDetail(await mcpMarketApi.detail(id));

  const register = async () => {
    let capabilities, credential;
    try { capabilities = JSON.parse(form.capabilities); credential = JSON.parse(form.credential); }
    catch { toast("能力声明/凭证必须是合法 JSON"); return; }
    try {
      const result = await mcpMarketApi.register({
        name: form.name, description: form.description, endpoint: form.endpoint, protocol: form.protocol,
        authType: form.authType, capabilities, credential,
        riskTags: form.riskTags.split(/[,，]/).map((t) => t.trim()).filter(Boolean),
      });
      setRegistering(false);
      if (result.gate === "connectivity_failed") toast(`已登记但连通性自检未通过：${result.message}`);
      else if (result.gate === "scan_blocked") toast("自检通过，但安全扫描发现高危漏洞，禁止上架");
      else toast("自检与安全扫描通过，可上架");
      reload();
    } catch (err) { toast(err instanceof Error ? err.message : "注册失败"); }
  };

  const act = async (fn: () => Promise<unknown>, msg: string) => {
    try { await fn(); toast(msg); if (detail) await openDetail(detail.id); reload(); }
    catch (err) { toast(err instanceof Error ? err.message : "操作失败"); }
  };

  const install = async (id: string) => {
    try {
      const r = await mcpMarketApi.install(id);
      const dir = r.settings?.file ?? r.file;
      toast(r.settings?.overwritten
        ? `已下载（同名服务 ${r.serverKey} 已更新）：${dir}`
        : `已下载到 ${dir}`);
    } catch (err) {
      toast(err instanceof Error ? err.message : "下载失败（可能后端无写权限，可改用安装脚本）");
    }
  };

  const invoke = async () => {
    if (!detail) return;
    let params;
    try { params = JSON.parse(invokeForm.params); } catch { toast("参数必须是合法 JSON"); return; }
    try {
      const r = await mcpMarketApi.invoke(detail.id, { capability: invokeForm.capability, params });
      setInvokeResult(JSON.stringify(r, null, 2));
      openDetail(detail.id);
    } catch (err) { setInvokeResult(err instanceof Error ? err.message : "调用失败"); }
  };

  return (
    <div>
      <div className="flex gap-2 mb-4">
        <div className="flex-1" />
        <Input placeholder="搜索服务名称/描述" value={keyword} onChange={(e) => setKeyword(e.target.value)} />
        <Btn v="secondary" onClick={() => setExternalOpen(true)}>接入外部市场</Btn>
        {canEdit && <Btn onClick={() => setRegistering(true)}>注册 MCP 服务</Btn>}
      </div>

      {data.length === 0 ? <Card><Empty text="市场中暂无 MCP 服务，点击右上角「注册 MCP 服务」接入" /></Card> : (
        <div className="grid grid-cols-3 gap-4">
          {data.map((s) => (
            <Card key={s.id}>
              <div className="flex justify-between items-start">
                <div className="font-medium text-sm">{s.name}</div>
                <Tag t={ONLINE_LABEL[s.onlineStatus] ?? s.onlineStatus} c={s.onlineStatus === "online" ? "green" : s.onlineStatus === "hard_offline" ? "red" : "gray"} />
              </div>
              <div className="text-xs text-ink-500 mt-1 h-8 line-clamp-2">{s.description || s.endpoint}</div>
              <div className="flex gap-1.5 mt-2 flex-wrap">
                <Tag t={s.protocol} c="blue" />
                <Tag t={HEALTH_LABEL[s.healthStatus] ?? s.healthStatus} c={s.healthStatus === "healthy" ? "green" : s.healthStatus === "unknown" ? "gray" : "red"} />
                <Tag t={SCAN_LABEL[s.scanStatus] ?? s.scanStatus} dot={false} />
                {s.riskTags.slice(0, 2).map((t) => <Tag key={t} t={t} c="amber" dot={false} />)}
                {s.id.startsWith("MCP-builtin-") && <Tag t="平台内置" c="green" dot={false} />}
                {s.externalRef && !s.id.startsWith("MCP-builtin-") && <Tag t="外部导入" c="blue" dot={false} />}
              </div>
              <div className="flex justify-between items-center mt-3">
                <span className="text-[11px] text-ink-500">SLA {s.sla.availability}% · 订阅 {s.subscribeCount} · 调用 {s.invokeCount}</span>
                <div className="flex gap-1">
                  <Btn v="text" size="sm" onClick={() => void install(s.id)}>下载</Btn>
                  <Btn v="ghost" onClick={() => void openDetail(s.id)}>详情</Btn>
                </div>
              </div>
            </Card>
          ))}
        </div>
      )}

      {/* 注册向导 */}
      <Modal open={registering} title="注册 MCP 服务（连通性自检 + 远程安全扫描双卡点）" onClose={() => setRegistering(false)} width="max-w-2xl"
        footer={<><Btn v="ghost" onClick={() => setRegistering(false)}>取消</Btn><Btn onClick={() => void register()}>提交注册</Btn></>}>
        <div className="space-y-3">
          <div className="grid grid-cols-2 gap-3">
            <Field label="服务名称"><Input className="w-full" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
            <Field label="协议"><Select className="w-full" opts={["mcp-http", "mcp-sse", "openapi", "grpc"]} value={form.protocol} onChange={(e) => setForm({ ...form, protocol: e.target.value })} /></Field>
          </div>
          <Field label="服务地址" hint="注册后立即发起连通性自检；不可达则不允许进入上架流程">
            <Input className="w-full font-mono" placeholder="https://mcp.example.com/endpoint" value={form.endpoint} onChange={(e) => setForm({ ...form, endpoint: e.target.value })} />
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="鉴权类型"><Select className="w-full" opts={["none", "apikey", "oauth2", "mtls"]} value={form.authType} onChange={(e) => setForm({ ...form, authType: e.target.value })} /></Field>
            <Field label="风险标签（逗号分隔）"><Input className="w-full" placeholder="含个人信息,外网调用" value={form.riskTags} onChange={(e) => setForm({ ...form, riskTags: e.target.value })} /></Field>
          </div>
          <Field label="能力声明（JSON 数组）" hint='[{"name":"search","description":"查询","inputSchema":{},"riskLevel":"low"}]'>
            <Textarea className="w-full h-24 font-mono text-[11px]" value={form.capabilities} onChange={(e) => setForm({ ...form, capabilities: e.target.value })} />
          </Field>
          <Field label="接入凭证（JSON，加密存储，仅记录键名）">
            <Textarea className="w-full h-16 font-mono text-[11px]" value={form.credential} onChange={(e) => setForm({ ...form, credential: e.target.value })} />
          </Field>
        </div>
      </Modal>

      {/* 详情 */}
      <Modal open={!!detail} title={detail ? `${detail.name} · ${detail.protocol}` : ""} onClose={() => { setDetail(null); setInvokeResult(""); }} width="max-w-3xl">
        {detail && (
          <div className="text-xs space-y-4">
            <p className="text-ink-600">{detail.description}</p>
            <div className="grid grid-cols-4 gap-2">
              <div className="bg-ink-50 rounded p-2"><div className="text-ink-500 text-[11px]">健康状态</div><Tag t={HEALTH_LABEL[detail.healthStatus]} c={detail.healthStatus === "healthy" ? "green" : "red"} /></div>
              <div className="bg-ink-50 rounded p-2"><div className="text-ink-500 text-[11px]">SLA</div>{detail.sla.availability}% / {detail.sla.maxLatencyMs}ms</div>
              <div className="bg-ink-50 rounded p-2"><div className="text-ink-500 text-[11px]">鉴权</div>{detail.authType}</div>
              <div className="bg-ink-50 rounded p-2"><div className="text-ink-500 text-[11px]">最近拨测</div>{detail.lastCheck ? `${detail.lastCheck.latencyMs}ms` : "—"}</div>
            </div>

            <div className="bg-ink-50 rounded p-2 flex gap-2 items-start">
              <span className="text-ink-500 text-[11px] shrink-0">服务地址</span>
              <span className="font-mono text-ink-700 break-all">{detail.endpoint}</span>
            </div>
            <div className="flex gap-3 flex-wrap text-[11px] text-ink-500">
              <span>负责人 {detail.ownerName || "—"}</span>
              <span>可见范围 {detail.visibility}</span>
              <span>评分 {detail.rating || "—"}</span>
              <span>订阅 {detail.subscribeCount} · 调用 {detail.invokeCount}</span>
              {detail.dependencies.length > 0 && <span>依赖 {detail.dependencies.join("、")}</span>}
              {detail.credentialKeys.length > 0 && <span>凭证键 {detail.credentialKeys.join("、")}（值已加密）</span>}
              {detail.externalRef && <span>来源 {detail.externalRef.source}</span>}
            </div>

            <div>
              <div className="font-medium text-ink-700 mb-2">能力声明（{detail.capabilities.length}）</div>
              <table className="w-full text-xs">
                <thead><tr className="bg-ink-50 text-ink-500 text-left"><th className="px-2 py-1.5">工具</th><th className="px-2 py-1.5">说明</th><th className="px-2 py-1.5">入参 Schema</th><th className="px-2 py-1.5">风险</th></tr></thead>
                <tbody>
                  {detail.capabilities.map((c) => (
                    <tr key={c.name} className="border-t border-ink-100 align-top">
                      <td className="px-2 py-1.5 font-mono">{c.name}</td>
                      <td className="px-2 py-1.5">{c.description}</td>
                      <td className="px-2 py-1.5">
                        {c.inputSchema && Object.keys(c.inputSchema).length > 0
                          ? <pre className="text-[10px] text-ink-500 whitespace-pre-wrap break-all max-h-16 overflow-auto">{JSON.stringify(c.inputSchema)}</pre>
                          : <span className="text-ink-400">—</span>}
                      </td>
                      <td className="px-2 py-1.5"><Tag t={{ high: "高危", medium: "中危", low: "低危", info: "提示" }[c.riskLevel] ?? c.riskLevel} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div>
              <div className="font-medium text-ink-700 mb-2">健康拨测（最近 {detail.healthLogs.length} 条）
                <Btn v="text" size="sm" onClick={() => void act(() => mcpMarketApi.healthCheck(detail.id), "拨测完成")}>立即拨测</Btn>
              </div>
              {detail.healthLogs.slice(0, 5).map((h) => (
                <div key={h.id} className="flex gap-2 py-1 border-t border-ink-100 items-center">
                  <Tag t={HEALTH_LABEL[h.result] ?? h.result} c={h.result === "healthy" ? "green" : "red"} />
                  <span className="text-ink-500">{h.latencyMs}ms · {h.detail}</span>
                  <span className="ml-auto text-ink-400">{h.createdAt.slice(0, 16).replace("T", " ")}</span>
                </div>
              ))}
            </div>

            {detail.recentInvokes.length > 0 && (
              <div>
                <div className="font-medium text-ink-700 mb-2">调用审计（最近 {detail.recentInvokes.length} 条）</div>
                {detail.recentInvokes.slice(0, 5).map((i) => (
                  <div key={i.id} className="flex gap-2 py-1 border-t border-ink-100 items-center">
                    <Tag t={i.status === "success" ? "成功" : "失败"} c={i.status === "success" ? "green" : "red"} />
                    <span className="font-mono">{i.capability}</span>
                    <span className="text-ink-500">{i.caller} · {i.latencyMs}ms · {i.callerType}</span>
                    {i.flowRunId && <span className="text-ink-400">流程 {i.flowRunId}</span>}
                    <span className="ml-auto text-ink-400 font-mono">{i.traceId}</span>
                  </div>
                ))}
              </div>
            )}

            <div>
              <div className="font-medium text-ink-700 mb-2">扫描报告（{detail.scanReports.length}）</div>
              {detail.scanReports.slice(0, 3).map((r) => (
                <div key={r.id} className="flex items-center gap-2 py-1 border-t border-ink-100">
                  <Tag t={{ passed: "通过", blocked: "阻断", exempted: "已豁免" }[r.verdict]} c={r.verdict === "passed" ? "green" : r.verdict === "blocked" ? "red" : "amber"} />
                  <span className="text-ink-500">高危 {r.summary.critical} / 中危 {r.summary.major} / 低危 {r.summary.minor}</span>
                  <span className="ml-auto text-ink-400">{r.createdAt.slice(0, 16).replace("T", " ")}</span>
                </div>
              ))}
            </div>

            {detail.onlineStatus === "online" && (
              <div className="rounded-lg border border-ink-100 p-3">
                <div className="font-medium text-ink-700 mb-2">网关调用测试（经统一代理 + 审计埋点）</div>
                <div className="flex gap-2">
                  <Input placeholder="capability 名称" value={invokeForm.capability} onChange={(e) => setInvokeForm({ ...invokeForm, capability: e.target.value })} />
                  <Input className="flex-1 font-mono" placeholder='参数 JSON，如 {"q":"北京"}' value={invokeForm.params} onChange={(e) => setInvokeForm({ ...invokeForm, params: e.target.value })} />
                  <Btn size="sm" onClick={() => void invoke()}>调用</Btn>
                </div>
                {invokeResult && <pre className="mt-2 bg-slate-900 text-emerald-300 rounded p-3 text-[11px] max-h-40 overflow-auto">{invokeResult}</pre>}
              </div>
            )}

            <div className="flex gap-2 pt-2 border-t border-ink-100 flex-wrap">
              <Btn size="sm" v="secondary" onClick={() => setConfigFor({ id: detail.id, name: detail.name })}>生成标准配置</Btn>
              <Btn size="sm" onClick={() => void install(detail.id)}>下载</Btn>
              {detail.onlineStatus === "online" && <Btn size="sm" onClick={() => void act(() => mcpMarketApi.subscribe(detail.id), "已订阅，凭证已生成")}>订阅绑定</Btn>}
              {canEdit && detail.onlineStatus !== "online" && <Btn size="sm" onClick={() => void act(() => mcpMarketApi.online(detail.id), "已上架")}>上架</Btn>}
              {canEdit && detail.onlineStatus === "online" && <>
                <Btn size="sm" v="secondary" onClick={() => void act(() => mcpMarketApi.offline(detail.id, "soft"), "已软下架（存量绑定继续可用）")}>软下架</Btn>
                <Btn size="sm" v="danger" onClick={() => void act(() => mcpMarketApi.offline(detail.id, "hard"), "已硬下架（存量解绑 + 引用流程降级）")}>硬下架</Btn>
              </>}
            </div>
          </div>
        )}
      </Modal>

      {externalOpen && <ExternalMarketPanel kind="mcp" onClose={() => setExternalOpen(false)} onImported={reload} />}
      {configFor && <McpConfigPreview serviceId={configFor.id} serviceName={configFor.name} onClose={() => setConfigFor(null)} />}
    </div>
  );
}
