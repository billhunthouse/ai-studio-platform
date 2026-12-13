import { describe, expect, it } from "vitest";
import type { ApiReport } from "@/api/types";
import {
  comparisonBadges, filterReports, filterSummary, groupBdd, parseDurationMs, reportKpis, reportTrigger, trendPoints,
} from "./apiReportView";

function report(patch: Partial<ApiReport> = {}): ApiReport {
  return {
    id: "r1",
    name: "执行报告",
    passed: 1,
    total: 1,
    duration: "1s",
    time: "2026-01-01 10:00",
    result: "通过",
    failures: [],
    ...patch,
  };
}

describe("BDD 分组", () => {
  it("按 Feature → Story → Scenario 分组 results", () => {
    const groups = groupBdd(report({
      results: [
        { caseId: "C1", title: "登录成功", feature: "登录", story: "账号密码", scenario: "正确凭据", verdict: "通过", durationMs: 120, attempts: 1 },
        { caseId: "C2", title: "密码错误", feature: "登录", story: "账号密码", scenario: "错误凭据", verdict: "不符" },
        { caseId: "C3", title: "创建订单", feature: "订单", story: "下单", scenario: "创建订单", verdict: "通过" },
      ],
    }));

    expect(groups.map((g) => g.feature)).toEqual(["登录", "订单"]);
    expect(groups[0].stories.map((s) => s.story)).toEqual(["账号密码"]);
    expect(groups[0].stories[0].scenarios.map((s) => s.scenario)).toEqual(["正确凭据", "错误凭据"]);
    expect(groups[0].stories[0].scenarios[0].attempts).toBe(1);
    expect(groups[0].stories[0].scenarios[0].result?.caseId).toBe("C1");
  });

  it("旧报告回退 details，并用标题补 Scenario、占位补 Feature/Story", () => {
    const groups = groupBdd(report({
      results: [],
      details: [
        { caseId: "D1", title: "用例一", verdict: "通过", durationMs: 50 },
        { caseId: "D2", title: "用例二", verdict: "不符", feature: "支付", story: "退款", scenario: "部分退款" },
      ],
    }));

    expect(groups.map((g) => g.feature)).toEqual(["未分组", "支付"]);
    expect(groups[0].stories[0].story).toBe("未关联故事");
    expect(groups[0].stories[0].scenarios[0].scenario).toBe("用例一");
    expect(groups[0].stories[0].scenarios[0].result).toBeUndefined();
    expect(groups[1].stories[0].scenarios[0].scenario).toBe("部分退款");
  });

  it("results 行缺失 Feature/Story 时用 module/relatedApi 回退", () => {
    const groups = groupBdd(report({
      results: [{ caseId: "C1", title: "查询订单", module: "订单", relatedApi: "GET /orders", verdict: "通过" }],
    }));
    expect(groups[0].feature).toBe("订单");
    expect(groups[0].stories[0].story).toBe("GET /orders");
  });
});

describe("KPI", () => {
  it("取最近报告的通过率、失败、P95、抖动与新增失败", () => {
    const kpis = reportKpis([
      report({ id: "old", createdAt: "2026-01-01T10:00:00Z", passed: 1, total: 2 }),
      report({
        id: "latest",
        createdAt: "2026-01-02T10:00:00Z",
        passed: 3,
        total: 4,
        failed: 1,
        latency: { p50Ms: 40, p95Ms: 88 },
        flaky: [
          { caseId: "C1", title: "抖动一", verdicts: ["通过", "不符"] },
          { caseId: "C2", title: "抖动二", verdicts: ["不符", "通过"] },
        ],
        comparison: { newFailures: [{ caseId: "C3", title: "新增失败" }], fixed: [] },
      }),
    ]);

    expect(kpis.total).toBe(2);
    expect(kpis.latest?.id).toBe("latest");
    expect(kpis.latestPassRate).toBe(75);
    expect(kpis.latestFailed).toBe(1);
    expect(kpis.latestP95Ms).toBe(88);
    expect(kpis.flakyCount).toBe(2);
    expect(kpis.newFailureCount).toBe(1);
  });

  it("失败数缺失时用总数减通过/跳过兜底；空报告为 null", () => {
    expect(reportKpis([report({ id: "x", passed: 2, total: 5 })]).latestFailed).toBe(3);
    expect(reportKpis([report({ id: "y", passed: 2, total: 5, skipped: 1 })]).latestFailed).toBe(2);
    expect(reportKpis([]).latestPassRate).toBeNull();
    expect(reportKpis([]).latestFailed).toBeNull();
  });
});

describe("趋势映射", () => {
  it("取最近 N 份并按时间升序，P95 缺失时用总耗时", () => {
    const points = trendPoints([
      report({ id: "a", createdAt: "2026-01-01T10:00:00Z", passed: 1, total: 2 }),
      report({ id: "c", createdAt: "2026-01-03T10:00:00Z", passed: 4, total: 4, latency: { p50Ms: 10, p95Ms: 123 } }),
      report({ id: "b", createdAt: "2026-01-02T10:00:00Z", passed: 3, total: 4, duration: "4m12s" }),
    ], 2);

    expect(points.map((p) => p.id)).toEqual(["b", "c"]);
    expect(points[0].passRate).toBe(75);
    expect(points[0].latencyMs).toBe(252_000);
    expect(points[1].latencyMs).toBe(123);
  });

  it("耗时可解析 ms/秒/分秒，异常文本返回 null", () => {
    expect(parseDurationMs("320ms")).toBe(320);
    expect(parseDurationMs("58s")).toBe(58_000);
    expect(parseDurationMs("4m12s")).toBe(252_000);
    expect(parseDurationMs("bad")).toBeNull();
    expect(parseDurationMs("")).toBeNull();
  });
});

describe("报告筛选", () => {
  it("按结果、触发方式、关键字匹配，并支持旧报告推断 trigger", () => {
    const failing = report({
      id: "f",
      name: "夜间回归",
      result: "失败",
      trigger: "suite",
      operator: "qa",
      failures: [{ case: "下单", error: "鉴权失败" }],
    });
    const legacy = report({ id: "l", name: "历史报告", suiteId: "S1" });

    expect(reportTrigger(failing)).toBe("suite");
    expect(reportTrigger(legacy)).toBe("suite");
    expect(reportTrigger(report({ id: "n" }))).toBe("unknown");
    expect(filterReports([failing, legacy], { result: "失败", trigger: "suite", keyword: "鉴权" }))
      .toEqual([failing]);
    expect(filterReports([failing, legacy], { result: "", trigger: "suite", keyword: "" }))
      .toEqual([failing, legacy]);
  });

  it("筛选摘要省略空值并翻译字段", () => {
    expect(filterSummary({ module: "登录", priority: "P0", keyword: "", caseIds: ["a", "b"] }))
      .toBe("模块 登录 · 优先级 P0 · 用例 2 条");
    expect(filterSummary(undefined)).toBe("");
  });
});

describe("对比徽标", () => {
  it("只展示数量大于 0 的新增失败/已修复", () => {
    expect(comparisonBadges(report({
      comparison: { newFailures: [{ caseId: "a", title: "A" }], fixed: [{ caseId: "b", title: "B" }, { caseId: "c", title: "C" }] },
    }))).toEqual([
      { key: "new", label: "新增失败 1", count: 1 },
      { key: "fixed", label: "已修复 2", count: 2 },
    ]);
    expect(comparisonBadges(report({ comparison: { newFailures: [], fixed: [] } }))).toEqual([]);
  });
});
