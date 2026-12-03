import type { Requirement } from "@/api/types";

/** 需求来源：文档导入 / 手工创建（doc），代码挖掘（code） */
export type ReqSource = "doc" | "code";

export const sourceOf = (r: Requirement): ReqSource =>
  r.docName?.startsWith("代码挖掘") ? "code" : "doc";

const VERSION_TAIL = /[\s_\-—（(]*[vV]?\d+(?:\.\d+){1,2}\s*[）)]?\s*$/;

/** 从标题提取版本尾缀：「购物网站 PRD V2.0」→ { base: "购物网站 PRD", version: "V2.0" } */
export function splitTitleVersion(title: string): { base: string; version: string | null } {
  const match = title.match(VERSION_TAIL);
  if (!match || match.index === undefined) return { base: title.trim(), version: null };
  const base = title.slice(0, match.index).trim() || title.trim();
  const nums = match[0].match(/\d+(?:\.\d+)*/)?.[0] ?? null;
  return { base, version: nums ? `V${nums}` : null };
}

/** 归一化标题（同名匹配合并用）：去版本尾缀、空白与括号，全小写 */
export function normalizeTitle(title: string): string {
  const { base } = splitTitleVersion(title);
  return base.replace(/[\s_\-—（）()]+/g, "").toLowerCase();
}

/** 需求版本号：优先取标题尾缀，其次取 version 字段，统一为 Vx.y 形式 */
export function versionOf(r: Requirement): string | null {
  const fromTitle = splitTitleVersion(r.title).version;
  if (fromTitle) return fromTitle;
  const raw = (r.version ?? "").trim();
  if (!raw) return null;
  return /^[vV]/.test(raw) ? `V${raw.replace(/^[vV]/, "")}` : `V${raw}`;
}

const parseVersion = (v: string | null | undefined) =>
  (v ?? "").replace(/^[vV]/, "").split(".").filter(Boolean).map((n) => parseInt(n, 10) || 0);

/** 版本号比较：返回正数表示 a 更新 */
export function compareVersions(a: string | null | undefined, b: string | null | undefined): number {
  const x = parseVersion(a);
  const y = parseVersion(b);
  const len = Math.max(x.length, y.length, 1);
  for (let i = 0; i < len; i++) {
    const diff = (x[i] ?? 0) - (y[i] ?? 0);
    if (diff !== 0) return diff;
  }
  return 0;
}

/** 两个标题的最长公共子串 */
function commonSubstring(a: string, b: string): string {
  const dp = new Array<number>(b.length + 1).fill(0);
  let bestLen = 0;
  let bestEnd = 0;
  for (let i = 1; i <= a.length; i++) {
    for (let j = b.length; j >= 1; j--) {
      dp[j] = a[i - 1] === b[j - 1] ? dp[j - 1] + 1 : 0;
      if (dp[j] > bestLen) {
        bestLen = dp[j];
        bestEnd = j;
      }
    }
  }
  return b.slice(bestEnd - bestLen, bestEnd);
}

/** 公共子串中不算关联信号的字符（泛词、版本号、标点） */
const FILLER = new Set([..."需求文档功能平台系统说明书设计开发测试的与和及版本vV0123456789. _-—（）()prdPRD"]);

/**
 * 关联性判定（AI 语义分析落地前的本地启发式）：
 * 最长公共子串剔除泛词后仍 ≥2 个有效字符，即视为关联
 */
export function isRelated(a: string, b: string): boolean {
  if (a === b) return true;
  const common = commonSubstring(a, b);
  const meaningful = [...common].filter((ch) => !FILLER.has(ch)).join("");
  return meaningful.length >= 2;
}

/** 并查集聚类：把相互关联的标题归为一组，返回各组的元素下标 */
export function clusterRelated(titles: string[]): number[][] {
  const parent = titles.map((_, i) => i);
  const find = (x: number): number => (parent[x] === x ? x : (parent[x] = find(parent[x])));
  for (let i = 0; i < titles.length; i++) {
    for (let j = i + 1; j < titles.length; j++) {
      if (isRelated(titles[i], titles[j])) parent[find(j)] = find(i);
    }
  }
  const groups = new Map<number, number[]>();
  titles.forEach((_, i) => {
    const root = find(i);
    groups.set(root, [...(groups.get(root) ?? []), i]);
  });
  return [...groups.values()];
}

/** 时间展示：ISO 字符串截断到分钟 */
export const formatTime = (t: string) => t.replace("T", " ").slice(0, 16);
