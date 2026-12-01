import { useState } from "react";
import { securityCenterApi } from "@/api";
import type { ScanReport } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { useAuth } from "@/store/auth";
import { Btn, Card, Empty, Field, Modal, Select, Stat, Tag, Textarea } from "@/components/ui";
import { cx } from "@/lib/cx";

const SCENE_LABEL: Record<string, string> = { skill_package: "Skill 包", mcp_service: "MCP 服务", flow_content: "流程内容" };
const VERDICT_LABEL: Record<string, string> = { passed: "通过", blocked: "阻断", exempted: "已豁免" };
const LEVEL_TONE: Record<string, "red" | "amber" | "gray" | "blue"> = { critical: "red", major: "amber", minor: "gray", info: "blue" };

export function SecurityCenter() {
  const [scene, setScene] = useState("");
  const { data, reload } = useAsync(() => securityCenterApi.list(scene), [scene], [] as ScanReport[]);
  const { data: exemptions, reload: reloadExemptions } = useAsync(() => securityCenterApi.exemptions(), [], []);
  const [detail, setDetail] = useState<ScanReport | null>(null);
  const [scanning, setScanning] = useState(false);
  const [scanForm, setScanForm] = useState({ scene: "flow_content", content: "" });
  const { toast } = useApp();
  const { user } = useAuth();
  const isAdmin = user?.role === "管理员";

  const blocked = data.filter((r) => r.verdict === "blocked").length;
  const criticalTotal = data.reduce((sum, r) => sum + r.summary.critical, 0);

  const runScan = async () => {
    try {
      const report = await securityCenterApi.scan({ scene: scanForm.scene, targetRef: { id: "manual", name: "手动扫描" }, content: scanForm.content });
      setScanning(false);
      setDetail(report);
      toast(`扫描完成：${VERDICT_LABEL[report.verdict]}`);
      reload();
    } catch (err) { toast(err instanceof Error ? err.message : "扫描失败"); }
  };

  const exempt = async (fingerprint: string, targetKey: string) => {
    const reason = window.prompt("请输入豁免理由（仅中低危可申请，留存审批记录）");
    if (!reason) return;
    try {
      await securityCenterApi.exempt({ fingerprint, targetKey, reason });
      toast("豁免已记录");
      if (detail) setDetail(await securityCenterApi.detail(detail.id));
      reload(); reloadExemptions();
    } catch (err) { toast(err instanceof Error ? err.message : "豁免失败"); }
  };

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-4 gap-4">
        <Stat label="扫描报告总数" value={data.length} />
        <Stat label="阻断（含未豁免高危）" value={blocked} up={false} />
        <Stat label="高危漏洞累计" value={criticalTotal} up={false} />
        <Stat label="生效豁免" value={exemptions.length} hint="默认 90 天到期复审" />
      </div>

      <Card title="扫描报告"
        extra={<div className="flex gap-2">
          {["", "skill_package", "mcp_service", "flow_content"].map((s) => (
            <button key={s} onClick={() => setScene(s)}
              className={cx("px-3 h-7 rounded-full text-xs border", scene === s ? "bg-brand-500 text-white border-brand-500" : "bg-white border-ink-300")}>
              {s ? SCENE_LABEL[s] : "全部"}
            </button>
          ))}
          <Btn size="sm" onClick={() => setScanning(true)}>手动扫描</Btn>
        </div>}>
        {data.length === 0 ? <Empty text="暂无扫描报告" /> : (
          <table className="w-full text-xs">
            <thead><tr className="bg-ink-50 text-ink-500 text-left">
              <th className="px-3 py-2">场景</th><th className="px-3 py-2">扫描对象</th><th className="px-3 py-2">结论</th>
              <th className="px-3 py-2">高危/中危/低危/提示</th><th className="px-3 py-2">耗时</th><th className="px-3 py-2">时间</th>
            </tr></thead>
            <tbody>
              {data.map((r) => (
                <tr key={r.id} className="border-t border-ink-100 hover:bg-ink-50 cursor-pointer" onClick={() => setDetail(r)}>
                  <td className="px-3 py-2">{SCENE_LABEL[r.scene]}</td>
                  <td className="px-3 py-2">{r.targetRef.name ?? r.targetRef.id}</td>
                  <td className="px-3 py-2"><Tag t={VERDICT_LABEL[r.verdict]} c={r.verdict === "passed" ? "green" : r.verdict === "blocked" ? "red" : "amber"} /></td>
                  <td className="px-3 py-2 tabular-nums">{r.summary.critical} / {r.summary.major} / {r.summary.minor} / {r.summary.info}</td>
                  <td className="px-3 py-2 text-ink-500">{r.durationMs}ms</td>
                  <td className="px-3 py-2 text-ink-500">{r.createdAt.slice(0, 16).replace("T", " ")}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>

      <Card title="豁免审批记录">
        {exemptions.length === 0 ? <Empty text="暂无豁免记录" /> : (
          <table className="w-full text-xs">
            <thead><tr className="bg-ink-50 text-ink-500 text-left"><th className="px-3 py-2">漏洞指纹</th><th className="px-3 py-2">对象</th><th className="px-3 py-2">理由</th><th className="px-3 py-2">审批人</th><th className="px-3 py-2">到期时间</th></tr></thead>
            <tbody>
              {exemptions.map((e) => (
                <tr key={e.id} className="border-t border-ink-100">
                  <td className="px-3 py-2 font-mono">{e.fingerprint}</td>
                  <td className="px-3 py-2">{e.targetKey}</td>
                  <td className="px-3 py-2">{e.reason}</td>
                  <td className="px-3 py-2">{e.approver}</td>
                  <td className="px-3 py-2 text-ink-500">{e.expiresAt.slice(0, 10)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>

      <Modal open={scanning} title="手动安全扫描" onClose={() => setScanning(false)}
        footer={<><Btn v="ghost" onClick={() => setScanning(false)}>取消</Btn><Btn onClick={() => void runScan()}>开始扫描</Btn></>}>
        <div className="space-y-3">
          <Field label="扫描场景">
            <Select className="w-full" opts={["flow_content", "skill_package"]} value={scanForm.scene} onChange={(e) => setScanForm({ ...scanForm, scene: e.target.value })} />
          </Field>
          <Field label="待扫描内容" hint="流程内容场景检查敏感信息与不合规内容；Skill 包场景检查脚本风险/硬编码密钥/依赖漏洞">
            <Textarea className="w-full h-40 font-mono text-[11px]" value={scanForm.content} onChange={(e) => setScanForm({ ...scanForm, content: e.target.value })} />
          </Field>
        </div>
      </Modal>

      <Modal open={!!detail} title={detail ? `扫描报告 ${detail.id}` : ""} onClose={() => setDetail(null)} width="max-w-3xl">
        {detail && (
          <div className="text-xs space-y-3">
            <div className="grid grid-cols-4 gap-2">
              <div className="bg-ink-50 rounded p-2"><div className="text-ink-500 text-[11px]">场景</div>{SCENE_LABEL[detail.scene]}</div>
              <div className="bg-ink-50 rounded p-2"><div className="text-ink-500 text-[11px]">结论</div><Tag t={VERDICT_LABEL[detail.verdict]} c={detail.verdict === "passed" ? "green" : detail.verdict === "blocked" ? "red" : "amber"} /></div>
              <div className="bg-ink-50 rounded p-2"><div className="text-ink-500 text-[11px]">扫描器</div>v{detail.scannerVersion}</div>
              <div className="bg-ink-50 rounded p-2"><div className="text-ink-500 text-[11px]">耗时</div>{detail.durationMs}ms</div>
            </div>
            <table className="w-full text-xs">
              <thead><tr className="bg-ink-50 text-ink-500 text-left"><th className="px-2 py-1.5">等级</th><th className="px-2 py-1.5">问题</th><th className="px-2 py-1.5">位置</th><th className="px-2 py-1.5">修复建议</th><th className="px-2 py-1.5"></th></tr></thead>
              <tbody>
                {detail.findings.map((f) => (
                  <tr key={f.vulnId} className="border-t border-ink-100">
                    <td className="px-2 py-1.5"><Tag t={f.levelLabel} c={LEVEL_TONE[f.level]} /></td>
                    <td className="px-2 py-1.5">{f.title}{f.exempted && <Tag t="已豁免" c="amber" dot={false} />}</td>
                    <td className="px-2 py-1.5 text-ink-500">{f.location || "—"}</td>
                    <td className="px-2 py-1.5 text-ink-600">{f.suggestion}</td>
                    <td className="px-2 py-1.5">
                      {isAdmin && !f.exempted && (f.level === "major" || f.level === "minor") && (
                        <Btn v="text" size="sm" onClick={() => void exempt(f.fingerprint, detail.targetKey)}>豁免</Btn>
                      )}
                    </td>
                  </tr>
                ))}
                {detail.findings.length === 0 && <tr><td colSpan={5} className="px-2 py-6 text-center text-ink-500">未发现问题</td></tr>}
              </tbody>
            </table>
          </div>
        )}
      </Modal>
    </div>
  );
}
