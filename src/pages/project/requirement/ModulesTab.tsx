import { useState, type ReactNode } from "react";
import { Btn, Table, Tag } from "@/components/ui";
import { cx } from "@/lib/cx";
import type { Requirement } from "@/api/types";
import { normalizeTitle, sourceOf, type ReqSource } from "./grouping";

/** 子需求合并状态：both=已实现（双来源） / doc=未实现（开发缺口） / code=文档未覆盖（需求缺口） */
export interface MergedChild {
  title: string;
  doc?: Requirement;
  code?: Requirement;
  state: "both" | "doc" | "code";
}

export interface MergedModule {
  title: string;
  doc?: Requirement;
  code?: Requirement;
  children: MergedChild[];
  domain: string;
  system: string;
}

export interface ModulesTabProps {
  modules: Requirement[];
  childrenOf: (parentId: string) => Requirement[];
  matches: (item: Requirement) => boolean;
  filtering: boolean;
  loading: boolean;
  onDetail: (id: string) => void;
  onDelete: (ids: string[]) => void;
}

/** 后端 implState → 内部三态（both=已实现 / doc=未实现 / code=文档未覆盖） */
function implToState(impl?: string): MergedChild["state"] | null {
  if (impl === "已实现") return "both";
  if (impl === "未实现") return "doc";
  if (impl === "文档未覆盖") return "code";
  return null;
}

/** 文档模块与代码挖掘模块同名合并；原始数据双侧保留，合并仅发生在展示层 */
function mergeModule(doc: Requirement | undefined, code: Requirement | undefined, childrenOf: (id: string) => Requirement[]): MergedModule {
  const docChildren = doc ? childrenOf(doc.id) : [];
  const codeChildren = code ? childrenOf(code.id) : [];
  const used = new Set<string>();
  const children: MergedChild[] = [];
  for (const d of docChildren) {
    const peer = codeChildren.find((c) => !used.has(c.id) && normalizeTitle(c.title) === normalizeTitle(d.title));
    if (peer) used.add(peer.id);
    // 状态优先取后端 implState；同名合并时取「更接近已实现」的一侧（已实现 > 未实现/文档未覆盖）
    const dState = implToState(d.implState) ?? (peer ? "both" : "doc");
    const cState = peer ? (implToState(peer.implState) ?? "both") : null;
    const state: MergedChild["state"] = dState === "both" || cState === "both" ? "both"
      : dState === "code" && cState === "code" ? "code"
        : dState === "doc" && cState === "doc" ? "doc"
          : dState === "code" || cState === "code" ? "code" : "doc";
    children.push({ title: d.title, doc: d, code: peer, state });
  }
  for (const c of codeChildren) {
    if (!used.has(c.id)) children.push({ title: c.title, code: c, state: implToState(c.implState) ?? "code" });
  }
  return {
    doc,
    code,
    title: doc?.title ?? code?.title ?? "",
    children,
    domain: doc?.domain ?? code?.domain ?? "未分组",
    system: doc?.system ?? code?.system ?? "未分组",
  };
}

function buildModules(roots: Requirement[], childrenOf: (id: string) => Requirement[]): MergedModule[] {
  const docs = roots.filter((r) => sourceOf(r) === "doc");
  const codes = roots.filter((r) => sourceOf(r) === "code");
  const used = new Set<string>();
  const merged: MergedModule[] = [];
  for (const doc of docs) {
    const key = normalizeTitle(doc.title);
    const peer = codes.find((c) => !used.has(c.id) && normalizeTitle(c.title) === key);
    if (peer) used.add(peer.id);
    merged.push(mergeModule(doc, peer, childrenOf));
  }
  for (const code of codes) {
    if (!used.has(code.id)) merged.push(mergeModule(undefined, code, childrenOf));
  }
  return merged;
}

const sourceTag = (doc?: Requirement, code?: Requirement): { t: string; c: "blue" | "amber" | "gray" } => {
  // 优先用后端来源徽标（更权威）；缺失时按 doc/code 双侧存在性推断
  const badge = doc?.sourceBadge ?? code?.sourceBadge;
  if (badge === "文档+代码") return { t: "文档+代码", c: "blue" };
  if (badge === "仅文档") return { t: "仅文档", c: "amber" };
  if (badge === "仅代码") return { t: "仅代码", c: "gray" };
  return doc && code ? { t: "文档+代码", c: "blue" } : doc ? { t: "仅文档", c: "amber" } : { t: "仅代码", c: "gray" };
};

const childStateTag = (state: MergedChild["state"]): { t: string; c: "green" | "red" | "amber" } =>
  state === "both" ? { t: "已实现", c: "green" } : state === "doc" ? { t: "未实现", c: "red" } : { t: "文档未覆盖", c: "amber" };

/** 模块级实现状态：汇总子需求覆盖情况 */
export type ModuleImplState = "已实现" | "部分实现" | "未实现" | "文档未覆盖";

export function moduleState(mod: MergedModule): ModuleImplState {
  if (mod.children.length === 0) {
    // 防御分支：正常情况下模块必有子需求（入参已过滤），此分支仅兜底。
    // 无子需求点时无法确认「已实现」，故不臆断：
    // 双来源 → 部分实现（有待拆分确认）；仅文档 → 未实现；仅代码 → 文档未覆盖。
    if (mod.doc && mod.code) return "部分实现";
    if (mod.doc) return "未实现";
    return "文档未覆盖";
  }
  let both = 0;
  let doc = 0;
  let code = 0;
  for (const c of mod.children) {
    if (c.state === "both") both++;
    else if (c.state === "doc") doc++;
    else code++;
  }
  if (both > 0 && doc === 0 && code === 0) return "已实现";
  if (both === 0 && doc > 0 && code === 0) return "未实现";
  if (both === 0 && doc === 0 && code > 0) return "文档未覆盖";
  return "部分实现";
}

const moduleStateTag = (state: ModuleImplState): { t: string; c: "green" | "red" | "amber" | "gray" } =>
  state === "已实现" ? { t: "已实现", c: "green" }
    : state === "未实现" ? { t: "未实现", c: "red" }
      : state === "文档未覆盖" ? { t: "文档未覆盖", c: "amber" }
        : { t: "部分实现", c: "amber" };

function ChevronBtn({ open, onClick, label, disabled }: { open: boolean; onClick: () => void; label: string; disabled?: boolean }) {
  return (
    <button
      onClick={onClick}
      disabled={disabled}
      aria-label={label}
      className={cx(
        "grid h-6 w-6 shrink-0 place-items-center rounded-md border text-[12px] transition-colors disabled:opacity-30",
        open ? "border-brand-200 bg-brand-50 text-brand-600" : "border-ink-200 bg-white text-ink-500 hover:border-brand-300 hover:text-brand-600",
      )}
    >
      {open ? "−" : "+"}
    </button>
  );
}

export function ModulesTab({ modules, childrenOf, matches, filtering, loading, onDetail, onDelete }: ModulesTabProps) {
  /** 业务域/系统分组默认展开，记录被收起的分组；模块默认收起，记录被展开的模块 */
  const [collapsedGroups, setCollapsedGroups] = useState<Set<string>>(new Set());
  const [expandedModules, setExpandedModules] = useState<Set<string>>(new Set());

  const merged = buildModules(modules, childrenOf)
    .map((mod) => {
      const docSide = mod.doc;
      const selfMatch = (docSide ?? mod.code) ? matches(docSide ?? mod.code!) : false;
      const visibleChildren = selfMatch ? mod.children : mod.children.filter((child) => {
        const req = child.doc ?? child.code;
        return req ? matches(req) : false;
      });
      return { ...mod, children: visibleChildren, show: selfMatch || visibleChildren.length > 0 };
    })
    .filter((mod) => mod.show);

  const domains = new Map<string, Map<string, MergedModule[]>>();
  for (const mod of merged) {
    if (!domains.has(mod.domain)) domains.set(mod.domain, new Map());
    const systems = domains.get(mod.domain)!;
    systems.set(mod.system, [...(systems.get(mod.system) ?? []), mod]);
  }
  const sortedDomains = [...domains.entries()].sort(([a], [b]) => a.localeCompare(b, "zh"));

  const moduleId = (mod: MergedModule) => mod.doc?.id ?? mod.code?.id ?? mod.title;
  const groupOpen = (key: string) => !collapsedGroups.has(key);
  const moduleOpen = (mod: MergedModule) => filtering || expandedModules.has(moduleId(mod));

  const toggleSet = (set: Set<string>, setter: (s: Set<string>) => void, key: string) => {
    const next = new Set(set);
    if (next.has(key)) next.delete(key);
    else next.add(key);
    setter(next);
  };

  const expandAll = () => {
    setCollapsedGroups(new Set());
    setExpandedModules(new Set(merged.filter((m) => m.children.length > 0).map(moduleId)));
  };
  const collapseAll = () => {
    const keys: string[] = [];
    for (const [domain, systems] of sortedDomains) {
      keys.push(`dom:${domain}`);
      for (const [system] of systems) keys.push(`sys:${domain}|${system}`);
    }
    setCollapsedGroups(new Set(keys));
    setExpandedModules(new Set());
  };

  const rows: ReactNode[][] = [];
  const targets: ({ ids: string[]; primary: string } | null)[] = [];

  for (const [domain, systems] of sortedDomains) {
    const domKey = `dom:${domain}`;
    const domOpen = groupOpen(domKey);
    const domModules = [...systems.values()].flat();
    rows.push([
      <div key="name" className="flex items-center gap-2">
        <ChevronBtn open={domOpen} onClick={() => toggleSet(collapsedGroups, setCollapsedGroups, domKey)} label={domOpen ? "收起业务域" : "展开业务域"} />
        <Tag t="业务域" c="blue" dot={false} />
        <span className="font-semibold text-ink-900">{domain}</span>
      </div>,
      "",
      "",
      <span key="count" className="tabular-nums text-[12px] text-ink-400">{domModules.length} 个模块</span>,
      "", "", "",
    ]);
    targets.push(null);
    if (!domOpen) continue;
    for (const [system, mods] of [...systems.entries()].sort(([a], [b]) => a.localeCompare(b, "zh"))) {
      const sysKey = `sys:${domain}|${system}`;
      const sysOpen = groupOpen(sysKey);
      rows.push([
        <div key="name" className="flex items-center gap-2 pl-6">
          <ChevronBtn open={sysOpen} onClick={() => toggleSet(collapsedGroups, setCollapsedGroups, sysKey)} label={sysOpen ? "收起系统" : "展开系统"} />
          <Tag t="系统" c="gray" dot={false} />
          <span className="font-medium text-ink-700">{system}</span>
        </div>,
        "",
        "",
        <span key="count" className="tabular-nums text-[12px] text-ink-400">{mods.length} 个模块</span>,
        "", "", "",
      ]);
      targets.push(null);
      if (!sysOpen) continue;
      for (const mod of mods) {
        const id = moduleId(mod);
        const isOpen = moduleOpen(mod);
        const src = sourceTag(mod.doc, mod.code);
        const primary = mod.doc ?? mod.code!;
        const impl = moduleStateTag(moduleState(mod));
        rows.push([
          <div key="name" className="flex items-center gap-2 pl-12">
            <ChevronBtn open={isOpen} onClick={() => toggleSet(expandedModules, setExpandedModules, id)} label={isOpen ? "收起子需求" : "展开子需求"} disabled={mod.children.length === 0} />
            <div className="min-w-0">
              <div className="max-w-[420px] truncate font-medium text-ink-800" title={mod.title}>{mod.title}</div>
              <div className="font-mono text-[10px] leading-4 text-ink-400">{id}</div>
            </div>
          </div>,
          <Tag key="src" t={src.t} c={src.c} dot={false} />,
          <Tag key="impl" t={impl.t} c={impl.c} dot={false} />,
          <span key="count" className="tabular-nums text-[12px] text-ink-500">{mod.children.length}</span>,
          primary.priority,
          primary.status,
          <span key="owner" className="text-[12px] text-ink-600">{primary.owner || "-"}</span>,
        ]);
        targets.push({ ids: [mod.doc?.id, mod.code?.id].filter(Boolean) as string[], primary: primary.id });
        if (isOpen) {
          for (const child of mod.children) {
            const req = child.doc ?? child.code!;
            const state = childStateTag(child.state);
            const badge = child.doc?.sourceBadge ?? child.code?.sourceBadge;
            const childSrc = badge === "文档+代码" ? { t: "文档+代码", c: "blue" as const }
              : badge === "仅代码" ? { t: "代码", c: "gray" as const }
                : badge === "仅文档" ? { t: "文档", c: "amber" as const }
                  : child.doc && child.code ? { t: "文档+代码", c: "blue" as const }
                    : child.doc ? { t: "文档", c: "amber" as const } : { t: "代码", c: "gray" as const };
            rows.push([
              <div key="name" className="min-w-0 pl-20">
                <div className="max-w-[520px] truncate text-[12px] text-ink-600" title={child.title}>└ {child.title}</div>
                <div className="pl-3 font-mono text-[10px] leading-4 text-ink-400">{req.id}</div>
              </div>,
              <Tag key="src" t={childSrc.t} c={childSrc.c} dot={false} />,
              <Tag key="impl" t={state.t} c={state.c} dot={false} />,
              <span key="count" className="text-[12px] text-ink-300">—</span>,
              req.priority,
              req.status,
              <span key="owner" className="text-[12px] text-ink-600">{req.owner || "-"}</span>,
            ]);
            targets.push({ ids: [child.doc?.id, child.code?.id].filter(Boolean) as string[], primary: req.id });
          }
        }
      }
    }
  }

  return (
    <div>
      <div className="mb-2 flex items-center justify-between">
        <span className="text-[11px] text-ink-400">业务域 → 系统 → 功能 → 子需求；「未实现」为开发缺口，「文档未覆盖」为需求缺口，「部分实现」为部分需求点缺代码落地</span>
        <div className="flex gap-1">
          <Btn v="ghost" size="sm" onClick={expandAll}>全部展开</Btn>
          <Btn v="ghost" size="sm" onClick={collapseAll}>全部收起</Btn>
        </div>
      </div>
      <Table
        cols={["层级名称", "来源", "实现状态", "子需求", "优先级", "状态", "负责人"]}
        rows={rows}
        loading={loading}
        empty="暂无业务模块"
        actions={(i) => {
          const target = targets[i];
          if (!target) return null;
          return (
            <>
              <Btn v="secondary" size="sm" onClick={() => onDetail(target.primary)}>详情</Btn>
              <Btn v="danger" size="sm" onClick={() => onDelete(target.ids)}>删除</Btn>
            </>
          );
        }}
      />
    </div>
  );
}
