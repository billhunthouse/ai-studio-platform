import { describe, expect, it } from "vitest";
import { requirementEntryState, requirementFilterParams, requirementReturnTarget } from "./navigation";

const detail = { pathname: "/project/demo/requirements/R1", search: "", hash: "" };

describe("需求详情返回上下文", () => {
  it("工作台筛选与搜索完整恢复", () => {
    const entry = { pathname: "/project/demo/requirements-workbench", search: "?q=order&status=待评审&priority=P1&owner=reviewer", hash: "" };
    const state = requirementEntryState(entry, "demo");
    const back = requirementReturnTarget({ ...detail, state }, "demo");
    const restored = new URL(back.href, "http://navigation.local");
    expect(restored.pathname).toBe(entry.pathname);
    expect(Object.fromEntries(restored.searchParams)).toEqual({ q: "order", status: "待评审", priority: "P1", owner: "reviewer" });
    expect(back.label).toBe("返回需求工作台");
  });
  it("从追踪进入普通需求详情后返回原追踪视图", () => {
    const state = requirementEntryState({ pathname: "/project/demo/trace", search: "?tab=matrix&coverage=missing" }, "demo");
    const back = requirementReturnTarget({ ...detail, state }, "demo");
    expect(back.href).toBe("/project/demo/trace?tab=matrix&coverage=missing");
    expect(back.label).toBe("返回需求追踪");
  });
  it("全景进入需求详情后恢复需求和功能点", () => {
    const state = requirementEntryState({ pathname: "/project/demo/trace/panorama", search: "?requirementId=R1&feature=F1" }, "demo");
    const back = requirementReturnTarget({ ...detail, state }, "demo");
    expect(back.href).toBe("/project/demo/trace/panorama?requirementId=R1&feature=F1");
    expect(back.label).toBe("返回全景追踪矩阵");
  });
  it("列表保留模块Tab和搜索", () => {
    const state = requirementEntryState({ pathname: "/project/demo/requirements", search: "?tab=modules&q=abc" }, "demo");
    expect(requirementReturnTarget({ ...detail, state }, "demo").href).toBe("/project/demo/requirements?tab=modules&q=abc");
  });
  it.each([undefined, {}, { requirementReturnTo: "https://outside.invalid" }, { requirementBackTo: "//outside.invalid/a" },
    { requirementReturnTo: "/project/other/requirements" }, { requirementReturnTo: "/project/demo/requirements/../../admin" },
    { requirementReturnTo: "/project/demo\\requirements" }])("拒绝缺失或不安全来源 %s", state => {
    expect(requirementReturnTarget({ ...detail, state }, "demo").href).toBe("/project/demo/requirements");
  });
  it("主需求进入子需求后先回主需求，再能返回列表且不循环", () => {
    const state = requirementEntryState({ pathname: "/project/demo/requirements", search: "?q=parent" }, "demo");
    const childState = requirementEntryState({ ...detail, state }, "demo");
    const back = requirementReturnTarget({ ...detail, pathname: "/project/demo/requirements/child", state: childState }, "demo");
    expect(back.href).toBe(detail.pathname);
    expect(back.label).toBe("返回上一条需求");
    expect(requirementReturnTarget({ ...detail, state: back.state }, "demo").href).toBe("/project/demo/requirements?q=parent");
  });
  it("以全部开头的普通搜索词不会被当作默认选项清除", () => {
    expect(requirementFilterParams(new URLSearchParams(), { q: "全部订单" }).get("q")).toBe("全部订单");
  });
  it("筛选更新保留其他参数且清除默认值", () => {
    const original = new URLSearchParams("tab=modules&q=abc&status=待评审");
    const next = requirementFilterParams(original, { q: "", status: "全部状态", priority: "P0" });
    expect(next.toString()).toBe("tab=modules&priority=P0");
    expect(original.get("q")).toBe("abc");
  });
});
