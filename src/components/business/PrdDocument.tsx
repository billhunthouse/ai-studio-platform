/** 产品文档视图：展示符合《需求文档规范》的 PRD（含质量门禁与追溯矩阵）。 */

import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { prdApi } from "@/api/prd";
import type { PrdDoc } from "@/api/prd";
import { useApp } from "@/store/app";
import { Card, Icon, Modal, Tag, Table } from "@/components/ui";
import { cx } from "@/lib/cx";
import { traceHref } from "@/lib/traceLinks";

const LAYER_CN: Record<string, string> = {
  page: "功能页面", api: "接口", code_artifact: "实现代码", table: "数据表",
};

const SEVERITY_TONE: Record<string, "red" | "amber" | "gray"> = {
  高: "red", 中: "amber", 低: "gray",
};

function Section({ no, title, subtitle, children, defaultOpen = true }: {
  no: number; title: string; subtitle?: string; children: React.ReactNode; defaultOpen?: boolean;
}) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <Card className="overflow-hidden">
      <button onClick={() => setOpen(!open)}
        className="flex w-full items-center gap-3 px-5 py-3 text-left hover:bg-ink-50/50">
        <span className="grid h-6 w-6 shrink-0 place-items-center rounded-md bg-brand-50 text-[11px] font-bold text-brand-600">
          {no}
        </span>
        <span className="text-[13px] font-semibold text-ink-900">{title}</span>
        {subtitle && <span className="text-[11px] text-ink-400">{subtitle}</span>}
        <Icon name={open ? "chevron-down" : "chevron-right"} size={14}
          className="ml-auto shrink-0 text-ink-400" />
      </button>
      {open && <div className="border-t border-ink-100 px-5 py-4">{children}</div>}
    </Card>
  );
}

function Evidence({ text }: { text: string }) {
  if (!text) return null;
  return <span className="ml-2 text-[10px] text-ink-400" title={text}>〔{text}〕</span>;
}

const TYPE_CN: Record<string, { label: string; tone: "green" | "red" | "amber" | "blue" | "gray" }> = {
  positive: { label: "正向", tone: "green" },
  negative: { label: "负向", tone: "red" },
  boundary: { label: "边界", tone: "amber" },
  checklist: { label: "清单", tone: "blue" },
};

export function PrdDocument({ doc, domain, coverage, generatedAt, projectId, requirementId }: {
  doc: PrdDoc; domain: string; coverage: number; generatedAt: string; projectId?: string;
  /** 传入后验收标准勾选会持久化到后端（不传则仅本地勾选，刷新丢失） */
  requirementId?: string;
}) {
  const s = doc.sections;
  const navigate = useNavigate();
  const { toast } = useApp();
  const [expandedTable, setExpandedTable] = useState<string | null>(null);
  const [checked, setChecked] = useState<Record<string, boolean>>({});
  /** 覆盖与缺口：多实体层的实体选择器（点击卡片弹出，逐个跳转） */
  const [layerPicker, setLayerPicker] = useState<{
    layer: string; entities: Array<{ id: string; name: string }>;
  } | null>(null);

  const goEntity = (type: string, id: string) => {
    if (!projectId) return;
    navigate(traceHref(type, id, projectId));
  };

  /** 验收标准点击跳转：用例列表按本需求过滤，只展示关联用例 */
  const caseLinkable = !!projectId && !!requirementId;
  const goCases = () => {
    if (!caseLinkable) return;
    navigate(`/project/${projectId}/testcases?requirement=${encodeURIComponent(requirementId!)}`);
  };

  /** 追溯矩阵：按层跳转到对应模块页面（需求/用例层带上本需求上下文） */
  const traceRowHref = (layer: string): string | null => {
    if (!projectId) return null;
    const rid = encodeURIComponent(requirementId ?? "");
    if (/用例|case/i.test(layer)) return `/project/${projectId}/testcases?requirement=${rid}`;
    if (/需求|requirement/i.test(layer)) return `/project/${projectId}/trace/panorama?requirementId=${rid}`;
    if (/页面|page/i.test(layer)) return `/project/${projectId}/webui`;
    if (/接口|api/i.test(layer)) return `/project/${projectId}/api`;
    if (/代码|code|artifact/i.test(layer)) return `/project/${projectId}/trace/files`;
    if (/数据表|table|schema/i.test(layer)) return `/project/${projectId}/trace/topology`;
    return null;
  };

  /** AC 勾选：本地乐观更新；有 requirementId 时持久化，失败回滚 */
  const toggleAc = (acId: string, value: boolean) => {
    setChecked((prev) => ({ ...prev, [acId]: value }));
    if (!requirementId) return;
    prdApi.checkAcceptance(requirementId, { [acId]: value }).catch((e: unknown) => {
      setChecked((prev) => ({ ...prev, [acId]: !value }));
      toast(e instanceof Error ? e.message : "勾选保存失败");
    });
  };

  let seq = 0;
  const no = () => ++seq;
  const q = s.quality;
  const tb = s.traceability;

  return (
    <div className="space-y-3">
      {/* 文档头 */}
      <div className="rounded-card border border-brand-100 bg-gradient-to-r from-brand-50/70 to-white px-5 py-4">
        <div className="flex flex-wrap items-center gap-2">
          <span className="rounded-md bg-brand-500 px-2 py-0.5 text-[10px] font-bold text-white">产品需求文档 · PRD</span>
          <Tag t={domain} c="blue" />
          <Tag t={`${coverage}/4 层覆盖`} c={coverage === 4 ? "green" : "amber"} />
          {q && <Tag t={`规范符合度 ${q.score} 分 · ${q.grade} 级`} c={q.score >= 90 ? "green" : q.score >= 75 ? "amber" : "red"} />}
          {s.docInfo && <Tag t={s.docInfo.version} c="gray" dot={false} />}
          <span className="ml-auto text-[10px] text-ink-400">
            规范化 · {new Date(generatedAt).toLocaleString("zh-CN")}
          </span>
        </div>
      </div>

      {/* 1 文档信息 */}
      {s.docInfo && (
        <Section no={no()} title="文档信息" subtitle={`${s.docInfo.docId} · ${s.docInfo.version}`}>
          <div>
            <div className="mb-1.5 text-[11px] font-semibold text-ink-700">变更记录</div>
            <Table
              cols={["版本", "日期", "作者", "变更摘要"]}
              rows={s.docInfo.changeLog.map((c) => [
                <span className="font-mono text-[11px] font-medium text-ink-700">{c.version}</span>,
                c.at, c.author,
                <span className="text-[11px] leading-5 text-ink-600">{c.summary}</span>,
              ])}
            />
          </div>
        </Section>
      )}

      {/* 2 概述 */}
      <Section no={no()} title="需求概述" subtitle={`${s.overview.id} · ${s.overview.priority}`}>
        <div className="space-y-3">
          <div className="flex flex-wrap items-center gap-2">
            <Tag t={s.overview.priority} c={s.overview.priority === "P0" ? "red" : "amber"} />
            <Tag t={s.overview.status} c="green" />
            <span className="text-[11px] text-ink-500">负责人 {s.overview.owner}</span>
            <span className="text-[10px] text-ink-400">来源 {s.overview.sourceDoc}</span>
          </div>
          {s.overview.problem && (
            <div>
              <div className="text-[11px] font-semibold text-ink-700">业务痛点</div>
              <p className="mt-1 text-[12px] leading-6 text-ink-600">{s.overview.problem}</p>
            </div>
          )}
          <div>
            <div className="text-[11px] font-semibold text-ink-700">背景</div>
            <p className="mt-1 text-[12px] leading-6 text-ink-600">{s.overview.background}</p>
          </div>
          <div>
            <div className="text-[11px] font-semibold text-ink-700">目标</div>
            <p className="mt-1 text-[12px] leading-6 text-ink-600">{s.overview.goal}</p>
          </div>
          {s.overview.businessValue && (
            <div className="rounded-lg border border-emerald-200 bg-emerald-50/50 px-3 py-2.5">
              <div className="text-[11px] font-semibold text-emerald-800">业务价值（量化）</div>
              <p className="mt-1 text-[12px] leading-5 text-emerald-900">{s.overview.businessValue}</p>
            </div>
          )}
          {s.overview.consequence && (
            <div className="rounded-lg border border-amber-200 bg-amber-50/50 px-3 py-2.5">
              <div className="text-[11px] font-semibold text-amber-800">不做 / 失效的后果</div>
              <p className="mt-1 text-[12px] leading-5 text-amber-900">{s.overview.consequence}</p>
            </div>
          )}
          {/* 精简合并：术语表 / 用户故事 / 业务流程与状态机不再单独成章，紧凑并入概述 */}
          {s.userStories.length > 0 && (
            <div>
              <div className="text-[11px] font-semibold text-ink-700">用户故事（{s.userStories.length} 条）</div>
              <div className="mt-1 space-y-1">
                {s.userStories.map((us, i) => {
                  const benefit = (us.benefit || "").trim();
                  const meaningful = benefit.length > 0 && !/按需求描述实现对应能力/.test(benefit);
                  return (
                    <div key={i} className="flex flex-wrap items-center gap-2 rounded-lg border border-line px-3 py-1.5">
                      <Tag t={us.role} c="gray" dot={false} />
                      <span className="text-[12px] font-medium text-ink-800">{us.want}</span>
                      {meaningful && <span className="text-[11px] text-ink-500">→ {benefit}</span>}
                    </div>
                  );
                })}
              </div>
            </div>
          )}
          {s.flows.length > 0 && (
            <div>
              <div className="text-[11px] font-semibold text-ink-700">业务流程</div>
              <div className="mt-1 rounded-lg border border-brand-100 bg-brand-50/40 px-3 py-2">
                {s.flows.map((f, i) => (
                  <div key={i} className="font-mono text-[11px] leading-5 text-ink-700">→ {f}</div>
                ))}
              </div>
            </div>
          )}
          {s.stateMachine && s.stateMachine.length > 0 && (
            <div>
              <div className="text-[11px] font-semibold text-ink-700">状态机（{s.stateMachine.length} 条迁移）</div>
              <div className="mt-1 space-y-0.5">
                {s.stateMachine.map((m, i) => (
                  <div key={i} className="font-mono text-[10px] leading-4 text-ink-600">
                    {m.from} — {m.event} → <span className="font-medium text-brand-600">{m.to}</span>
                  </div>
                ))}
              </div>
            </div>
          )}
          {s.glossary && s.glossary.length > 0 && (
            <div>
              <div className="text-[11px] font-semibold text-ink-700">术语（{s.glossary.length} 个）</div>
              <div className="mt-1 flex flex-wrap gap-1.5">
                {s.glossary.map((g) => (
                  <span key={g.term} title={g.definition}
                    className="rounded bg-ink-100 px-1.5 py-0.5 font-mono text-[10px] text-ink-700">
                    {g.term}
                  </span>
                ))}
              </div>
            </div>
          )}
          {/* 业务规则并入概述（原独立章节已删除） */}
          {s.businessRules.length > 0 && (
            <div>
              <div className="text-[11px] font-semibold text-ink-700">业务规则（{s.businessRules.length} 条）</div>
              <div className="mt-1 space-y-1">
                {s.businessRules.map((r, i) => (
                  <div key={i} className="flex gap-2 rounded-lg border border-line px-3 py-1.5">
                    <span className="mt-0.5 grid h-4 w-4 shrink-0 place-items-center rounded bg-ink-100 text-[9px] font-bold text-ink-600">
                      {i + 1}
                    </span>
                    <div className="min-w-0">
                      <span className="text-[12px] leading-5 text-ink-700">{r.text}</span>
                      <Evidence text={r.evidence} />
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </Section>

      {/* 范围章节已按精简要求移除（In/Out of Scope 数据仍在 doc 中，供导出使用） */}

      {/* 4 角色与权限 */}
      {s.roles && s.roles.length > 0 && (
        <Section no={no()} title="角色与权限" subtitle={`${s.roles.length} 类角色`}>
          <Table
            cols={["角色", "入口", "可执行操作", "数据范围"]}
            rows={s.roles.map((r) => [
              <Tag t={r.role} c="gray" dot={false} />,
              <span className="font-mono text-[10px] text-ink-600">{r.entry}</span>,
              <span className="text-[11px] leading-5 text-ink-700">{r.operations.join("、")}</span>,
              <span className="font-mono text-[10px] text-ink-500">{r.dataScope}</span>,
            ])}
          />
        </Section>
      )}

      {/* 术语表 / 用户故事 / 业务流程与状态机已精简合并进「需求概述」，不再单独成章 */}

      {/* 功能规格（FR）不在详情页渲染：与用户故事内容重复，且其前置/异常/关联接口
          已由验收标准、异常与边界、接口清单等章节承载；features 数据仍保留在 doc 中，
          供全景矩阵「功能点高亮」、雷达报告「受影响功能点」与导出 MD 使用 */}

      {/* 业务规则已并入「需求概述」，不再单独成章 */}

      {/* 10 验收标准（GWT） */}
      <Section no={no()} title="验收标准" subtitle={`${s.acceptance.length} 项 · Given-When-Then${caseLinkable ? " · 点击查看本需求关联用例" : ""}`}>
        <div className="space-y-2">
          {s.acceptance.map((a) => {
            const isChecked = checked[a.id] ?? a.checked;
            const t = a.type ? TYPE_CN[a.type] : undefined;
            return (
              <div key={a.id} onClick={caseLinkable ? goCases : undefined}
                title={caseLinkable ? "跳转到用例列表，仅展示与本需求关联的用例" : undefined}
                className={cx("rounded-lg border px-3 py-2.5",
                  isChecked ? "border-emerald-200 bg-emerald-50/40" : "border-line",
                  caseLinkable && "cursor-pointer transition-colors hover:border-brand-300 hover:bg-brand-50/40")}>
                <div className="flex flex-wrap items-center gap-2">
                  <button onClick={(e) => { e.stopPropagation(); toggleAc(a.id, !isChecked); }}
                    className={cx("grid h-4 w-4 shrink-0 place-items-center rounded border text-[10px]",
                      isChecked ? "border-emerald-500 bg-emerald-500 text-white" : "border-ink-300")}>
                    {isChecked ? "✓" : ""}
                  </button>
                  <span className="font-mono text-[10px] text-ink-400">{a.id}</span>
                  {a.frId && <span className="font-mono text-[9px] text-brand-500">{a.frId}</span>}
                  {t && <Tag t={t.label} c={t.tone} dot={false} />}
                  {(a.anchors ?? []).map((x) => (
                    <span key={x} className="rounded bg-ink-100 px-1 py-0.5 font-mono text-[9px] text-ink-600">{x}</span>
                  ))}
                  {(a.anchors?.length ?? 0) < 2 && (
                    <Tag t="锚点不足" c="red" dot={false} />
                  )}
                  {caseLinkable && <Icon name="arrow-right" size={12} className="ml-auto shrink-0 text-ink-400" />}
                </div>
                {a.given ? (
                  <div className="mt-2 space-y-0.5 pl-6">
                    <div className="text-[11px] leading-5 text-ink-600">
                      <b className="text-ink-500">Given</b> {a.given}
                    </div>
                    <div className="text-[11px] leading-5 text-ink-600">
                      <b className="text-ink-500">When</b> {a.when}
                    </div>
                    <div className="text-[11px] leading-5 text-ink-700">
                      <b className="text-ink-500">Then</b>
                      <ul className="mt-0.5 space-y-0.5">
                        {(a.then ?? []).map((x, i) => <li key={i}>· {x}</li>)}
                      </ul>
                    </div>
                  </div>
                ) : (
                  <div className="mt-1.5 pl-6 text-[12px] leading-5 text-ink-700">{a.text}</div>
                )}
              </div>
            );
          })}
          {s.acceptance.length === 0 && <div className="text-[11px] text-ink-400">暂无明确验收标准。</div>}
        </div>
      </Section>

      {/* 11 非功能需求 */}
      {s.nfr && s.nfr.length > 0 && (
        <Section no={no()} title="非功能需求" subtitle={`${s.nfr.length} 条 · 含量化目标与测量方法`} defaultOpen={false}>
          <Table
            cols={["类别", "指标", "目标", "测量方法"]}
            rows={s.nfr.map((n) => [
              <Tag t={n.category} c="blue" dot={false} />,
              <span className="text-[11px] font-medium text-ink-800">{n.metric}</span>,
              <span className="text-[11px] leading-5 text-ink-700">{n.target}</span>,
              <span className="font-mono text-[10px] leading-4 text-ink-500">{n.measure}</span>,
            ])}
          />
        </Section>
      )}

      {/* 数据字典章节已按精简要求移除（字段级明细仍可从「数据模型」与导出 MD 获取） */}

      {/* 13 异常与边界 */}
      <Section no={no()} title="异常与边界" subtitle={`${s.exceptions.filter((e) => e.covered).length} 条 / 7 类`} defaultOpen={false}>
        {s.exceptions.length ? (
          <Table
            cols={["编号", "类别", "场景", "系统反馈", "数据回滚", "可重试"]}
            rows={s.exceptions.map((e) => [
              <span className="font-mono text-[10px] text-ink-500">{e.id}</span>,
              <Tag t={e.category ?? "—"} c={e.covered === false ? "gray" : "amber"} dot={false} />,
              <span className="text-[11px] leading-5 text-ink-800">{e.scenario}</span>,
              <span className="text-[10px] leading-4 text-ink-600">{e.feedback || "—"}</span>,
              <span className="text-[10px] leading-4 text-ink-600">{e.rollback || "—"}</span>,
              <span className="text-[10px] text-ink-600">{e.retryable || "—"}</span>,
            ])}
          />
        ) : (
          <div className="text-[11px] text-ink-400">源码中未见该需求的已知负面场景。</div>
        )}
      </Section>

      {/* 14 依赖与假设 */}
      {s.dependencies && s.dependencies.length > 0 && (
        <Section no={no()} title="依赖与假设" subtitle={`${s.dependencies.length} 项`} defaultOpen={false}>
          <Table
            cols={["依赖", "类型", "假设", "失效后降级"]}
            rows={s.dependencies.map((d) => [
              <span className="text-[11px] font-medium text-ink-800">{d.name}</span>,
              <Tag t={d.type} c="gray" dot={false} />,
              <span className="text-[11px] leading-5 text-ink-600">{d.assumption}</span>,
              <span className="text-[11px] leading-5 text-amber-800">{d.fallback}</span>,
            ])}
          />
        </Section>
      )}

      {/* 15 遗留与待定 */}
      {s.openIssues && s.openIssues.length > 0 && (
        <Section no={no()} title="遗留与待定" subtitle={`${s.openIssues.length} 项`}>
          <div className="space-y-2">
            {s.openIssues.map((o, i) => (
              <div key={i} className="rounded-lg border border-amber-200 bg-amber-50/40 px-3 py-2.5">
                <div className="flex flex-wrap items-center gap-2">
                  <Tag t={o.severity} c={SEVERITY_TONE[o.severity] ?? "gray"} dot={false} />
                  <span className="text-[10px] text-ink-500">{o.owner} · {o.deadline}</span>
                </div>
                <p className="mt-1 text-[11px] leading-5 text-amber-900">{o.issue}</p>
              </div>
            ))}
          </div>
        </Section>
      )}

      {/* 16 接口清单 */}
      <Section no={no()} title="接口清单" subtitle={`${s.apis.length} 个 · 来自代码扫描`} defaultOpen={false}>
        {s.apis.length ? (
          <div className="space-y-2">
            {s.apis.map((a) => (
              <div key={a.id} className="rounded-lg border border-line px-4 py-3">
                <div className="flex flex-wrap items-center gap-2">
                  <Tag t={a.method || "—"} c={a.method === "GET" ? "blue" : a.method === "DELETE" ? "red" : "green"} dot={false} />
                  {projectId ? (
                    <button onClick={() => goEntity("api", a.id)}
                      title="跳转到接口详情（含调试入口）"
                      className="font-mono text-[11px] font-semibold text-ink-800 underline decoration-brand-300 decoration-dotted underline-offset-2 hover:text-brand-600">
                      {a.path || a.id}
                    </button>
                  ) : (
                    <code className="font-mono text-[11px] font-semibold text-ink-800">{a.path || a.id}</code>
                  )}
                  <span className="text-[11px] text-ink-500">{a.summary}</span>
                  <span className="ml-auto text-[10px] text-ink-400">{a.auth}</span>
                </div>
                {(a.params.length > 0 || a.bodyFields.length > 0) && (
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {a.params.map((p, i) => (
                      <span key={i} className="rounded bg-ink-50 px-1.5 py-0.5 font-mono text-[10px] text-ink-600">
                        {String(p.name ?? "")}:{String(p.type ?? "")}
                      </span>
                    ))}
                    {a.bodyFields.slice(0, 6).map((f, i) => (
                      <span key={`b${i}`} className="rounded bg-blue-50 px-1.5 py-0.5 font-mono text-[10px] text-blue-700">
                        {String(f.name ?? "")}
                      </span>
                    ))}
                  </div>
                )}
                {a.specRef && <div className="mt-1.5 font-mono text-[10px] text-ink-400">{a.specRef}</div>}
              </div>
            ))}
          </div>
        ) : (
          <div className="text-[11px] text-ink-400">该需求无独立接口（交互规范类）。</div>
        )}
      </Section>

      {/* 17 数据模型 */}
      <Section no={no()} title="数据模型" subtitle={`${s.dataModel.length} 张表 · ${doc.counts.columns} 个字段`} defaultOpen={false}>
        {s.dataModel.length ? (
          <div className="space-y-2">
            {s.dataModel.map((t) => (
              <div key={t.id} className="rounded-lg border border-line">
                <button onClick={() => setExpandedTable(expandedTable === t.id ? null : t.id)}
                  onDoubleClick={() => goEntity("table", t.id)}
                  title={projectId ? "展开字段 · 双击跳转表详情" : "展开字段"}
                  className="flex w-full items-center gap-2 px-4 py-2.5 text-left hover:bg-ink-50/40">
                  <Icon name="database" size={14} className="text-ink-400" />
                  <code className="font-mono text-[11px] font-semibold text-ink-800">{t.schema}.{t.name}</code>
                  <span className="text-[10px] text-ink-400">{t.columnCount} 字段</span>
                  {!!t.primaryKey && <Tag t="有主键" c="green" dot={false} />}
                  <Icon name={expandedTable === t.id ? "chevron-down" : "chevron-right"} size={12}
                    className="ml-auto text-ink-400" />
                </button>
                {expandedTable === t.id && (
                  <div className="border-t border-ink-100 px-4 py-3">
                    <Table
                      cols={["字段", "类型", "可空", "说明"]}
                      rows={t.columns.map((c) => [
                        <code className="font-mono text-[11px] text-ink-700">{c.name}</code>,
                        <code className="font-mono text-[10px] text-ink-500">{c.type}</code>,
                        c.nullable ? "是" : "否",
                        c.comment || "—",
                      ])}
                    />
                  </div>
                )}
              </div>
            ))}
          </div>
        ) : (
          <div className="text-[11px] text-ink-400">该需求不落地数据表。</div>
        )}
      </Section>

      {/* 18 覆盖与缺口 */}
      <Section no={no()} title="覆盖与缺口" subtitle={`${coverage}/4 层 · 点击可跳转`} defaultOpen={false}>
        <div className="flex flex-wrap gap-2">
          {["page", "api", "code_artifact", "table"].map((layer) => {
            const hit = s.coverage.coveredLayers.includes(layer);
            const entities = (s.coverage.layerEntities?.[layer] ?? []).filter(Boolean);
            const linkable = hit && projectId && entities.length > 0;
            const body = (
              <>
                <div className="flex items-center gap-1 text-[10px] text-ink-500">
                  {LAYER_CN[layer]}
                  {hit && <span className="text-emerald-600">{entities.length || ""}</span>}
                </div>
                <div className={cx("mt-1 text-[12px] font-semibold", hit ? "text-emerald-700" : "text-amber-700")}>
                  {hit ? "已覆盖" : "缺失"}
                </div>
                {hit && entities.length > 1 && (
                  <div className="mt-0.5 truncate text-[10px] text-ink-400" title={entities.map((e) => e.name).join("、")}>
                    {entities.slice(0, 2).map((e) => e.name).join("、")} 等
                  </div>
                )}
              </>
            );
            return linkable ? (
              <button key={layer}
                onClick={() => entities.length === 1
                  ? goEntity(layer, entities[0].id)
                  : setLayerPicker({ layer, entities })}
                title={entities.length === 1 ? `跳转：${entities[0].name}` : `查看全部 ${entities.length} 个实体`}
                className="flex-1 rounded-lg border border-emerald-200 bg-emerald-50/40 px-3 py-2.5 text-left transition-colors hover:border-emerald-300 hover:bg-emerald-50">
                {body}
              </button>
            ) : (
              <div key={layer} className={cx("flex-1 rounded-lg border px-3 py-2.5",
                hit ? "border-emerald-200 bg-emerald-50/40" : "border-amber-200 bg-amber-50/40")}>
                {body}
              </div>
            );
          })}
        </div>
        <p className="mt-2 text-[11px] leading-5 text-ink-500">{s.coverage.note}</p>
      </Section>

      {/* 19 追溯矩阵 */}
      {tb && (
        <Section no={no()} title="追溯矩阵" subtitle={`链路 ${tb.layerCoverage}% · 用例 ${tb.caseVerified}/${tb.caseCount} 已验证 · 点击行跳转到对应模块`} defaultOpen={false}>
          <Table
            cols={["层", "数量", "实体 / 说明", "状态"]}
            rows={tb.rows.map((r) => [
              <span className="inline-flex items-center gap-1.5 text-[11px] font-medium text-ink-800">
                {r.layer}
                {traceRowHref(r.layer) && <Icon name="arrow-right" size={12} className="text-brand-500" />}
              </span>,
              <span className="tabular-nums text-[11px] text-ink-600">{r.count}</span>,
              <span className="block max-w-[420px] truncate font-mono text-[10px] text-ink-500"
                title={r.items.join("、")}>
                {r.items.join("、") || "—"}
              </span>,
              <Tag t={r.status} c={r.status === "缺失" ? "red" : r.status === "已验证" || r.status === "已关联" ? "green" : "amber"} dot={false} />,
            ])}
            onRowClick={(i) => {
              const href = traceRowHref(tb.rows[i].layer);
              if (href) navigate(href);
            }}
          />
        </Section>
      )}

      {/* 20 质量评分 */}
      {q && (
        <Section no={no()} title="质量门禁" subtitle={`${q.score} 分 · ${q.gatesPassed}/${q.gatesTotal} 条通过`}>
          <div className="grid gap-3 lg:grid-cols-2">
            <div>
              <div className="mb-1.5 text-[11px] font-semibold text-ink-700">12 项质量属性</div>
              <div className="space-y-1">
                {q.attributes.map((a) => (
                  <div key={a.name} className="flex items-start gap-2 text-[11px]">
                    <span className={cx("mt-0.5 grid h-3.5 w-3.5 shrink-0 place-items-center rounded text-[9px] text-white",
                      a.pass ? "bg-emerald-500" : "bg-rose-500")}>{a.pass ? "✓" : "✕"}</span>
                    <span className="w-20 shrink-0 font-medium text-ink-700">{a.name}</span>
                    <span className="text-ink-500">{a.note}</span>
                  </div>
                ))}
              </div>
            </div>
            <div>
              <div className="mb-1.5 text-[11px] font-semibold text-ink-700">{q.gates.length} 条自动门禁</div>
              <div className="space-y-1">
                {q.gates.map((g) => (
                  <div key={g.rule} className="flex items-start gap-2 text-[11px]">
                    <span className={cx("mt-0.5 grid h-3.5 w-3.5 shrink-0 place-items-center rounded text-[9px] text-white",
                      g.pass ? "bg-emerald-500" : "bg-rose-500")}>{g.pass ? "✓" : "✕"}</span>
                    <span className="w-28 shrink-0 font-medium text-ink-700">{g.rule}</span>
                    <span className="text-ink-500">{g.detail}</span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </Section>
      )}

      {/* 21 代码证据 */}
      <Section no={no()} title="代码证据" subtitle={`${s.codeEvidence.length} 处入口`} defaultOpen={false}>
        {s.codeEvidence.length ? (
          <div className="space-y-1.5">
            {s.codeEvidence.map((c, i) => (
              <div key={i} className="rounded-lg border border-line px-3 py-2">
                <div className="flex flex-wrap items-center gap-2">
                  {projectId && c.id ? (
                    <button onClick={() => goEntity("code_artifact", String(c.id))}
                      title="跳转到代码实体详情"
                      className="font-mono text-[11px] font-semibold text-brand-600 underline decoration-brand-300 decoration-dotted underline-offset-2 hover:text-brand-700">
                      {c.entryPoint}
                    </button>
                  ) : (
                    <code className="font-mono text-[11px] font-semibold text-brand-600">{c.entryPoint}</code>
                  )}
                  {c.commit && <span className="font-mono text-[10px] text-ink-400">@{c.commit}</span>}
                  <span className="ml-auto text-[10px] text-ink-400">{c.service}</span>
                </div>
                <div className="mt-1 break-all font-mono text-[10px] leading-4 text-ink-400">{c.filePath}</div>
              </div>
            ))}
          </div>
        ) : (
          <div className="text-[11px] text-ink-400">该需求无独立代码实现。</div>
        )}
      </Section>

      {/* 覆盖层多实体选择器：一层多个实体时逐个跳转 */}
      {layerPicker && (
        <Modal open title={`${LAYER_CN[layerPicker.layer]} · ${layerPicker.entities.length} 个实体`}
          onClose={() => setLayerPicker(null)} width="max-w-md">
          <div className="max-h-[50vh] space-y-1 overflow-auto">
            {layerPicker.entities.map((e) => (
              <button key={e.id}
                onClick={() => { setLayerPicker(null); goEntity(layerPicker.layer, e.id); }}
                className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left text-[12px] text-ink-700 hover:bg-brand-50">
                <Icon name="chevron-right" size={12} className="shrink-0 text-ink-300" />
                <span className="min-w-0 flex-1 truncate">{e.name}</span>
                <span className="shrink-0 font-mono text-[10px] text-ink-400">{e.id.split(":").pop()}</span>
              </button>
            ))}
          </div>
        </Modal>
      )}
    </div>
  );
}
