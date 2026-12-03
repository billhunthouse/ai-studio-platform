import { describe, expect, it } from "vitest";
import type { Requirement } from "@/api/types";
import {
  clusterRelated,
  compareVersions,
  formatTime,
  isRelated,
  normalizeTitle,
  sourceOf,
  splitTitleVersion,
  versionOf,
} from "./grouping";

const req = (over: Partial<Requirement>): Requirement => ({
  id: "REQ-001",
  title: "需求",
  priority: "P1",
  status: "已解析",
  owner: "",
  version: "",
  description: "",
  points: [],
  createdAt: "2026-11-01 10:00",
  updatedAt: "2026-11-01 10:00",
  generations: [],
  ...over,
});

describe("splitTitleVersion", () => {
  it("提取 V 前缀版本尾缀", () => {
    expect(splitTitleVersion("购物网站 PRD V2.0")).toEqual({ base: "购物网站 PRD", version: "V2.0" });
  });
  it("提取无 V 前缀的版本尾缀", () => {
    expect(splitTitleVersion("购物网站 PRD 1.0")).toEqual({ base: "购物网站 PRD", version: "V1.0" });
  });
  it("无版本号时版本为 null", () => {
    expect(splitTitleVersion("购物车功能需求")).toEqual({ base: "购物车功能需求", version: null });
  });
  it("标题中间的版本数字不误判（仅匹配尾缀）", () => {
    expect(splitTitleVersion("V2 重构方案评审")).toEqual({ base: "V2 重构方案评审", version: null });
  });
});

describe("versionOf", () => {
  it("优先取标题尾缀版本", () => {
    expect(versionOf(req({ title: "PRD V2.0", version: "1.0" }))).toBe("V2.0");
  });
  it("标题无版本时回退到 version 字段并补 V 前缀", () => {
    expect(versionOf(req({ title: "需求文档", version: "1.0" }))).toBe("V1.0");
  });
  it("version 字段已带 V 前缀时保持", () => {
    expect(versionOf(req({ title: "需求文档", version: "v3.1" }))).toBe("V3.1");
  });
  it("两者皆无返回 null", () => {
    expect(versionOf(req({ title: "需求文档", version: "" }))).toBeNull();
  });
});

describe("compareVersions", () => {
  it("V2.0 比 V1.0 新", () => {
    expect(compareVersions("V2.0", "V1.0")).toBeGreaterThan(0);
  });
  it("V1.10 比 V1.9 新（按段比较而非字符串比较）", () => {
    expect(compareVersions("V1.10", "V1.9")).toBeGreaterThan(0);
  });
  it("相同版本返回 0，忽略 v/V 前缀差异", () => {
    expect(compareVersions("v1.0", "V1.0")).toBe(0);
  });
});

describe("normalizeTitle", () => {
  it("去版本尾缀、空白与括号后小写", () => {
    expect(normalizeTitle("购物网站 PRD V2.0")).toBe(normalizeTitle("购物网站 PRD v1.0"));
  });
  it("大小写与括号差异视为同名", () => {
    expect(normalizeTitle("购物车(新版)")).toBe(normalizeTitle("购物车（新版）"));
  });
});

describe("sourceOf", () => {
  it("docName 以代码挖掘开头判为 code", () => {
    expect(sourceOf(req({ docName: "代码挖掘 · cart-service" }))).toBe("code");
  });
  it("普通文档判为 doc", () => {
    expect(sourceOf(req({ docName: "购物网站 PRD.pdf" }))).toBe("doc");
  });
  it("无 docName 判为 doc（手工创建）", () => {
    expect(sourceOf(req({ docName: undefined }))).toBe("doc");
  });
});

describe("isRelated", () => {
  it("共享有效关键词判定为关联", () => {
    expect(isRelated("购物车功能需求", "购物车结算流程")).toBe(true);
  });
  it("仅共享泛词（需求文档）不算关联", () => {
    expect(isRelated("登录需求文档", "支付需求文档")).toBe(false);
  });
  it("完全相同判定为关联", () => {
    expect(isRelated("购物车", "购物车")).toBe(true);
  });
  it("完全不同的标题不关联", () => {
    expect(isRelated("登录认证", "订单管理")).toBe(false);
  });
});

describe("clusterRelated", () => {
  it("关联标题聚为一组，孤立标题各自成组", () => {
    const clusters = clusterRelated(["购物车需求", "购物车结算", "登录认证", "登录页改版", "订单管理"]);
    const sets = clusters.map((c) => new Set(c)).map((s) => [...s].sort());
    // 购物车组：0,1；登录组：2,3；订单孤立：4
    expect(clusters).toHaveLength(3);
    expect(sets).toContainEqual([0, 1]);
    expect(sets).toContainEqual([2, 3]);
    expect(sets).toContainEqual([4]);
  });
  it("传递关联并入同组（A~B、B~C → ABC 一组）", () => {
    const clusters = clusterRelated(["购物车", "购物车结算", "购物车结算优化"]);
    expect(clusters).toHaveLength(1);
    expect(clusters[0].sort()).toEqual([0, 1, 2]);
  });
  it("空输入返回空数组", () => {
    expect(clusterRelated([])).toEqual([]);
  });
});

describe("formatTime", () => {
  it("ISO 字符串截断到分钟", () => {
    expect(formatTime("2026-11-30T09:42:58.000Z")).toBe("2026-11-30 09:42");
  });
});
