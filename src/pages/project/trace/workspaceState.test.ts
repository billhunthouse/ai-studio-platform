import { describe, expect, it } from "vitest";
import type { Requirement } from "@/api/types";
import type { MatrixRow, TraceRelation } from "@/api/trace";
import { existingRequirementLink, filterTraceRequirements, traceReturnPath, traceTab } from "./workspaceState";

const requirements = [
  { id: "R1", title: "Orders", status: "已解析", priority: "P1", owner: "A" },
  { id: "R2", title: "Order detail", status: "待评审", priority: "P0", owner: "B", parentId: "R1" },
  { id: "R3", title: "Empty", status: "已解析", priority: "P1", owner: "A" },
  { id: "R4", title: "Not loaded", status: "已解析", priority: "P1", owner: "A" },
] as Requirement[];
const rows = [
  { id: "R1", missing: [], coverage: 100 },
  { id: "R2", missing: ["table"], coverage: 75 },
  { id: "R3", missing: ["page", "api", "code_artifact", "table"], coverage: 0 },
] as MatrixRow[];
const filter = (query: string) => filterTraceRequirements(requirements, rows, new URLSearchParams(query)).map(item => item.id);

describe("需求追踪工作台状态", () => {
  it("默认包含主子需求，按多维条件组合过滤", () => {
    expect(filter("")).toEqual(["R1", "R2", "R3", "R4"]);
    expect(filter("q=ORDER&scope=sub&priority=P0&owner=B")).toEqual(["R2"]);
    expect(filter("scope=main&status=待评审")).toEqual([]);
  });
  it("缺口筛选只使用真实矩阵，不把缺失响应当零覆盖", () => {
    expect(filter("coverage=missing")).toEqual(["R2", "R3"]);
    expect(filter("coverage=unlinked")).toEqual(["R3"]);
    expect(filter("coverage=complete")).toEqual(["R1"]);
  });
  it("视图参数保持合法，直接链接可恢复关系复核", () => {
    expect(traceTab("pending")).toBe("pending");
    expect(traceTab("unknown")).toBe("overview");
  });
  it("已有关系匹配方向、类型和目标，不将不相关关系当成重复", () => {
    const links = [{ relationId: "edge", src: { type: "requirement", id: "R1" }, dst: { type: "page", id: "P1" }, relType: "SPLITS_INTO", status: "stale" }] as TraceRelation[];
    expect(existingRequirementLink(links, "R1", "page", "P1")?.status).toBe("stale");
    expect(existingRequirementLink(links, "R2", "page", "P1")).toBeUndefined();
    expect(existingRequirementLink(links, "R1", "api", "P1")).toBeUndefined();
  });
  it("实体返回保留视图与筛选，拒绝跨项目和外部目标", () => {
    expect(traceReturnPath("p", { traceReturnTo: "/project/p/trace?tab=pending&relationStatus=stale" })).toBe("/project/p/trace?tab=pending&relationStatus=stale");
    expect(traceReturnPath("p", { traceReturnTo: "/project/p/trace/panorama?requirementId=R1&feature=F1" })).toBe("/project/p/trace/panorama?requirementId=R1&feature=F1");
    for (const traceReturnTo of ["https://outside.invalid", "//outside.invalid", "/project/other/trace", "/project/other/trace/panorama", "/project/p/trace/entity?type=api"]) {
      expect(traceReturnPath("p", { traceReturnTo })).toBe("/project/p/trace");
    }
  });
});
