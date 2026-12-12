// @vitest-environment jsdom
import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor, cleanup } from "@testing-library/react";
import { useEffect, useState } from "react";

/**
 * 文炫 24 项 · row35 压测节点：接入码生成、节点列表、容量规划、分片记录。
 * 断言页面消费后端真实数据（在线状态、并发上限、分片 summary），不写死数字。
 */

const listMock = vi.fn();
const pairCodeMock = vi.fn();
const removeMock = vi.fn();
const planMock = vi.fn();
const shardsMock = vi.fn();
const toastMock = vi.fn();

vi.mock("@/api", () => ({
  perfNodesApi: {
    list: (...a: unknown[]) => listMock(...a),
    createPairCode: (...a: unknown[]) => pairCodeMock(...a),
    remove: (...a: unknown[]) => removeMock(...a),
    plan: (...a: unknown[]) => planMock(...a),
    recentShards: (...a: unknown[]) => shardsMock(...a),
    nodeShards: vi.fn(),
  },
}));

vi.mock("@/store/app", () => ({
  useApp: () => ({ toast: toastMock, projectId: "ecommerce" }),
}));

vi.mock("@/lib/confirm", () => ({ confirmDelete: () => true }));

vi.mock("@/hooks/useAsync", () => ({
  useAsync: <T,>(loader: () => Promise<T>, deps: unknown[], initial: T) => {
    const [data, setData] = useState<T>(initial);
    const [tick, setTick] = useState(0);
    useEffect(() => {
      let alive = true;
      loader().then((v) => { if (alive) setData(v); }).catch(() => undefined);
      return () => { alive = false; };
    }, [...deps, tick]);
    return { data, setData, reload: () => setTick((n) => n + 1), loading: false };
  },
}));

import { PerfNodes } from "./PerfNodes";

const NODES = [
  {
    id: "PNODE-1", name: "压测机-上海-01", status: "在线" as const, maxVus: 500,
    engines: ["k6"], k6Version: "0.54.0", host: "10.0.0.8",
    totalCommands: 12, failedCommands: 1, idleSeconds: 3,
  },
  {
    id: "PNODE-2", name: "压测机-北京-02", status: "离线" as const, maxVus: 200,
    engines: ["k6", "jmeter"], k6Version: "0.53.0", host: "10.0.0.9",
    totalCommands: 4, failedCommands: 0, idleSeconds: 900,
  },
];

const STATS = {
  total: 2, online: 1, offline: 1, busy: 0, totalMaxVus: 500, engines: { k6: 1 },
};

const SHARDS = [
  {
    id: "SH-1", runId: "RUN-9", nodeId: "PNODE-1", nodeName: "压测机-上海-01",
    vus: 300, engine: "k6", status: "完成",
    summary: { samples: 12000, p95: 180, errorRate: 0.5 },
    createdAt: "2026-12-12T09:00:00Z",
  },
  {
    id: "SH-2", runId: "RUN-8", nodeId: "PNODE-1", nodeName: "压测机-上海-01",
    vus: 100, engine: "k6", status: "失败", summary: null,
    createdAt: "2026-12-12T08:00:00Z",
  },
];

beforeEach(() => {
  cleanup();
  vi.clearAllMocks();
  listMock.mockResolvedValue({ nodes: NODES, stats: STATS });
  shardsMock.mockResolvedValue(SHARDS);
  pairCodeMock.mockResolvedValue({ code: "A1B2C3", expiresInSeconds: 600, name: "机A", maxVus: 500 });
  planMock.mockResolvedValue({
    vus: 600, engine: "k6", grantedVus: 500, feasible: true,
    shards: [{ nodeId: "PNODE-1", nodeName: "压测机-上海-01", vus: 500, maxVus: 500 }],
  });
});

describe("row35 压测节点", () => {
  it("渲染真实节点统计（总数/在线/离线/容量）", async () => {
    render(<PerfNodes />);
    await waitFor(() => expect(screen.getAllByText("压测机-上海-01").length).toBeGreaterThan(0));
    expect(screen.getAllByText("压测机-北京-02").length).toBeGreaterThan(0);
    // 统计卡：总数 2、在线 1、离线 1、容量 500
    expect(screen.getAllByText("2").length).toBeGreaterThan(0);
    expect(screen.getAllByText("500").length).toBeGreaterThan(0);
  });

  it("在线/离线状态用不同标签", async () => {
    render(<PerfNodes />);
    await waitFor(() => expect(screen.getAllByText("压测机-上海-01").length).toBeGreaterThan(0));
    // 「在线」「离线」在统计卡标签与状态 Tag 里都出现，用 getAllByText
    expect(screen.getAllByText("在线").length).toBeGreaterThan(1);
    expect(screen.getAllByText("离线").length).toBeGreaterThan(1);
  });

  it("展示引擎、k6 版本与主机", async () => {
    render(<PerfNodes />);
    await waitFor(() => expect(screen.getAllByText("压测机-上海-01").length).toBeGreaterThan(0));
    // k6 也出现在分片表的 engine 列，用 getAllByText
    expect(screen.getAllByText("k6").length).toBeGreaterThan(0);
    expect(screen.getByText("k6 / jmeter")).toBeTruthy();
    expect(screen.getByText("0.54.0")).toBeTruthy();
    expect(screen.getByText("10.0.0.8")).toBeTruthy();
  });

  it("命令数与失败数如实展示", async () => {
    render(<PerfNodes />);
    await waitFor(() => expect(screen.getAllByText("压测机-上海-01").length).toBeGreaterThan(0));
    expect(screen.getByText(/1 失败/)).toBeTruthy();
  });

  it("无节点时给出接入引导", async () => {
    listMock.mockResolvedValue({
      nodes: [], stats: { total: 0, online: 0, offline: 0, busy: 0, totalMaxVus: 0, engines: {} },
    });
    render(<PerfNodes />);
    await waitFor(() => expect(screen.getByText(/还没有压测节点/)).toBeTruthy());
  });

  it("生成接入码走真实接口并展示命令", async () => {
    render(<PerfNodes />);
    await waitFor(() => expect(screen.getAllByText("压测机-上海-01").length).toBeGreaterThan(0));
    fireEvent.click(screen.getByText("+ 接入节点"));
    await waitFor(() => expect(screen.getByText("接入压测节点")).toBeTruthy());
    fireEvent.change(screen.getByLabelText("节点名称"), { target: { value: "机A" } });
    fireEvent.change(screen.getByLabelText("并发上限"), { target: { value: "500" } });
    fireEvent.click(screen.getByText("生成接入码"));
    await waitFor(() => expect(pairCodeMock).toHaveBeenCalled());
    expect(pairCodeMock.mock.calls[0][1]).toBe("机A");
    expect(pairCodeMock.mock.calls[0][2]).toBe(500);
    await waitFor(() => expect(screen.getByText("A1B2C3")).toBeTruthy());
    expect(screen.getByText(/perf-agent pair --code A1B2C3/)).toBeTruthy();
  });

  it("节点名为空时拦截，不调接口", async () => {
    render(<PerfNodes />);
    await waitFor(() => expect(screen.getAllByText("压测机-上海-01").length).toBeGreaterThan(0));
    fireEvent.click(screen.getByText("+ 接入节点"));
    await waitFor(() => expect(screen.getByText("接入压测节点")).toBeTruthy());
    fireEvent.click(screen.getByText("生成接入码"));
    await waitFor(() => expect(toastMock).toHaveBeenCalled());
    expect(String(toastMock.mock.calls[0][0])).toContain("节点名称");
    expect(pairCodeMock).not.toHaveBeenCalled();
  });

  it("并发上限非法时拦截", async () => {
    render(<PerfNodes />);
    await waitFor(() => expect(screen.getAllByText("压测机-上海-01").length).toBeGreaterThan(0));
    fireEvent.click(screen.getByText("+ 接入节点"));
    await waitFor(() => expect(screen.getByText("接入压测节点")).toBeTruthy());
    fireEvent.change(screen.getByLabelText("节点名称"), { target: { value: "机A" } });
    fireEvent.change(screen.getByLabelText("并发上限"), { target: { value: "0" } });
    fireEvent.click(screen.getByText("生成接入码"));
    await waitFor(() => expect(toastMock).toHaveBeenCalled());
    expect(String(toastMock.mock.calls[0][0])).toContain("正整数");
    expect(pairCodeMock).not.toHaveBeenCalled();
  });

  it("移除节点走真实接口并刷新", async () => {
    removeMock.mockResolvedValue({});
    render(<PerfNodes />);
    await waitFor(() => expect(screen.getAllByText("压测机-上海-01").length).toBeGreaterThan(0));
    const before = listMock.mock.calls.length;
    fireEvent.click(screen.getAllByText("移除")[0]);
    await waitFor(() => expect(removeMock).toHaveBeenCalledWith("PNODE-1"));
    await waitFor(() => expect(listMock.mock.calls.length).toBeGreaterThan(before));
  });

  it("容量规划展示分片分配与容量告警", async () => {
    render(<PerfNodes />);
    await waitFor(() => expect(screen.getAllByText("压测机-上海-01").length).toBeGreaterThan(0));
    fireEvent.click(screen.getByText("容量规划"));
    await waitFor(() => expect(screen.getByText("容量规划预演")).toBeTruthy());
    fireEvent.change(screen.getByLabelText("目标并发"), { target: { value: "600" } });
    fireEvent.click(screen.getByText("计算分片"));
    await waitFor(() => expect(planMock).toHaveBeenCalledWith("ecommerce", 600));
    await waitFor(() => expect(screen.getByText(/可执行/)).toBeTruthy());
    expect(screen.getByText(/实际只能跑到 500 VU/)).toBeTruthy();
  });

  it("无可用节点时规划如实提示", async () => {
    planMock.mockResolvedValue({
      vus: 100, engine: "k6", grantedVus: 0, feasible: false, shards: [],
    });
    render(<PerfNodes />);
    await waitFor(() => expect(screen.getAllByText("压测机-上海-01").length).toBeGreaterThan(0));
    fireEvent.click(screen.getByText("容量规划"));
    await waitFor(() => expect(screen.getByText("容量规划预演")).toBeTruthy());
    fireEvent.click(screen.getByText("计算分片"));
    await waitFor(() => expect(screen.getByText(/无可用节点/)).toBeTruthy());
  });

  it("渲染最近分片含样本数与 P95", async () => {
    render(<PerfNodes />);
    await waitFor(() => expect(screen.getByText("RUN-9")).toBeTruthy());
    expect(screen.getByText("12000")).toBeTruthy();
    expect(screen.getByText("180ms")).toBeTruthy();
    expect(screen.getByText("RUN-8")).toBeTruthy();
    expect(screen.getByText("失败")).toBeTruthy();
  });

  it("无分片时显示空态", async () => {
    shardsMock.mockResolvedValue([]);
    render(<PerfNodes />);
    await waitFor(() => expect(screen.getByText(/暂无分片记录/)).toBeTruthy());
  });

  it("页面说明采集口径（心跳 45s、加权合并）", async () => {
    render(<PerfNodes />);
    await waitFor(() => expect(screen.getAllByText("压测机-上海-01").length).toBeGreaterThan(0));
    const note = screen.getByText(/心跳超过 45 秒/).textContent ?? "";
    expect(note).toContain("45");
    expect(note).toContain("加权");
  });
});
