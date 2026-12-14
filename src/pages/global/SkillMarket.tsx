import { MarketList } from "@/components/business/MarketList";
import { useState } from "react";
import { skillHubApi } from "@/api";
import type { HubSkill, HubSkillDetail } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { useAuth } from "@/store/auth";
import { ExternalMarketPanel } from "@/components/business/ExternalMarketPanel";
import { SkillMdPreview } from "@/components/business/SkillMdPreview";
import { Btn, Card, Empty, Field, Input, Modal, Select, Tag, Textarea } from "@/components/ui";
import { cx } from "@/lib/cx";

const CATEGORIES = ["全部", "规范类", "执行类", "工具类", "断言类", "用例生成类"];
const CATEGORY_CODE: Record<string, string> = { 规范类: "spec", 执行类: "executor", 工具类: "tool", 断言类: "assertion", 用例生成类: "case_gen" };
const ONLINE_LABEL: Record<string, string> = { draft: "草稿", online: "已上架", soft_offline: "软下架", hard_offline: "硬下架" };
const SCAN_LABEL: Record<string, string> = { pending: "待扫描", passed: "扫描通过", failed: "扫描未通过", exempted: "已豁免" };
const RISK_LABEL: Record<string, string> = { high: "高危", medium: "中危", low: "低危", info: "提示" };
const VERSION_TAG_LABEL: Record<string, string> = { beta: "测试版", stable: "稳定版", archived: "归档版" };

export function SkillMarket() {
  const [library, setLibrary] = useState(false);
  return <div>
    <div className="flex gap-2 mb-4">
      <Btn v={library ? "secondary" : "primary"} onClick={() => setLibrary(false)}>项目可执行技能</Btn>
      <Btn v={library ? "primary" : "secondary"} onClick={() => setLibrary(true)}>技能包与发布管理</Btn>
    </div>
    {library ? <PackageLibrary /> : <MarketList isMcp={false} executableOnly />}
  </div>;
}

const DESIGN_PACKAGES = new Set(["SK-builtin-frontend-design", "SK-builtin-web-design-guidelines", "SK-builtin-prototype"]);

function PackageLibrary() {
  const [category, setCategory] = useState("全部");
  const [lLevel, setLLevel] = useState("");
  const [keyword, setKeyword] = useState("");
  const { data, reload } = useAsync(
    () => skillHubApi.list({ category: CATEGORY_CODE[category] ?? "", lLevel, keyword }),
    [category, lLevel, keyword], [] as HubSkill[]);
  const [detail, setDetail] = useState<HubSkillDetail | null>(null);
  const [skillMdFor, setSkillMdFor] = useState<{ id: string; name: string } | null>(null);
  const [creating, setCreating] = useState(false);
  const [externalOpen, setExternalOpen] = useState(false);
  const [form, setForm] = useState({ name: "", description: "", category: "executor", lLevel: "L1", visibility: "team", content: "", rules: "[]", specDoc: "" });
  const [feedback, setFeedback] = useState({ rating: 5, comment: "" });
  const { toast } = useApp();
  const { user } = useAuth();
  const canEdit = user?.role === "管理员" || user?.role === "开发者";
  const isAdmin = user?.role === "管理员";

  const openDetail = async (id: string) => setDetail(await skillHubApi.detail(id));

  const create = async () => {
    let rules;
    try { rules = JSON.parse(form.rules); } catch { toast("规则必须是合法 JSON 数组"); return; }
    try {
      await skillHubApi.create({ ...form, tags: [], rules });
      setCreating(false);
      setForm({ name: "", description: "", category: "executor", lLevel: "L1", visibility: "team", content: "", rules: "[]", specDoc: "" });
      toast("Skill 已创建并触发安全扫描");
      reload();
    } catch (err) { toast(err instanceof Error ? err.message : "创建失败"); }
  };

  const act = async (fn: () => Promise<unknown>, msg: string) => {
    try { await fn(); toast(msg); if (detail) await openDetail(detail.id); reload(); }
    catch (err) { toast(err instanceof Error ? err.message : "操作失败"); }
  };

  const install = async (id: string) => {
    try {
      const r = await skillHubApi.install(id, "local");
      toast("已下载到 " + r.file);
    } catch (err) {
      toast(err instanceof Error ? err.message : "下载失败（可能后端无写权限，可改用安装脚本）");
    }
  };

  const design = data.filter(s => DESIGN_PACKAGES.has(s.id));
  const packageCard = (s: HubSkill) => (
<Card key={s.id}>
              <div className="flex justify-between items-start">
                <div className="font-medium text-sm">{s.name}</div>
                <Tag t={ONLINE_LABEL[s.onlineStatus] ?? s.onlineStatus} c={s.onlineStatus === "online" ? "green" : s.onlineStatus === "hard_offline" ? "red" : "gray"} />
              </div>
              <div className="text-xs text-ink-500 mt-1 h-8 line-clamp-2">{s.description}</div>
              <div className="flex gap-1.5 mt-2 flex-wrap">
                <Tag t={s.categoryLabel} c="blue" />
                <Tag t={s.lLevel} c={s.lLevel === "L3" ? "green" : s.lLevel === "L2" ? "amber" : "gray"} />
                <Tag t={RISK_LABEL[s.riskLevel] ?? s.riskLevel} />
                <Tag t={SCAN_LABEL[s.scanStatus] ?? s.scanStatus} dot={false} />
                {s.id.startsWith("SK-builtin-") && <Tag t="平台内置" c="green" dot={false} />}
                {s.tags.includes("外部导入") && <Tag t="外部导入" c="blue" dot={false} />}
              </div>
              <div className="flex justify-between items-center mt-3">
                <span className="text-[11px] text-ink-500">
                  {s.currentVersion} · 订阅 {s.subscribeCount} · {s.rating ? `${s.rating} 分` : "暂无评分"}
                </span>
                <div className="flex gap-1">
                  <Btn v="text" size="sm" onClick={() => void install(s.id)}>下载</Btn>
                  <Btn v="ghost" onClick={() => void openDetail(s.id)}>详情</Btn>
                </div>
              </div>
            </Card>
  );

  return (
    <div>
      <div className="flex gap-2 mb-4 items-center">
        {CATEGORIES.map((c) => (
          <button key={c} onClick={() => setCategory(c)}
            className={cx("px-3 h-7 rounded-full text-xs border", category === c ? "bg-brand-500 text-white border-brand-500" : "bg-white border-ink-300")}>{c}</button>
        ))}
        <Select opts={["", "L1", "L2", "L3"]} value={lLevel} onChange={(e) => setLLevel(e.target.value)} className="h-7" />
        <div className="flex-1" />
        <Input placeholder="搜索名称/描述" value={keyword} onChange={(e) => setKeyword(e.target.value)} />
        <Btn v="secondary" onClick={() => setExternalOpen(true)}>接入外部市场</Btn>
        {canEdit && <Btn onClick={() => setCreating(true)}>发布 Skill</Btn>}
      </div>

      {data.length === 0 ? <Card><Empty text="市场中暂无 Skill，点击右上角「发布 Skill」创建" /></Card> : (
        <div className="grid grid-cols-3 gap-4">
          {data.filter(s => !DESIGN_PACKAGES.has(s.id)).map(packageCard)}
          {design.length > 0 && <Card title="设计与原型工具">
            <details><summary className="cursor-pointer text-sm">查看 {design.length} 个技能包</summary>
              <div className="mt-3 space-y-2">{design.map(packageCard)}</div>
            </details>
          </Card>}
        </div>
      )}

      {/* 发布向导 */}
      <Modal open={creating} title="发布 Skill（提交后自动触发安全扫描）" onClose={() => setCreating(false)} width="max-w-2xl"
        footer={<><Btn v="ghost" onClick={() => setCreating(false)}>取消</Btn><Btn onClick={() => void create()}>提交并扫描</Btn></>}>
        <div className="space-y-3">
          <div className="grid grid-cols-2 gap-3">
            <Field label="名称"><Input className="w-full" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
            <Field label="分类">
              <Select className="w-full" opts={["executor", "spec", "tool", "assertion", "case_gen"]} value={form.category}
                onChange={(e) => setForm({ ...form, category: e.target.value })} />
            </Field>
            <Field label="L 分级"><Select className="w-full" opts={["L1", "L2", "L3"]} value={form.lLevel} onChange={(e) => setForm({ ...form, lLevel: e.target.value })} /></Field>
            <Field label="可见性"><Select className="w-full" opts={["private", "team", "public"]} value={form.visibility} onChange={(e) => setForm({ ...form, visibility: e.target.value })} /></Field>
          </div>
          <Field label="描述"><Textarea className="w-full h-16" value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></Field>
          <Field label="内容（prompt / 脚本 / 规范文本）" hint="提交即触发安全扫描：脚本风险、恶意代码、硬编码密钥、依赖漏洞、越权逻辑">
            <Textarea className="w-full h-32 font-mono text-[11px]" value={form.content} onChange={(e) => setForm({ ...form, content: e.target.value })} />
          </Field>
          {form.category === "spec" && (
            <Field label="校验规则（JSON 数组，规范类必填）" hint={"[{\"ruleId\":\"R1\",\"name\":\"必须包含验收标准\",\"severity\":\"blocker\",\"implementation\":{\"type\":\"engine\",\"expression\":\"contains('验收标准')\"}}]"}>
              <Textarea className="w-full h-28 font-mono text-[11px]" value={form.rules} onChange={(e) => setForm({ ...form, rules: e.target.value })} />
            </Field>
          )}
        </div>
      </Modal>

      {/* 详情抽屉 */}
      <Modal open={!!detail} title={detail ? `${detail.name} · ${detail.categoryLabel}` : ""} onClose={() => setDetail(null)} width="max-w-3xl">
        {detail && (
          <div className="text-xs space-y-4">
            <p className="text-ink-600 leading-relaxed">{detail.description}</p>
            <div className="grid grid-cols-4 gap-2">
              <div className="bg-ink-50 rounded p-2"><div className="text-ink-500 text-[11px]">L 分级</div>{detail.lLevel}</div>
              <div className="bg-ink-50 rounded p-2"><div className="text-ink-500 text-[11px]">可见性</div>{detail.visibility}</div>
              <div className="bg-ink-50 rounded p-2"><div className="text-ink-500 text-[11px]">风险等级</div><Tag t={RISK_LABEL[detail.riskLevel] ?? detail.riskLevel} /></div>
              <div className="bg-ink-50 rounded p-2"><div className="text-ink-500 text-[11px]">上架状态</div><Tag t={ONLINE_LABEL[detail.onlineStatus] ?? detail.onlineStatus} /></div>
            </div>

            {detail.specDoc && <div><div className="font-medium text-ink-700 mb-1">规范文档</div><pre className="bg-ink-50 rounded p-3 whitespace-pre-wrap max-h-32 overflow-auto">{detail.specDoc}</pre></div>}

            {(() => {
              const cur = detail.versions.find((v) => v.version === detail.currentVersion);
              return cur?.content ? (
                <div>
                  <div className="flex items-center justify-between mb-1">
                    <div className="font-medium text-ink-700">技能内容（当前版本 {cur.version}）</div>
                    <span className="text-[11px] text-ink-400">{cur.publishedBy} · {cur.publishedAt.slice(0, 16).replace("T", " ")}</span>
                  </div>
                  <pre className="bg-ink-50 rounded p-3 whitespace-pre-wrap max-h-64 overflow-auto font-mono text-[11px] leading-relaxed">{cur.content}</pre>
                  {cur.changelog && <div className="text-[11px] text-ink-500 mt-1">更新说明：{cur.changelog}</div>}
                </div>
              ) : null;
            })()}

            {isAdmin && (
              <div>
                <div className="font-medium text-ink-700 mb-2">版本列表</div>
                <table className="w-full text-xs">
                  <thead><tr className="bg-ink-50 text-ink-500 text-left"><th className="px-2 py-1.5">版本</th><th className="px-2 py-1.5">标记</th><th className="px-2 py-1.5">扫描结论</th><th className="px-2 py-1.5">发布时间</th><th className="px-2 py-1.5">操作</th></tr></thead>
                  <tbody>
                    {detail.versions.map((v) => (
                      <tr key={v.id} className="border-t border-ink-100">
                        <td className="px-2 py-1.5 font-mono">{v.version}{v.version === detail.currentVersion && " ←当前"}</td>
                        <td className="px-2 py-1.5"><Tag t={VERSION_TAG_LABEL[v.tag]} c={v.tag === "stable" ? "green" : v.tag === "beta" ? "amber" : "gray"} /></td>
                        <td className="px-2 py-1.5"><Tag t={{ passed: "通过", blocked: "阻断", exempted: "已豁免" }[v.scanVerdict] ?? v.scanVerdict} c={v.scanVerdict === "passed" ? "green" : v.scanVerdict === "blocked" ? "red" : "amber"} /></td>
                        <td className="px-2 py-1.5 text-ink-500">{v.publishedAt.slice(0, 16).replace("T", " ")}</td>
                        <td className="px-2 py-1.5">
                          {canEdit && v.tag === "beta" && <Btn v="text" size="sm" onClick={() => void act(() => skillHubApi.tagVersion(detail.id, v.version, "stable"), "已标记稳定版")}>标记 stable</Btn>}
                          {canEdit && v.tag === "stable" && v.version !== detail.currentVersion && <Btn v="text" size="sm" onClick={() => void act(() => skillHubApi.rollback(detail.id, v.version), "已回滚")}>回滚到此版</Btn>}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {detail.versions.some((v) => v.rules.length > 0) && (
              <div>
                <div className="font-medium text-ink-700 mb-2">校验规则（当前版本）</div>
                <table className="w-full text-xs">
                  <thead><tr className="bg-ink-50 text-ink-500 text-left"><th className="px-2 py-1.5">规则</th><th className="px-2 py-1.5">严重度</th><th className="px-2 py-1.5">类型</th></tr></thead>
                  <tbody>
                    {(detail.versions.find((v) => v.version === detail.currentVersion)?.rules ?? []).map((r) => (
                      <tr key={r.ruleId} className="border-t border-ink-100">
                        <td className="px-2 py-1.5">{r.name}</td>
                        <td className="px-2 py-1.5"><Tag t={{ blocker: "阻断", major: "中危", minor: "低危", suggest: "建议" }[r.severity] ?? r.severity} c={r.severity === "blocker" ? "red" : r.severity === "major" ? "amber" : "gray"} /></td>
                        <td className="px-2 py-1.5">{{ engine: "规则引擎", prompt: "语义提示", assertion: "断言" }[r.implementation.type]}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            <div>
              <div className="font-medium text-ink-700 mb-2">扫描报告（{detail.scanReports.length}）</div>
              {detail.scanReports.slice(0, 3).map((r) => (
                <div key={r.id} className="flex items-center gap-2 py-1 border-t border-ink-100">
                  <Tag t={{ passed: "通过", blocked: "阻断", exempted: "已豁免" }[r.verdict]} c={r.verdict === "passed" ? "green" : r.verdict === "blocked" ? "red" : "amber"} />
                  <span className="text-ink-500">高危 {r.summary.critical} / 中危 {r.summary.major} / 低危 {r.summary.minor} / 提示 {r.summary.info}</span>
                  <span className="ml-auto text-ink-400">{r.createdAt.slice(0, 16).replace("T", " ")}</span>
                </div>
              ))}
            </div>

            <div className="flex gap-2 pt-2 border-t border-ink-100">
              {detail.onlineStatus === "online" && <Btn size="sm" onClick={() => void act(() => skillHubApi.subscribe(detail.id), "已订阅，凭证已生成")}>订阅引用</Btn>}
              <Btn size="sm" v="secondary" onClick={() => setSkillMdFor({ id: detail.id, name: detail.name })}>生成 SKILL.md</Btn>
              <Btn size="sm" onClick={() => void install(detail.id)}>下载</Btn>
              {canEdit && detail.onlineStatus !== "online" && <Btn size="sm" onClick={() => void act(() => skillHubApi.online(detail.id), "已上架")}>上架</Btn>}
              {canEdit && detail.onlineStatus === "online" && <>
                <Btn size="sm" v="secondary" onClick={() => void act(() => skillHubApi.offline(detail.id, "soft"), "已软下架（存量引用继续可用）")}>软下架</Btn>
                <Btn size="sm" v="danger" onClick={() => void act(() => skillHubApi.offline(detail.id, "hard"), "已硬下架（引用流程自动降级）")}>硬下架</Btn>
              </>}
            </div>

            <div>
              <div className="font-medium text-ink-700 mb-2">评价反馈（{detail.feedback.length}）</div>
              {detail.feedback.slice(0, 5).map((f) => (
                <div key={f.id} className="py-1 border-t border-ink-100 text-ink-600">{f.userName} · {f.rating} 分 · {f.comment || "（无留言）"}</div>
              ))}
              <div className="flex gap-2 mt-2 items-center">
                <Select opts={["5", "4", "3", "2", "1"]} value={String(feedback.rating)} onChange={(e) => setFeedback({ ...feedback, rating: Number(e.target.value) })} />
                <Input className="flex-1" placeholder="使用反馈（反哺规则迭代与市场评分）" value={feedback.comment} onChange={(e) => setFeedback({ ...feedback, comment: e.target.value })} />
                <Btn size="sm" onClick={() => void act(async () => { await skillHubApi.feedback(detail!.id, { ...feedback, category: "suggestion" }); setFeedback({ rating: 5, comment: "" }); }, "反馈已提交")}>提交</Btn>
              </div>
            </div>
          </div>
        )}
      </Modal>

      {skillMdFor && <SkillMdPreview skillId={skillMdFor.id} skillName={skillMdFor.name} onClose={() => setSkillMdFor(null)} />}
      {externalOpen && <ExternalMarketPanel kind="skill" onClose={() => setExternalOpen(false)} onImported={reload} />}
    </div>
  );
}
