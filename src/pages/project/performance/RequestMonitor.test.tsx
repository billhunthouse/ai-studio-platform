// @vitest-environment jsdom
import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor, cleanup } from "@testing-library/react";
import { useEffect, useState } from "react";

/**
 * 文炫 24 项 · row37 请求性能监控：真实聚合数据渲染、窗口切换、慢请求明细。
 * 断言页面消费后端返回的真实 P50/P95/错误率，不写死任何数字。
 */

const summaryMock = vi.fn();
const slowMock = vi.fn();
const clearMock = vi.fn();
const toastMock = vi.fn();

vi.mock("@/api", () => ({
  metricsApi: {
    requestSummary: (...a: unknown[]) => summaryMock(...a),
    slowRequests: (...a: unknown[]) => slowMock(...a),
    clearRequestMetrics: (...a: unknown[]) => clearMock(...a),
  },
}));

vi.mock("@/store/app", () => ({
  useApp: () => ({ toast: toastMock, projectId: "ecommerce" }),
}));

vi.mock("@/hooks/useAsync", () => ({
  useAsync: <T,>(loader: () => Promise<T>, deps: unknown[], initial: T) => {
    const [data, setData] = useState<T>(initial);
    const [tick, setTick] = useState(0);
    useEffect(() => {
      let alive = true;
      loader()
        .then((value) => { if (alive) setData(value); })
        .catch(() => undefined);
      return () => { alive = false; };
    }, [...deps, tick]);
    return { data, setData, reload: () => setTick((n) => n + 1), loading: false };
  },
}));

import { RequestMonitor } from "./RequestMonitor";

const SUMMARY = {
  window: "1h",
  windowSeconds: 3600,
  total: 128,
  routes: [
    {
      route: "/api/v1/admin/audits/{audit_id}", method: "GET", count: 40,
      p50: 12, p95: 240, p99: 500, avg: 40, max: 900, errorRate: 2.5, slowCount: 3,
    },
    {
      route: "/api/v1/testing/run", method: "POST", count: 8,
      p50: 800, p95: 2400, p99: 3000, avg: 1500, max: 3200, errorRate: 12.5, slowCount: 6,
    },
  ],
  overall: { p50: 45, p95: 620, p99: 1800, avg: 210, errorRate: 4.7, slowCount: 9, slowThresholdMs: 800 },
};

const SLOW = [
  {
    id: "RM-1", route: "/api/v1/testing/run", rawPath: "/api/v1/testing/run",
    method: "POST", status: 200, ms: 3200, at: "2026/12/11 23:50:01", slow: true, error: false,
  },
  {
    id: "RM-2", route: "/api/v1/admin/audits/{audit_id}", rawPath: "/api/v1/admin/audits/AUD-9",
    method: "GET", status: 500, ms: 900, at: "2026/12/11 23:50:02", slow: true, error: true,
  },
];

beforeEach(() => {
  cleanup();
  vi.clearAllMocks();
  summaryMock.mockResolvedValue(SUMMARY);
  slowMock.mockResolvedValue(SLOW);
  clearMock.mockResolvedValue({ cleared: 128 });
});

describe("row37 请求性能监控", () => {
  it("渲染真实总览指标（总数 / P50 / P95 / P99 / 错误率）", async () => {
    render(<RequestMonitor />);
    await waitFor(() => expect(screen.getByText("128")).toBeTruthy());
    expect(screen.getByText("45ms")).toBeTruthy();
    expect(screen.getByText("620ms")).toBeTruthy();
    expect(screen.getByText("1800ms")).toBeTruthy();
    expect(screen.getByText("4.7%")).toBeTruthy();
  });

  it("按路由渲染耗时排行，含真实 P95 与错误率", async () => {
    render(<RequestMonitor />);
    await waitFor(() => expect(screen.getAllByText("/api/v1/testing/run").length).toBeGreaterThan(0));
    expect(screen.getAllByText("/api/v1/admin/audits/{audit_id}").length).toBeGreaterThan(0);
    expect(screen.getByText("2400ms")).toBeTruthy();
    expect(screen.getByText("12.5%")).toBeTruthy();
    expect(screen.getByText("2.5%")).toBeTruthy();
  });

  it("路由模板保留 {param} 形态，证明聚合按模板而非原始路径", async () => {
    render(<RequestMonitor />);
    await waitFor(() => expect(screen.getByText("/api/v1/admin/audits/{audit_id}")).toBeTruthy());
  });

  it("方法用 Tag 区分 GET 与 POST", async () => {
    render(<RequestMonitor />);
    await waitFor(() => expect(screen.getAllByText("/api/v1/testing/run").length).toBeGreaterThan(0));
    expect(screen.getAllByText("GET").length).toBeGreaterThan(0);
    expect(screen.getAllByText("POST").length).toBeGreaterThan(0);
  });

  it("搜索按路由过滤", async () => {
    render(<RequestMonitor />);
    await waitFor(() => expect(screen.getAllByText("/api/v1/testing/run").length).toBeGreaterThan(0));
    fireEvent.change(screen.getByPlaceholderText(/搜索路由/), { target: { value: "audits" } });
    await waitFor(() => expect(screen.queryAllByText("/api/v1/testing/run").length).toBe(0));
    expect(screen.getAllByText("/api/v1/admin/audits/{audit_id}").length).toBeGreaterThan(0);
  });

  it("切换时间窗口会用新 window 重新请求", async () => {
    render(<RequestMonitor />);
    await waitFor(() => expect(summaryMock).toHaveBeenCalled());
    expect(summaryMock.mock.calls[0][0]).toBe("1h");
    const select = screen.getAllByRole("combobox")[0];
    fireEvent.change(select, { target: { value: "24h" } });
    await waitFor(() => expect(summaryMock.mock.calls.some((c) => c[0] === "24h")).toBe(true));
  });

  it("慢请求明细展示真实耗时与状态码", async () => {
    render(<RequestMonitor />);
    await waitFor(() => expect(screen.getAllByText("3200ms").length).toBeGreaterThan(0));
    expect(screen.getAllByText("900ms").length).toBeGreaterThan(0);
    expect(screen.getByText("2026/12/11 23:50:01")).toBeTruthy();
  });

  it("无慢请求时显示空态并带阈值说明", async () => {
    slowMock.mockResolvedValue([]);
    render(<RequestMonitor />);
    await waitFor(() => expect(screen.getByText(/暂无超过 800ms 的请求/)).toBeTruthy());
  });

  it("无任何采样时显示窗口相关空态", async () => {
    summaryMock.mockResolvedValue({
      ...SUMMARY, total: 0, routes: [], slowCount: 0,
      overall: { ...SUMMARY.overall, p50: 0, p95: 0, p99: 0, avg: 0, errorRate: 0, slowCount: 0 },
    });
    render(<RequestMonitor />);
    await waitFor(() => expect(screen.getByText(/最近 1h 内没有接口调用记录/)).toBeTruthy());
  });

  it("清空采样走真实接口并刷新两个列表", async () => {
    render(<RequestMonitor />);
    await waitFor(() => expect(screen.getByText("128")).toBeTruthy());
    const before = summaryMock.mock.calls.length;
    fireEvent.click(screen.getByText("清空采样"));
    await waitFor(() => expect(clearMock).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(toastMock).toHaveBeenCalled());
    expect(String(toastMock.mock.calls[0][0])).toContain("128");
    await waitFor(() => expect(summaryMock.mock.calls.length).toBeGreaterThan(before));
  });

  it("清空失败时 toast 报错不崩", async () => {
    clearMock.mockRejectedValue(new Error("403 无权限"));
    render(<RequestMonitor />);
    await waitFor(() => expect(screen.getByText("128")).toBeTruthy());
    fireEvent.click(screen.getByText("清空采样"));
    await waitFor(() => expect(toastMock).toHaveBeenCalled());
    expect(String(toastMock.mock.calls[0][0])).toContain("清空失败");
  });

  it("页面说明采集口径（只统计 /api、按模板聚合）", async () => {
    render(<RequestMonitor />);
    await waitFor(() => expect(screen.getByText("128")).toBeTruthy());
    const note = screen.getByText(/采集口径/).textContent ?? "";
    expect(note).toContain("/api");
    expect(note).toContain("2000");
  });
});
